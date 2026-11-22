"""A task that lost its execution record is never run as one never recorded (Phase 2.5, Step 15B.1).

Before this step the engine looked only for attempt folders to tell that a task without an execution record had
one, while its history kept the attempt events of every recorded call. A record lost together with the folders let
the task run as a legacy task, or open a new record with fresh budgets. One rule (`execution.record_lost`) now
decides from the task's own history and runs; the engine (`core._record_missing`, before any environment check or
call of a run, a quota retry or a request for tests), the Resume outlook and the execution report ask it. The
provider CLI is the fake of `test_attempts`, reached only through `patchrondo.providers.execute`; no real CLI is
started.
"""
import copy
from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_adaptive  # noqa: E402
import test_adaptive_integrity  # noqa: E402
from test_budgets import BudgetCase, Clock, STANDARD  # noqa: E402

from patchrondo import core, evidence, execreport, execution, recovery, runfiles  # noqa: E402
from patchrondo.app import App, Project  # noqa: E402
from patchrondo.core import draft_tests  # noqa: E402
from patchrondo.storage import read_json, save_json  # noqa: E402

TASK = "T-0123456789ab"
ADAPTIVE = {"enabled": True, "profile": "standard", "adaptive": True}


def event(name: str, number: int = 1, task: str | None = TASK, **details) -> dict:
    return {"version": 1, "id": f"WE-{number:04d}", "task_id": task, "event": name, "at": "2026-11-22T10:00:00+00:00",
            "iteration": 1, "phase": "develop", **details}


def state_of(*events, **extra) -> dict:
    return {"id": TASK, "status": "paused", "phase": "develop", "iteration": 1, "history": list(events), **extra}


# What a task never recorded writes: ordinary steps, tests, reviews, requests for tests and its pauses.
LEGACY = (event("run_started", 1, previous_status="ready"), event("development_started", 2, model="opus"),
          event("development_completed", 3, agent="claude"), event("tests_completed", 4, passed=True),
          event("review_started", 5), event("review_completed", 6, verdict="CHANGES_REQUESTED"),
          event("test_draft_started", 7), event("test_draft_completed", 8, commands=1),
          event("task_paused", 9, reason="max_turns"), event("task_paused", 10, reason="tests_disabled"),
          event("task_paused", 11, reason="quota"), event("recovery_scheduled", 12),
          # A pause is not the evidence it was made from, and a value under the key is not shown to be a record.
          event("task_paused", 13, reason="execution_record_missing"),
          event("task_paused", 14, reason="execution_unreadable"),
          {"at": "2026-10-01T10:00:00+00:00", "event": "development_started", "iteration": 1})  # an event of 0.1


class RuleTests(unittest.TestCase):
    """`execution.record_lost`: pure, deterministic, and only recorded-execution evidence of the task itself counts."""

    def test_a_task_never_recorded_shows_nothing(self):
        for state in (state_of(*LEGACY), state_of(), {"id": TASK, "iteration": 1}, {}):
            with self.subTest(state=state):
                self.assertIsNone(execution.record_lost(state))
        self.assertIsNone(execution.record_lost("not a state"))

    def test_a_state_with_a_value_under_the_key_is_left_to_load(self):
        for value in (execution.ExecutionRecord.open(TASK, {execution.Unit.PROVIDER_CALLS: 2}).to_dict(),
                      None, {"version": 1}, "text"):
            with self.subTest(value=value):
                state = state_of(event("attempt_started", attempt="CX-0001"), **{execution.KEY: value})
                self.assertIsNone(execution.record_lost(state, ("attempt_folders",)))

    def test_every_attempt_event_names_its_attempts(self):
        for name, detail in execution.RECORDED_EVENTS.items():
            with self.subTest(name):
                lost = execution.record_lost(state_of(*LEGACY, event(name, 20, **{detail: "CX-0003"})))
                self.assertEqual((lost.evidence, lost.attempts), (("attempt_events",), ("CX-0003",)))
                self.assertEqual(lost.brief(), {"code": "EXECUTION_RECORD_MISSING", "evidence": ["attempt_events"],
                                                "attempts": ["CX-0003"]})

    def test_pauses_only_a_recorded_task_makes_and_progress_windows(self):
        for reason in sorted(execution.RECORDED_PAUSES):
            with self.subTest(reason):
                lost = execution.record_lost(state_of(event("task_paused", reason=reason)))
                self.assertEqual((lost.evidence, lost.attempts), (("execution_pauses",), ()))
        lost = execution.record_lost(state_of(event("progress_window", course="CONTINUE_ALLOWED")))
        self.assertEqual(lost.evidence, ("progress_windows",))
        self.assertIsNone(execution.record_lost(state_of(event("progress_window", iteration=None))))

    def test_another_task_s_history_and_events_without_a_task_count_for_nothing(self):
        for task in ("T-ffffffffffff", None, 7):
            with self.subTest(task=task):
                self.assertIsNone(execution.record_lost(state_of(
                    event("attempt_started", task=task, attempt="CX-0001"), event("task_paused", task=task,
                                                                                    reason="budget_exhausted"),
                    event("progress_window", task=task))))
        self.assertIsNone(execution.record_lost({**state_of(event("attempt_started", attempt="CX-0001")), "id": None}))

    def test_invalid_attempt_ids_are_no_proof(self):
        for value in ("CX-0000", "CX-1", "cx-0001", "CX-00001", "CX-0001 ", "CX-1000000", 1, None, ["CX-0001"],
                      {"id": "CX-0001"}):
            with self.subTest(value=value):
                events = [event(name, number, **{detail: value})
                          for number, (name, detail) in enumerate(execution.RECORDED_EVENTS.items(), 1)]
                self.assertIsNone(execution.record_lost(state_of(*events)))
        # An attempt event under another detail than the one that names its attempt is no proof either.
        self.assertIsNone(execution.record_lost(state_of(event("attempt_started", after="CX-0001"))))
        self.assertIsNone(execution.record_lost(state_of(event(None, attempt="CX-0001"), event(3, attempt="CX-0001"))))

    def test_an_unreadable_history_cannot_show_that_the_task_was_never_recorded(self):
        for history in ("not a list", None, {"0": event("run_started")}, 3):
            with self.subTest(history=history):
                self.assertEqual(execution.record_lost(state_of(history=history)).evidence, ("history_unreadable",))
        self.assertIsNone(execution.record_lost({"id": TASK, "iteration": 1}))  # no history at all: nothing to read

    def test_what_the_runs_show_is_added_in_a_fixed_order_and_nothing_else(self):
        lost = execution.record_lost(state_of(event("progress_window", 2), event("attempt_ended", 1, attempt="CX-0002"),
                                              event("attempt_started", 3, attempt="CX-0001")),
                                     ("runs_unreadable", "attempt_folders", "made_up", "draft_launch_records"))
        self.assertEqual(lost.evidence, ("attempt_events", "progress_windows", "attempt_folders", "draft_launch_records",
                                         "runs_unreadable"))
        self.assertEqual(lost.attempts, ("CX-0001", "CX-0002"))
        self.assertEqual(execution.record_lost(state_of(), ("attempt_folders",)).evidence, ("attempt_folders",))
        self.assertIsNone(execution.record_lost(state_of(), ("made_up",)))

    def test_it_reads_only_and_lists_a_bounded_number_of_attempts(self):
        state = state_of(*(event("attempt_started", number, attempt=execution.attempt_id(number))
                           for number in range(150, 0, -1)))
        kept = copy.deepcopy(state)
        lost = execution.record_lost(state)
        self.assertEqual(state, kept)
        self.assertEqual(len(lost.attempts), 150)
        self.assertEqual(lost.brief()["attempts"], [execution.attempt_id(number) for number in range(1, 101)])
        self.assertEqual(execution.record_lost(state), lost)


class IntegrityCase(BudgetCase):
    def setUp(self):
        super().setUp()
        self.app = App(self.home.parent / "dashboard")
        self.project = Project("P-00000000", "alpha", self.home, "imported")

    def lose(self, path: Path, *, runs: bool = True, history: bool = False) -> dict:
        """Remove the task's execution record; with `runs`, its runs folder too; with `history`, every event that shows
        recorded execution. Everything else is kept as the engine saved it."""
        state = self.saved(path)
        del state[execution.KEY]
        if history:
            state["history"] = [entry for entry in state["history"]
                                if execution.record_lost({"id": state["id"], "history": [entry]}) is None]
        if runs:
            shutil.rmtree(path / runfiles.RUNS)
        save_json(path / "state.json", state)
        return state

    def outlook(self, path: Path) -> dict:
        state = self.saved(path)
        return core.resume_outlook(path, state, core.effective_config(core.config(self.home), state), False)

    def view(self, task_id: str) -> dict:
        return self.app.execution_view(self.project, task_id)

    def listing(self, path: Path) -> list[str]:
        return sorted(str(item.relative_to(path)) for item in path.rglob("*")) if path.exists() else []

    def assert_missing(self, task_id: str, path: Path, before: dict, evidence_: list[str], attempts: list[str]) -> dict:
        """A Resume pauses with `execution_record_missing` before anything: no environment check, no provider call, no
        record, budget, attempt ID or folder, no test, no iteration, no gate change; and again idempotently."""
        calls, checks = len(self.cli.calls), self.spy.checks
        records, files = len(evidence.read(path).records), self.listing(path / runfiles.RUNS)
        state = self.go(task_id)
        self.assertEqual((state["status"], state["last_error"]["kind"]), ("paused", "execution_record_missing"))
        self.assertEqual(state["last_error"]["integrity"], {"code": "EXECUTION_RECORD_MISSING", "evidence": evidence_,
                                                            "attempts": attempts})
        self.assertEqual((len(self.cli.calls), self.spy.checks), (calls, checks))
        self.assertNotIn(execution.KEY, state)  # no new record, policy or budget was opened
        self.assertEqual(len(evidence.read(path).records), records)  # no check ran and nothing was judged
        self.assertEqual(self.listing(path / runfiles.RUNS), files)  # no attempt folder was allocated
        for name in ("iteration", "phase", "acceptance", "gate", "review", "agent_runs", "adaptive"):
            self.assertEqual(state.get(name), before.get(name), name)
        added = state["history"][len(before["history"]):]
        self.assertEqual([entry["event"] for entry in added], ["run_started", "task_paused"])
        self.assertEqual((added[-1]["reason"], added[-1]["integrity"]), ("execution_record_missing",
                                                                          state["last_error"]["integrity"]))
        self.assertIn("Nothing was started", state["last_error"]["message"])
        self.assert_idempotent(task_id, path, state)
        self.assert_idempotent(task_id, path, state, auto_resume=True)
        outlook = self.outlook(path)
        self.assertEqual((outlook["waits"], outlook["refuses"], outlook["record_missing"], outlook["lost"]),
                         ("execution_record_missing", "execution_record_missing", True, state["last_error"]["integrity"]))
        return state


class EngineTests(IntegrityCase):
    def test_the_original_vulnerability_a_record_lost_with_its_folders_never_runs_as_legacy(self):
        """A recorded developer call, then the record and the attempt folder are gone: the history alone refuses."""
        task_id, path = self.task()
        self.cli.plan({"max_turns": True, "turns": 10})
        self.assertEqual(self.go(task_id)["last_error"]["kind"], "max_turns")
        saved = self.saved(path)
        self.assertEqual([entry["attempt"] for entry in saved["history"] if entry["event"] == "attempt_started"],
                         ["CX-0001"])
        shutil.rmtree(self.folder(path, "develop", 1))
        state = self.saved(path)
        del state[execution.KEY]
        save_json(path / "state.json", state)
        self.assertEqual(core._on_disk(path), ())  # no attempt folder is left: before Step 15B.1 the task ran as legacy
        # Whatever the project says now: the same section, turned off, removed, or a wider profile.
        for section in (STANDARD, {"enabled": False, "profile": "standard"}, None,
                        {"enabled": True, "profile": "deep_autonomous"}):
            with self.subTest(section=section):
                self.configure(execution=section)
                save_json(path / "state.json", state)
                self.assert_missing(task_id, path, state, ["attempt_events"], ["CX-0001"])
        self.assertEqual(len(self.cli.calls), 1)

    def test_attempt_folders_alone_still_show_it_and_a_missing_folder_never_outweighs_the_history(self):
        task_id, path = self.task()
        self.cli.plan({"max_turns": True, "turns": 10})
        self.go(task_id)
        state = self.lose(path, runs=False, history=True)  # the folders, without any history of the calls
        self.assertEqual([entry["event"] for entry in state["history"]][-1], "task_paused")
        self.assert_missing(task_id, path, state, ["attempt_folders"], [])
        # The folders can no longer be looked at: never taken for a task that was not recorded.
        with patch("patchrondo.runfiles.attempts", side_effect=PermissionError(13, "denied")):
            self.assertEqual(core._on_disk(path), ("runs_unreadable",))
            self.assertTrue(core._record_missing(path, self.saved(path)))

    def test_after_a_reviewer_attempt_and_after_the_current_step_changed(self):
        task_id, path = self.task()
        self.cli.plan({}, {"no_result": True})  # the developer answers, the review gives no final answer
        paused = self.go(task_id)
        self.assertEqual((paused["phase"], execution.load(paused).step.phase), ("review", "review"))
        state = self.lose(path)
        self.assert_missing(task_id, path, state, ["attempt_events"], ["CX-0001", "CX-0002"])
        # The task's step is the test stage now, after a recorded developer step: nothing runs, not even the tests.
        self.configure(tests=False)
        task_id, path = self.task()
        self.assertEqual(self.go(task_id)["last_error"]["kind"], "tests_disabled")
        state = self.lose(path)
        self.assertEqual(self.go(task_id), state)  # the consent is still missing: that pause holds first, as before
        self.configure(tests=True)
        self.assert_missing(task_id, path, state, ["attempt_events"], ["CX-0001"])

    def test_a_request_for_tests_of_a_task_that_lost_its_record_is_refused_before_anything(self):
        self.configure(tests=False, execution=STANDARD)
        task_id, path = self.task()
        self.assertEqual(self.go(task_id)["last_error"]["kind"], "tests_disabled")
        drafted = draft_tests(self.home, task_id, environment=self.spy)
        self.assertEqual(drafted["test_draft"]["status"], "completed", drafted["test_draft"])
        self.assertTrue((path / "runs" / "iteration-001" / "test-draft-01" / "launch.json").is_file())
        for name, keep in (("the launch record of the recorded request alone", "draft"), ("the history alone", None)):
            with self.subTest(name):
                save_json(path / "state.json", drafted)
                shutil.copytree(path / runfiles.RUNS, path.parent / "runs-kept", dirs_exist_ok=True)
                if keep == "draft":
                    state = self.lose(path, runs=False, history=True)
                    shutil.rmtree(self.folder(path, "develop", 1))
                    expected = ["draft_launch_records"]
                else:
                    state = self.lose(path)
                    expected = ["attempt_events"]
                self.assertEqual(execution.record_lost(state, core._on_disk(path)).evidence, tuple(expected))
                calls, checks = len(self.cli.calls), self.spy.checks
                refused = draft_tests(self.home, task_id, environment=self.spy)
                self.assertEqual((refused["test_draft"]["status"], refused["test_draft"]["kind"]),
                                 ("failed", "execution_record_missing"))
                self.assertEqual((len(self.cli.calls), self.spy.checks), (calls, checks))
                self.assertNotIn(execution.KEY, refused)
                self.assertEqual((refused["status"], refused["last_error"]["kind"]), ("paused", "tests_disabled"))
                shutil.rmtree(path / runfiles.RUNS, ignore_errors=True)
                shutil.copytree(path.parent / "runs-kept", path / runfiles.RUNS)
                shutil.rmtree(path.parent / "runs-kept")

    def test_a_quota_retry_never_bypasses_the_refusal(self):
        task_id, path = self.task()
        clock = Clock()
        self.cli.plan({"quota": True})
        paused = self.go(task_id, auto_resume=True, clock=clock)
        self.assertEqual((paused["last_error"]["kind"], self.events(paused).count("recovery_scheduled")), ("quota", 1))
        state = self.lose(path)
        self.assertIsNone(self.outlook(path)["refusal"])  # no budget can be read: the rule refuses, not a budget
        checked = AssertionError("an environment check ran during an integrity refusal")
        with patch("patchrondo.core._environment", side_effect=checked):
            retried = recovery.supervise(self.home, task_id, auto_resume=True, clock=clock, sleep=clock.sleep)
            self.assertEqual((retried["status"], retried["last_error"]["kind"]), ("paused", "execution_record_missing"))
            self.assertEqual(self.events(retried).count("recovery_retry_started"), 1)  # the due retry was the run
            self.assertEqual(len(self.cli.calls), 1)  # and it started no call
            self.assertNotIn(execution.KEY, retried)
            self.assertEqual(self.events(retried).count("recovery_scheduled"), 1)  # no further retry was planned
            again = recovery.supervise(self.home, task_id, auto_resume=True, clock=clock, sleep=clock.sleep)
        self.assertEqual((again, len(self.cli.calls)), (retried, 1))
        self.assertEqual(state["history"], retried["history"][:len(state["history"])])

    def test_a_task_never_recorded_keeps_its_behavior_with_flat_logs_and_requests_for_tests(self):
        self.configure(tests=False, execution=None)
        task_id, path = self.task()
        self.assertEqual(self.go(task_id)["last_error"]["kind"], "tests_disabled")
        drafted = draft_tests(self.home, task_id, environment=self.spy)
        self.assertEqual(drafted["test_draft"]["status"], "completed", drafted["test_draft"])
        flat = path / "runs" / "iteration-001"
        self.assertTrue((flat / "developer.stdout.log").is_file() and (flat / "test-draft-01").is_dir())
        self.assertFalse((flat / "test-draft-01" / "launch.json").exists())
        self.assertIsNone(core._record_lost(path, drafted))
        outlook = self.outlook(path)
        self.assertEqual((outlook["record_missing"], outlook["lost"], outlook["refuses"]), (False, None, None))
        view = self.view(task_id)
        self.assertEqual((view["mode"], view["record"]["state"], view["integrity"]["status"]), ("legacy", "absent", "ok"))
        self.configure(tests=True)
        done = self.go(task_id)  # it goes on as before: the review, the tests, the gate
        self.assertEqual(done["status"], "done", done.get("last_error"))
        self.assertNotIn(execution.KEY, done)
        self.assertEqual(len(self.cli.calls), 3)

    def test_a_configured_task_that_never_started_a_call_and_a_valid_record_are_unchanged(self):
        task_id, path = self.task()
        ready = self.saved(path)
        self.assertNotIn(execution.KEY, ready)
        self.assertIsNone(core._record_lost(path, ready))
        self.assertIsNone(self.outlook(path)["refuses"])
        done = self.go(task_id)
        self.assertEqual(done["status"], "done", done.get("last_error"))
        record = execution.load(done)
        self.assertEqual((record.policy, [item.attempt_id for item in record.step.attempts]), (STANDARD, ["CX-0002"]))
        self.assertIsNone(core._record_lost(path, done))
        self.assertEqual(self.events(done).count("task_paused"), 0)

    def test_a_corrupt_record_is_still_unreadable_not_missing(self):
        task_id, path = self.task()
        self.cli.plan({"max_turns": True, "turns": 10})
        self.go(task_id)
        state = self.saved(path)
        state[execution.KEY] = {"version": 1}
        save_json(path / "state.json", state)
        shutil.rmtree(path / runfiles.RUNS)
        paused = self.go(task_id)
        self.assertEqual((paused["last_error"]["kind"], paused[execution.KEY], len(self.cli.calls)),
                         ("execution_unreadable", {"version": 1}, 1))
        self.assertEqual(self.outlook(path)["refuses"], "execution_unreadable")
        view = self.view(task_id)
        self.assertEqual((view["record"]["state"], view["record"]["evidence"], view["progress"]["state"]),
                         ("unreadable", [], "unavailable"))

    def test_the_outlook_and_the_report_say_it_before_and_after_the_pause(self):
        task_id, path = self.task()
        self.cli.plan({"max_turns": True, "turns": 10})
        self.go(task_id)
        self.lose(path)
        outlook = self.outlook(path)
        self.assertEqual((outlook["waits"], outlook["refuses"], outlook["lost"]),
                         (None, "execution_record_missing",
                          {"code": "EXECUTION_RECORD_MISSING", "evidence": ["attempt_events"], "attempts": ["CX-0001"]}))
        before = self.view(task_id)
        self.assertEqual((before["mode"], before["record"]["state"], before["record"]["evidence"]),
                         ("unavailable", "missing", ["attempt_events"]))
        self.assertEqual([item["code"] for item in before["integrity"]["issues"]], ["EXECUTION_RECORD_MISSING"])
        # The budget is unknown: never zero, never available in full.
        self.assertEqual((before["budgets"]["state"], before["budgets"]["task"], before["budgets"]["step"]),
                         ("unavailable", None, None))
        self.assertIn("unknown, not zero", before["budgets"]["reason"])
        # Whether it had an adaptive policy is not known either: its count is unknown, never "no adaptive policy".
        self.assertEqual((before["progress"]["state"], before["progress"]["streak"], before["progress"]["streak_basis"]),
                         ("unavailable", None, "unavailable"))
        actions = {item["kind"]: item for item in before["actions"]}
        self.assertFalse(actions["resume"]["available"])
        self.assertEqual(actions["resume"]["why"], "A Resume would pause before any agent call: execution_record_missing")
        self.assertNotIn("amend_budget", actions)
        self.assertEqual(before["attempts"]["items"][0]["source"], "history")
        paused = self.go(task_id)
        after = self.view(task_id)
        self.assertEqual(after["blocker"]["integrity"], {"code": "EXECUTION_RECORD_MISSING", "iterations": [],
                                                         "evidence": ["attempt_events"], "attempts": ["CX-0001"]})
        self.assertEqual({item["kind"]: item for item in after["actions"]}["resume"]["why"],
                         "A Resume would return the saved state: execution_record_missing")
        self.assertEqual(paused["last_error"]["integrity"]["evidence"], after["record"]["evidence"])
        # Read without the outlook, the state's part of the rule says it all the same.
        self.assertEqual(execreport.build(self.saved(path))["record"]["state"], "missing")


class EarlierIterationTests(test_adaptive_integrity.Stagnated, IntegrityCase, test_adaptive.WorkflowCase):
    """Attempts of earlier iterations, with an adaptive policy and its record kept: the history shows them all."""

    def test_attempts_of_earlier_iterations_with_the_adaptive_record_kept(self):
        task_id, path, paused = self.stagnated()
        self.assertEqual(paused["iteration"], 3)
        state = self.lose(path)
        attempts = sorted({entry["attempt"] for entry in state["history"] if entry["event"] == "attempt_started"})
        self.assertEqual(attempts, ["CX-0001", "CX-0002", "CX-0003", "CX-0004"])
        self.assertTrue({entry["iteration"] for entry in state["history"] if entry["event"] == "attempt_started"} == {1, 2})
        self.assert_missing(task_id, path, state, ["attempt_events", "execution_pauses", "progress_windows"], attempts)


class ContinuationTests(IntegrityCase):
    EXECUTION = ADAPTIVE

    def test_after_an_automatic_continuation(self):
        self.configure(tests=False)
        task_id, path = self.task()
        self.cli.plan({"max_turns": True, "turns": 41}, {})
        continued = self.go(task_id)
        self.assertEqual(continued["last_error"]["kind"], "tests_disabled")
        self.assertEqual(self.events(continued).count("continuation_started"), 1)
        state = self.lose(path)
        self.configure(tests=True)
        self.assert_missing(task_id, path, state, ["attempt_events"], ["CX-0001", "CX-0002"])


class StateTests(IntegrityCase):
    def test_an_unreadable_history_without_a_record_is_refused_by_the_outlook(self):
        task_id, path = self.task()
        state = self.saved(path)
        state["history"] = "not a list"
        save_json(path / "state.json", state)
        outlook = self.outlook(path)
        self.assertEqual((outlook["refuses"], outlook["lost"]["evidence"]),
                         ("execution_record_missing", ["history_unreadable"]))
        view = self.view(task_id)
        self.assertEqual([item["code"] for item in view["integrity"]["issues"]],
                         ["HISTORY_UNREADABLE", "EXECUTION_RECORD_MISSING"])
        self.assertEqual(read_json(path / "state.json"), state)  # read only


if __name__ == "__main__":
    unittest.main()
