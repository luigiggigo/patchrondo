"""The Execution Center (Phase 2.5, Step 14): the project's execution settings, and what the page is given to read.

The page itself is driven in a browser by the `execution` scenario of `tools/ui_e2e.py` (scripted providers only).
Here: Settings shows the `execution` section and writes it only through the backend's own validation, and a task
already bound to a policy keeps it, also through a real Resume; the saved states the page is tested with are built
with the records' own API (`execution_fixtures`) and read through the real `App` without starting or writing
anything; and every code the execution report can give has words in the page's scripts.
"""
import copy
import hashlib
import json
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import execution_fixtures as fixtures  # noqa: E402
import test_adaptive  # noqa: E402
from test_execution_report import AppCase  # noqa: E402

from patchrondo import adaptive, execreport, execution, gate, progress, sessions  # noqa: E402
from patchrondo.storage import read_json, save_json  # noqa: E402

STATIC = Path(__file__).resolve().parents[1] / "src" / "patchrondo" / "static" / "js"
STANDARD = {"enabled": True, "profile": "standard", "adaptive": True}


def digest(file: Path) -> str:
    return hashlib.sha256(file.read_bytes()).hexdigest()


class SettingsTests(AppCase):
    EXECUTION = STANDARD

    def settings(self) -> dict:
        return self.app.config_view(self.project)["execution"]

    def test_the_section_is_shown_as_saved_with_the_limits_of_every_named_profile(self):
        shown = self.settings()
        self.assertEqual((shown["present"], shown["enabled"], shown["profile"], shown["adaptive"], shown["checkpoint_resume"],
                          shown["native_resume"], shown["no_progress_windows"]),
                         (True, True, "standard", True, True, "off", 2))
        self.assertEqual(shown["section"], STANDARD)
        standard = execution.ExecutionLimits.of(execution.PROFILES[execution.ExecutionProfile.STANDARD]).to_dict()
        self.assertEqual(shown["limits"], standard)
        self.assertEqual(sorted(shown["profiles"]), ["deep_autonomous", "fast", "standard"])
        self.assertEqual(shown["profiles"]["standard"], standard)
        self.assertEqual((shown["explicit"], shown["bounds"]["no_progress_windows"]), ([], [1, 10]))
        self.assertEqual(shown["bounds"]["limits"]["task.provider_calls"], [1, execution.ATTEMPT_LIMIT])
        # No provider is validated for native session resume: Settings offers no control for it.
        self.assertEqual(sessions.VALIDATED_PROVIDERS, frozenset())
        self.assertFalse(shown["native_resume_available"])

    def test_a_project_without_the_section_shows_the_defaults_and_nothing_is_written(self):
        cfg = read_json(self.home / "config.json")
        cfg.pop("execution")
        save_json(self.home / "config.json", cfg)
        before = digest(self.home / "config.json")
        shown = self.settings()
        self.assertEqual((shown["present"], shown["section"], shown["enabled"], shown["profile"], shown["limits"]),
                         (False, None, False, None, None))
        self.assertEqual((shown["checkpoint_resume"], shown["native_resume"], shown["no_progress_windows"]), (True, "off", 2))
        self.assertEqual(digest(self.home / "config.json"), before)

    def test_a_profile_chosen_in_settings_is_validated_and_written_whole(self):
        section = {"enabled": True, "profile": "fast", "adaptive": True, "continuation": {"checkpoint_resume": True},
                   "no_progress_windows": 3}
        view = self.app.update_config(self.project, {"execution": copy.deepcopy(section)})
        self.assertEqual(read_json(self.home / "config.json")["execution"], section)
        self.assertEqual((view["execution"]["profile"], view["execution"]["no_progress_windows"]), ("fast", 3))
        self.assertEqual(view["execution"]["limits"]["call"]["developer"]["claude_turns"], 25)
        # The other sections are as they were.
        self.assertEqual(view["tests"]["enabled"], True)
        # A complete custom table is accepted as written.
        custom = {"enabled": True, "profile": "custom",
                  "limits": {"call": {"developer": {"claude_turns": 30, "seconds": 1200}, "reviewer": {"claude_turns": 10, "seconds": 600}},
                             "phase": {"developer": {"claude_turns": 60, "provider_calls": 2, "seconds": 2400},
                                       "reviewer": {"claude_turns": 20, "provider_calls": 2, "seconds": 1200}},
                             "task": {"provider_calls": 10, "seconds": 20000}}}
        view = self.app.update_config(self.project, {"execution": copy.deepcopy(custom)})
        self.assertEqual(read_json(self.home / "config.json")["execution"], custom)
        self.assertEqual(view["execution"]["explicit"][:2], ["call.developer.claude_turns", "call.developer.seconds"])

    def test_a_section_the_backend_refuses_is_reported_and_nothing_is_written(self):
        before = digest(self.home / "config.json")
        refused = {
            "not an object": "standard",
            "unknown field": {**STANDARD, "speed": "max"},
            "enabled without a profile": {"enabled": True},
            "unknown profile": {"enabled": True, "profile": "turbo"},
            "a named profile raised": {**STANDARD, "limits": {"task": {"provider_calls": 61}}},
            "an incomplete custom table": {"enabled": True, "profile": "custom", "limits": {"task": {"provider_calls": 10}}},
            "a call above its step": {"enabled": True, "profile": "custom", "limits": {
                "call": {"developer": {"claude_turns": 30, "seconds": 1200}, "reviewer": {"claude_turns": 10, "seconds": 600}},
                "phase": {"developer": {"claude_turns": 25, "provider_calls": 2, "seconds": 2400},
                          "reviewer": {"claude_turns": 20, "provider_calls": 2, "seconds": 1200}},
                "task": {"provider_calls": 10, "seconds": 20000}}},
            "tokens limited": {**STANDARD, "limits": {"task": {"tokens": 1000}}},
            "no windows": {**STANDARD, "no_progress_windows": 0},
            "native resume without checkpoint resume": {**STANDARD, "continuation": {"checkpoint_resume": False,
                                                                                   "native_resume": "probe_then_use"}},
        }
        for name, section in refused.items():
            with self.subTest(name):
                with self.assertRaises(ValueError):
                    self.app.update_config(self.project, {"execution": section})
                self.assertEqual(digest(self.home / "config.json"), before)

    def test_a_task_bound_to_a_policy_keeps_it_when_the_project_changes_and_through_a_resume(self):
        task_id, path = self.task()
        self.cli.plan({"content": "bad-1"}, test_adaptive.CHANGES, {"content": "bad-2"}, test_adaptive.CHANGES)
        paused = self.go(task_id)
        self.assertEqual((paused["status"], paused["last_error"]["kind"]), ("paused", "no_progress"))
        bound = copy.deepcopy(paused["execution"])
        first_call = execution.load(paused).budget.lines
        self.app.update_config(self.project, {"execution": {"enabled": True, "profile": "fast", "adaptive": False,
                                                            "no_progress_windows": 5}})
        self.assertEqual(read_json(path / "state.json")["execution"], bound)  # a project setting never reaches the task
        view = self.view(task_id)
        self.assertEqual((view["policy"]["profile"], view["policy"]["adaptive"], view["policy"]["no_progress_windows"]),
                         ("standard", True, 2))
        self.assertEqual((view["configured"]["profile"], view["configured"]["adaptive"]), ("fast", False))
        self.assertEqual([(line["unit"], line["limit"]) for line in view["budgets"]["task"]["lines"]],
                         [(str(line.unit), line.limit) for line in first_call])
        # The user's Resume starts iteration 3 with the policy and the budget the task was bound to, not the project's.
        self.cli.plan({"content": "good"}, {})
        done = self.go(task_id)
        self.assertEqual(done["status"], "done", done.get("last_error"))
        record = execution.load(done)
        self.assertEqual(record.policy, bound["policy"])
        self.assertEqual([(line.unit, line.limit) for line in record.budget.lines], [(line.unit, line.limit) for line in first_call])
        standard = execution.PROFILES[execution.ExecutionProfile.STANDARD]
        self.assertEqual(record.step.call.timeout_seconds, standard["call"]["reviewer"][execution.Unit.SECONDS])
        self.assertNotEqual(record.step.call.timeout_seconds,
                            execution.PROFILES[execution.ExecutionProfile.FAST]["call"]["reviewer"][execution.Unit.SECONDS])


class FixtureTests(AppCase):
    """The saved states the browser scenario reads, through the real App: nothing started, nothing written."""

    def test_each_saved_state_is_read_without_a_call_a_lock_a_check_or_a_write(self):
        forbidden = AssertionError("a passive read of the execution view started something")
        for name in fixtures.SCENARIOS:
            with self.subTest(name):
                task_id, path = self.task()
                fixtures.apply(path, name, read_json, save_json)
                before = {str(file): digest(file) for file in sorted(path.rglob("*")) if file.is_file()}
                calls = len(self.cli.calls)
                with patch("patchrondo.providers.execute", side_effect=forbidden), \
                        patch("patchrondo.providers.probe", side_effect=forbidden), \
                        patch("patchrondo.core.execute", side_effect=forbidden), \
                        patch("patchrondo.core.TaskLock", side_effect=forbidden), \
                        patch("patchrondo.app.TaskLock", side_effect=forbidden), \
                        patch("patchrondo.core._environment", side_effect=forbidden), \
                        patch.object(gate, "evaluate", side_effect=forbidden), \
                        patch.object(progress, "observe", side_effect=forbidden):
                    view = self.view(task_id)
                    page = self.app.execution_attempts(self.project, task_id, {"offset": ["0"], "limit": ["50"]})
                self.assertEqual(len(self.cli.calls), calls)
                self.assertEqual({str(file): digest(file) for file in sorted(path.rglob("*")) if file.is_file()}, before)
                self.assertEqual((view["schema"], view["version"]), (execreport.SCHEMA, execreport.VERSION))
                self.assertEqual(page["total"], view["attempts"]["total"])
                text = json.dumps([view, page])
                self.assertNotIn(fixtures.SESSION_ID, text)
                self.assertIsNone(re.search(r"\bS-[0-9a-f]{24}\b", text))

    def test_the_saved_states_say_what_the_scenario_checks(self):
        found = {}
        for name in fixtures.SCENARIOS:
            task_id, path = self.task()
            fixtures.apply(path, name, read_json, save_json)
            found[name] = self.view(task_id)
        self.assertEqual([item["continuation"]["mode"] for item in found["continuations"]["attempts"]["items"]],
                         ["none", "checkpoint_resume", "none", "checkpoint_resume"])
        self.assertEqual(found["continuations"]["attempts"]["items"][3]["continuation"]["native_resume"]["fallback_reason"],
                         "not_validated")
        self.assertEqual((found["budget"]["blocker"]["kind"], found["budget"]["budgets"]["next_call"]["admitted"]),
                         ("budget_exhausted", False))
        self.assertFalse({item["kind"]: item for item in found["budget"]["actions"]}["resume"]["available"])
        self.assertEqual((found["stagnation"]["progress"]["streak"], found["stagnation"]["progress"]["threshold"]), (2, 2))
        self.assertEqual(found["regression"]["blocker"]["adaptive"]["course"], "PAUSE_REGRESSION")
        self.assertEqual((found["adaptive_missing"]["progress"]["streak"], found["adaptive_missing"]["integrity"]["status"]),
                         (None, "error"))
        # Step 15A: the engine would pause before any agent call, so no Resume is offered; a pause it made is held.
        actions = {name: {item["kind"]: item for item in view["actions"]} for name, view in found.items()}
        self.assertEqual(actions["adaptive_missing"]["resume"]["why"],
                         "A Resume would pause before any agent call: adaptive_state_missing")
        rolled = found["rolled_back"]
        self.assertEqual((rolled["blocker"]["kind"], rolled["blocker"]["integrity"]["code"], rolled["progress"]["streak"]),
                         ("adaptive_inconsistent", "ADAPTIVE_WINDOWS_MISSING", None))
        self.assertEqual(actions["rolled_back"]["resume"]["why"], "A Resume would return the saved state: adaptive_inconsistent")
        # Step 15B.1: the execution record lost with its folders; the history alone shows it, and nothing is legacy.
        lost = found["record_missing"]
        self.assertEqual((lost["mode"], lost["record"]["state"], lost["record"]["evidence"], lost["budgets"]["state"]),
                         ("unavailable", "missing", ["attempt_events"], "unavailable"))
        self.assertEqual([item["code"] for item in lost["integrity"]["issues"]], ["EXECUTION_RECORD_MISSING"])
        self.assertEqual((lost["blocker"]["kind"], lost["blocker"]["integrity"]["attempts"]),
                         ("execution_record_missing", ["CX-0001"]))
        self.assertEqual(actions["record_missing"]["resume"]["why"],
                         "A Resume would return the saved state: execution_record_missing")
        self.assertEqual(found["regression"]["integrity"]["status"], "ok")  # each window has its event, as saved
        self.assertEqual((found["corrupt"]["mode"], found["corrupt"]["record"]["state"]), ("unavailable", "unreadable"))
        self.assertEqual(found["uncertain"]["attempts"]["items"][0]["lifecycle"], "uncertain")
        self.assertGreater(found["many"]["attempts"]["total"], execreport.RECENT)


def keys_of(script: str, name: str) -> set[str]:
    """The top-level keys of one `export const NAME = { … };` table of a page script (strings and nesting skipped)."""
    start = script.index(f"export const {name} = {{") + len(f"export const {name} = {{")
    keys, depth, quote, index, token = set(), 0, None, start, ""
    while depth >= 0:
        char = script[index]
        if quote:
            quote = None if char == quote and script[index - 1] != "\\" else quote
        elif char in "\"'`":
            quote, token = char, ""
        elif char in "{[(":
            depth, token = depth + 1, ""
        elif char in "}])":
            depth, token = depth - 1, ""
        elif char == ":" and depth == 0 and token:
            keys.add(token)
            token = ""
        elif char.isalnum() or char == "_":
            token += char
        else:
            token = "" if char not in " \t" else token
        index += 1
    return keys


class WordingTests(unittest.TestCase):
    """Every code the execution report can give is worded on the page: nothing is shown as a bare code by mistake."""

    @classmethod
    def setUpClass(cls):
        cls.tasks = (STATIC / "tasks.js").read_text(encoding="utf-8")
        cls.page = (STATIC / "views" / "execution.js").read_text(encoding="utf-8")

    def test_lifecycles_processes_budget_states_and_modes(self):
        self.assertEqual(keys_of(self.tasks, "LIFECYCLE"), {"running", "uncertain", "answer_received", "failed", "not_started",
                                                            "released", "reconciled", "unknown"})
        self.assertEqual(keys_of(self.tasks, "LIFECYCLE"), set(execreport.WORDS["lifecycle"]))
        self.assertEqual(keys_of(self.tasks, "PROCESS_STATES"), set(execreport.WORDS["process"]))
        self.assertEqual(keys_of(self.tasks, "BUDGET_STATES"), set(execreport.WORDS["budget_states"]))
        self.assertEqual(keys_of(self.tasks, "EXECUTION_MODES"), set(execreport.WORDS["modes"]))
        self.assertLessEqual(execreport.UNITS, keys_of(self.tasks, "BUDGET_UNITS"))
        self.assertEqual(keys_of(self.tasks, "BUDGET_SCOPES"), execreport.SCOPES)

    def test_signals_courses_causes_and_reasons(self):
        self.assertEqual(keys_of(self.tasks, "SIGNALS"), {str(signal) for signal in progress.Signal})
        self.assertEqual(keys_of(self.tasks, "COURSES"), execreport.COURSES)
        self.assertEqual(keys_of(self.tasks, "WINDOW_CAUSES"), execreport.CAUSES)
        self.assertEqual(keys_of(self.tasks, "NOT_CONTINUED") | {"not_a_turn_limit", "not_an_unusable_answer", "policy_unbound",
                                                                 "adaptive_off", "checkpoint_resume_off"}, execreport.DECLINED)
        self.assertEqual(keys_of(self.tasks, "RESUME_REASONS"), {str(reason) for reason in sessions.Unavailable})
        self.assertEqual(keys_of(self.tasks, "CALL_OUTCOMES"), execreport.OUTCOMES)
        self.assertLessEqual(set(keys_of(self.tasks, "TERMINATIONS")), execreport.TERMINATIONS)
        self.assertEqual(keys_of(self.tasks, "EXECUTION_PROFILES"), {str(profile) for profile in execution.ExecutionProfile})

    def test_what_showed_a_missing_record_is_worded(self):
        self.assertEqual(keys_of(self.tasks, "RECORD_EVIDENCE"), set(execution.LOST_EVIDENCE))

    def test_the_pauses_the_execution_tab_explains_are_the_report_s(self):
        listed = set(re.findall(r'"([a-z_]+)"', re.search(r"const EXECUTION_KINDS = new Set\(\[(.*?)\]\);", self.page, re.S).group(1)))
        self.assertEqual(listed, execreport.EXECUTION_KINDS)
        for kind in execreport.EXECUTION_KINDS:
            with self.subTest(kind):
                self.assertIn(f"  {kind}: {{ title:", self.tasks)  # a title and help for the blocker card


class PageTests(unittest.TestCase):
    """What the Execution Center's script may do: read the execution routes, and write only through the task page."""

    def setUp(self):
        self.page = (STATIC / "views" / "execution.js").read_text(encoding="utf-8")
        self.settings = (STATIC / "views" / "settings.js").read_text(encoding="utf-8")

    def test_it_reads_only_and_never_posts_by_itself(self):
        self.assertIsNone(re.search(r"api\.(post|patch|del)\(", self.page))
        self.assertEqual(sorted(set(re.findall(r"api\.get\(`([^`]*)`", self.page))),
                         ["/api/projects/${task.project}/tasks/${task.id}/execution/attempts?offset=${offset}&limit=${from - offset}"])
        self.assertIn("const url = `/api/projects/${projectId}/tasks/${taskId}/execution`;", self.page)
        self.assertIn("api.get(url)", self.page)

    def test_it_never_reads_a_private_field_or_offers_a_release(self):
        for name in ("pid", "session_id", "launch", "fingerprint", "worktree", "settings_digest"):
            self.assertIsNone(re.search(rf"\.{name}\b", self.page), name)
        self.assertNotIn("release-attempt", self.page)  # the command comes from the backend, as text to copy
        self.assertNotIn("/release", self.page)

    def test_polling_stops_when_nothing_is_shown_and_backs_off_on_errors(self):
        self.assertIn("if (destroyed || gone || !listeners.size || delay == null) return;", self.page)
        self.assertIn("Math.min(RETRY_MAX, RETRY_FIRST * 2 ** Math.max(0, failures - 1))", self.page)
        self.assertIn('document.removeEventListener("visibilitychange", visibility)', self.page)
        self.assertIn("if (destroyed || mine < applied) return view;", self.page)

    def test_settings_send_the_execution_section_through_the_project_configuration_only(self):
        self.assertIn("return { execution: section };", self.settings)
        self.assertIn("save: patchConfig }),", self.settings)


if __name__ == "__main__":
    unittest.main()
