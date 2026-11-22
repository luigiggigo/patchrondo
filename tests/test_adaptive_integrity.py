"""Adaptive state integrity (Phase 2.5, Step 15A): a count of iterations that began is never lost, reset or escaped.

`adaptive.integrity` reads a task's saved state only: its adaptive record, checked against what was saved in the same
checkpoints (each window's `progress_window` event, the window starts that `development_started` names since Step
15A, the pauses only a window gives) and against the execution policy the task is bound to. The engine pauses before
anything else when it finds a problem (`adaptive_unreadable`, `adaptive_state_missing`, `adaptive_inconsistent`), and
`core.resume_outlook`, the execution report and the Execution Center say the same. Most cases are states built by
hand; the workflow runs with the emulated CLI of `test_attempts`, reached only through `patchrondo.providers.execute`.
No real CLI is started.
"""
import copy
import dataclasses
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_adaptive  # noqa: E402
import test_execution_report as report_tests  # noqa: E402
from test_attempts import Crash  # noqa: E402
from test_progress import OTHER, obs  # noqa: E402

from patchrondo import adaptive, core, execreport, execution, progress, runfiles  # noqa: E402
from patchrondo.adaptive import AdaptiveRecord, Cause, Problem  # noqa: E402
from patchrondo.storage import read_json, save_json  # noqa: E402

ADAPTIVE, CHANGES, flat, told = test_adaptive.ADAPTIVE, test_adaptive.CHANGES, test_adaptive.flat, test_adaptive.told
STANDARD = {"enabled": True, "profile": "standard"}
MARK, KEY = adaptive.WINDOW_MARK, adaptive.KEY
PAGE = Path(__file__).resolve().parents[1] / "src" / "patchrondo" / "static" / "js" / "views" / "execution.js"


# --- states built by hand -------------------------------------------------------------------------------------------

def event(number: int, name: str, iteration: int, phase: str = "develop", **details) -> dict:
    return report_tests.event(number, name, iteration=iteration, phase=phase, **details)


def tracked(count: int, *, current: bool = True, progressed=(), record=None) -> dict:
    """A task's state after `count` windows, as the engine saves it: each iteration's start named by its
    `development_started`, each window by its `progress_window`; with `current`, the next iteration's start kept and
    named too. Windows count as no progress, except the iterations in `progressed`."""
    kept = test_adaptive.windows(*(flat(number, progressed=number in progressed) for number in range(1, count + 1)))
    history = []
    for item, said in zip(kept.windows, told(kept)):
        history.append(event(len(history) + 1, "development_started", item.iteration, **{MARK: "started"}))
        history.append({**said, "id": f"WE-{len(history) + 1:04d}"})
    if current:
        last = (f"WE-{len(history):04d}",) if history else ()
        kept = kept.started(progress.Baseline.of(obs(iteration=count + 1, events=last)))
        history.append(event(len(history) + 1, "development_started", count + 1, **{MARK: "started"}))
    return report_tests.state_of(report_tests.opened() if record is None else record, adaptive_record=kept,
                                 history=history, iteration=count + 1)


def problem(state: dict) -> Problem | None:
    found = core._integrity(state)
    return None if found is None else found.problem


def with_record(state: dict, record: AdaptiveRecord) -> dict:
    return {**state, KEY: record.to_dict()}


class DetectionTests(unittest.TestCase):
    """`adaptive.integrity` on saved states: legitimate absence, valid records, and each kind of loss or disagreement."""

    def test_before_tracking_began_no_record_is_legitimate(self):
        bound = report_tests.opened()
        review = report_tests.step(bound, phase=execution.Phase.REVIEW, provider="codex")
        plain = [event(1, "run_started", 1), event(2, "development_started", 1), event(3, "review_completed", 1, "review")]
        cases = {
            "bound to an adaptive policy, never run": report_tests.state_of(bound),
            "bound at a review step: no window started yet": report_tests.state_of(review, phase="review", history=plain),
            "never recorded (legacy)": report_tests.state_of(None, history=plain, iteration=2),
            "recorded, adaptive policy off": report_tests.state_of(report_tests.opened(STANDARD), history=plain, iteration=2),
            "recorded before policies were bound (schema 1)": report_tests.state_of(report_tests.opened(None), history=plain),
            "another task's events": report_tests.state_of(bound, history=[
                event(1, "progress_window", 1, "review", task=OTHER), event(2, "development_started", 2, task=OTHER, **{MARK: "started"})]),
        }
        for name, state in cases.items():
            with self.subTest(name):
                self.assertNotIn(KEY, state)
                self.assertIsNone(core._integrity(state))

    def test_a_record_saved_as_the_engine_saves_it_is_relied_on_at_every_point(self):
        for count in range(4):  # the first start, one window, the threshold, past it
            for current in (True, False):  # a window under way, or between two iterations
                with self.subTest(count=count, current=current):
                    self.assertIsNone(core._integrity(tracked(count, current=current)))
        paused = tracked(2, current=False)  # paused at the threshold, with the pause and its event
        ruling = adaptive.decide(adaptive.load(paused), 2, 2)
        paused["last_error"] = {"kind": "no_progress", "message": core._halt_message(ruling), "adaptive": ruling.brief()}
        paused["history"].append(event(5, "task_paused", 3, reason="no_progress", adaptive=ruling.brief()))
        self.assertIsNone(core._integrity(paused))
        progressed = tracked(3, progressed=(2,))
        self.assertEqual(adaptive.load(progressed).streak, 1)
        self.assertIsNone(core._integrity(progressed))
        # A start that could not be observed is named so: no start is expected in the record.
        unavailable = tracked(1, current=False)
        unavailable["iteration"] = 2
        unavailable["history"].append(event(3, "development_started", 2, **{MARK: "unavailable"}))
        self.assertIsNone(core._integrity(unavailable))
        # A Resume names the start it kept again; a task saved by Step 12, which named none, is read as it was.
        resumed = tracked(2)
        resumed["history"].append(event(6, "development_started", 3, **{MARK: "kept"}))
        self.assertIsNone(core._integrity(resumed))
        older = tracked(2)
        for entry in older["history"]:
            entry.pop(MARK, None)
        self.assertIsNone(core._integrity(older))

    def test_a_missing_record_after_tracking_began_is_never_a_count_of_zero(self):
        for count, current, iterations, evidence in (
                (2, True, (1, 2, 3), ("progress_window_events", "window_start_events")),
                (2, False, (1, 2), ("progress_window_events", "window_start_events")),
                (0, True, (1,), ("window_start_events",))):
            with self.subTest(count=count, current=current):
                state = tracked(count, current=current)
                del state[KEY]
                found = core._integrity(state)
                self.assertEqual((found.problem, found.kind, found.iterations, found.evidence),
                                 (Problem.STATE_MISSING, "adaptive_state_missing", iterations, evidence))
                self.assertIn("unknown, not zero", found.words)
        bound = report_tests.opened()
        for name, state, evidence in (
                ("only the pause", report_tests.state_of(bound, iteration=3, last_error={"kind": "regression"}),
                 ("adaptive_pause",)),
                ("only the pause's event", report_tests.state_of(bound, iteration=3, history=[
                    event(1, "task_paused", 3, reason="no_progress")]), ("adaptive_pause",)),
                ("a window whose event cannot be read whole", report_tests.state_of(bound, history=[
                    event(1, "progress_window", "one", "review")]), ("progress_window_events",)),
                ("a history that cannot be read", {**report_tests.state_of(bound), "history": "lost"}, ("history_unreadable",)),
                ("no history at all", {key: value for key, value in report_tests.state_of(bound).items() if key != "history"},
                 ("history_unreadable",))):
            with self.subTest(name):
                found = core._integrity(state)
                self.assertEqual((found.problem, found.evidence), (Problem.STATE_MISSING, evidence))
        # A history that cannot be read proves nothing about a task never bound to an adaptive policy.
        self.assertIsNone(core._integrity({**report_tests.state_of(report_tests.opened(STANDARD)), "history": "lost"}))
        self.assertIsNone(core._integrity({**report_tests.state_of(None), "history": "lost"}))

    def test_a_record_that_cannot_be_read_is_never_replaced_or_counted(self):
        state = tracked(2)
        good = state[KEY]
        cases = {"not a record": "lost", "null": None, "newer": {**good, "version": adaptive.VERSION + 1},
                 "truncated": {key: value for key, value in good.items() if key != "windows"},
                 "a window cut short": {**good, "windows": [good["windows"][0], {"iteration": 2, "streak": 2}]},
                 "a count that does not follow its windows": {**good, "windows": [good["windows"][0],
                                                                                   {**good["windows"][1], "streak": 0}]},
                 "one iteration's window twice": {**good, "windows": [good["windows"][0], good["windows"][0]]},
                 "another task's": {**good, "task_id": OTHER}}
        for name, value in cases.items():
            with self.subTest(name):
                broken = {**state, KEY: copy.deepcopy(value)}
                found = core._integrity(broken)
                self.assertEqual((found.problem, found.kind), (Problem.RECORD_UNREADABLE, "adaptive_unreadable"))
                self.assertTrue(found.reason)
                self.assertEqual(broken[KEY], value)  # read, never repaired

    def test_an_older_copy_or_a_lowered_count_is_never_trusted(self):
        state = tracked(2)  # iteration 3 under way: windows 1 and 2 without progress, a count of 2
        record = adaptive.load(state)
        first, second = record.windows
        cases = {
            "an older copy without the second window": (
                AdaptiveRecord(record.task_id, record.baseline, (first,)), Problem.WINDOWS_MISSING, (2,)),
            "an older copy from the second iteration": (
                adaptive.load(tracked(1)), Problem.ITERATION_MISMATCH, (2,)),
            "progress put in the place of the second window": (
                AdaptiveRecord(record.task_id, record.baseline, (first, dataclasses.replace(
                    second, progressed=True, progress=("E-0001",), streak=0))), Problem.WINDOWS_CONTRADICTED, (2,)),
            "the second window made one that does not count": (
                AdaptiveRecord(record.task_id, record.baseline, (first, dataclasses.replace(
                    second, cause=Cause.VERIFICATION_NOT_RUN, streak=1))), Problem.WINDOWS_CONTRADICTED, (2,)),
        }
        for name, (changed, expected, iterations) in cases.items():
            with self.subTest(name):
                found = core._integrity(with_record(state, changed))
                self.assertEqual((found.problem, found.kind, found.iterations), (expected, "adaptive_inconsistent", iterations))
        # A window the history never recorded, added to start the count again.
        later = {**state, "iteration": 4}
        made_up = dataclasses.replace(flat(3, progressed=True), streak=0)
        found = core._integrity(with_record(later, AdaptiveRecord(record.task_id, None, (first, second, made_up))))
        self.assertEqual((found.problem, found.iterations, found.evidence),
                         (Problem.WINDOWS_CONTRADICTED, (3,), ("window_not_in_history",)))

    def test_a_window_recorded_twice_in_the_history_is_never_trusted(self):
        state = tracked(2)
        window = next(entry for entry in reversed(state["history"]) if entry["event"] == "progress_window")
        state["history"].append({**window, "id": f"WE-{len(state['history']) + 1:04d}"})
        found = core._integrity(state)
        self.assertEqual((found.problem, found.iterations), (Problem.WINDOW_DUPLICATED, (2,)))

    def test_a_start_the_history_names_is_on_record_and_names_events_of_this_history(self):
        state = tracked(2)
        record = adaptive.load(state)
        found = core._integrity(with_record(state, AdaptiveRecord(record.task_id, None, record.windows)))
        self.assertEqual((found.problem, found.iterations, found.evidence), (Problem.START_INCONSISTENT, (3,), ("start_missing",)))
        elsewhere = record.started(progress.Baseline.of(obs(iteration=3, events=("WE-0099",))))
        found = core._integrity(with_record(state, elsewhere))
        self.assertEqual((found.problem, found.evidence), (Problem.START_INCONSISTENT, ("start_reference_missing",)))
        # Every iteration whose start was named and that ended has its window, even when its event was cut away.
        cut = tracked(2)
        cut["history"] = [entry for entry in cut["history"] if not (entry["event"] == "progress_window"
                                                                     and entry["iteration"] == 2)]
        cut[KEY] = AdaptiveRecord(record.task_id, record.baseline, record.windows[:1]).to_dict()
        found = core._integrity(cut)
        self.assertEqual((found.problem, found.iterations, found.evidence),
                         (Problem.WINDOWS_MISSING, (2,), ("window_start_events",)))

    def test_a_window_or_a_start_of_another_iteration_is_never_trusted(self):
        ahead = tracked(2, current=False)
        ahead["iteration"] = 2  # the window of iteration 2 is recorded with iteration 3, never before
        found = core._integrity(ahead)
        self.assertEqual((found.problem, found.iterations, found.evidence),
                         (Problem.ITERATION_MISMATCH, (2,), ("window_after_current",)))
        moved = tracked(2)
        moved["iteration"] = 4
        found = core._integrity(moved)
        self.assertEqual((found.problem, found.iterations, found.evidence),
                         (Problem.ITERATION_MISMATCH, (3,), ("start_of_another",)))

    def test_an_adaptive_record_needs_a_task_bound_to_an_adaptive_policy(self):
        state = tracked(2)
        for name, record, evidence in (("no execution record", None, "execution_record_missing"),
                                       ("adaptive policy off", report_tests.opened(STANDARD), "policy_not_adaptive"),
                                       ("schema 1", report_tests.opened(None), "policy_not_adaptive")):
            with self.subTest(name):
                changed = {key: value for key, value in state.items() if key != execution.KEY}
                if record is not None:
                    changed[execution.KEY] = record.to_dict()
                found = core._integrity(changed)
                self.assertEqual((found.problem, found.kind, found.evidence),
                                 (Problem.POLICY_MISMATCH, "adaptive_inconsistent", (evidence,)))
        # An execution record that cannot be read is not judged here: the run pauses for it first.
        self.assertIsNone(core._integrity({**state, execution.KEY: {"version": 1}}))

    def test_the_check_reads_the_state_only_and_decides_the_same_each_time(self):
        for state in (tracked(2), {**tracked(2), "iteration": 4}, {key: value for key, value in tracked(1).items()
                                                                   if key != KEY}):
            before = copy.deepcopy(state)
            self.assertEqual(core._integrity(state), core._integrity(state))
            self.assertEqual(state, before)

    def test_every_problem_has_its_pause_words_and_an_issue_of_the_report(self):
        self.assertEqual(adaptive.PAUSE_KINDS, {"adaptive_unreadable", "adaptive_state_missing", "adaptive_inconsistent"})
        self.assertLessEqual(adaptive.PAUSE_KINDS, execution.ENGINE_KINDS)
        self.assertLessEqual(adaptive.PAUSE_KINDS, execreport.EXECUTION_KINDS)
        page = PAGE.read_text(encoding="utf-8")
        for item in Problem:
            with self.subTest(item):
                self.assertIn(adaptive.PAUSE_OF[item], adaptive.PAUSE_KINDS)
                level, blocking, message = execreport.ISSUES[str(item)]
                self.assertEqual((level, blocking), ("error", False))  # refused by the engine: no longer a known gap
                self.assertIn(adaptive.PROBLEM_WORDS[item], message)
                self.assertIn(f"A run pauses with {adaptive.PAUSE_OF[item]} before any agent call", message)
                self.assertIn(f"{item}:", page)  # a title in the Execution Center's integrity block


# --- the workflow ---------------------------------------------------------------------------------------------------

class Stagnated:
    """A task run to its `no_progress` pause: two windows without progress, iteration 3 not started."""

    def stagnated(self) -> tuple[str, Path, dict]:
        task_id, path = self.task()
        self.cli.plan({"content": "bad-1"}, CHANGES, {"content": "bad-2"}, CHANGES)
        state = self.go(task_id)
        self.assertEqual((state["last_error"]["kind"], state["iteration"], state["phase"]), ("no_progress", 3, "develop"))
        return task_id, path, state

    def write(self, path: Path, change) -> dict:
        state = self.saved(path)
        change(state)
        save_json(path / "state.json", state)
        return state


class EngineTests(Stagnated, test_adaptive.WorkflowCase):
    def assert_refused(self, task_id: str, path: Path, before: dict, kind: str, code: str) -> dict:
        """A Resume pauses with the problem before anything else: no check, no call, no attempt, nothing counted."""
        calls, checks = len(self.cli.calls), self.spy.checks
        records = len(core.evidence.read(path).records)
        state = self.go(task_id)
        self.assertEqual((state["status"], state["last_error"]["kind"], state["last_error"]["integrity"]["code"]),
                         ("paused", kind, code))
        self.assertEqual((len(self.cli.calls), self.spy.checks), (calls, checks))
        self.assertEqual(len(core.evidence.read(path).records), records)
        for name in ("iteration", "phase", "acceptance", "gate", "review", "agent_runs", execution.KEY, KEY):
            self.assertEqual(state.get(name), before.get(name), name)  # nothing advanced, charged, judged or replaced
        added = state["history"][len(before["history"]):]
        self.assertEqual([entry["event"] for entry in added], ["run_started", "task_paused"])
        self.assertEqual((added[-1]["reason"], added[-1]["integrity"]), (kind, state["last_error"]["integrity"]))
        self.assertIn("no agent was called", state["last_error"]["message"])
        self.assert_idempotent(task_id, path, state)
        self.assert_idempotent(task_id, path, state, auto_resume=True)
        return state

    def outlook(self, path: Path) -> dict:
        state = self.saved(path)
        return core.resume_outlook(path, state, core.effective_config(core.config(self.home), state), False)

    def test_a_lost_record_pauses_before_anything_and_the_count_survives_its_return(self):
        task_id, path, paused = self.stagnated()
        kept = copy.deepcopy(paused[KEY])
        state = self.write(path, lambda state: state.pop(KEY))
        before = self.outlook(path)
        self.assertEqual((before["waits"], before["refuses"], before["adaptive"]["code"]),
                         (None, "adaptive_state_missing", "ADAPTIVE_STATE_MISSING"))
        refused = self.assert_refused(task_id, path, state, "adaptive_state_missing", "ADAPTIVE_STATE_MISSING")
        self.assertEqual(refused["last_error"]["integrity"],
                         {"code": "ADAPTIVE_STATE_MISSING", "iterations": [1, 2],
                          "evidence": ["progress_window_events", "window_start_events", "adaptive_pause"]})
        self.assertIn("unknown, not zero", refused["last_error"]["message"])
        after = self.outlook(path)
        self.assertEqual((after["waits"], after["refuses"]), ("adaptive_state_missing", "adaptive_state_missing"))
        # Put back as it was saved: the next iteration starts, the count was kept, and the gate alone completes.
        self.write(path, lambda state: state.update({KEY: kept}))
        self.assertEqual((self.outlook(path)["waits"], self.outlook(path)["refuses"]), (None, None))
        self.cli.plan({"content": "good"}, {})
        done = self.go(task_id)
        self.assertEqual(done["status"], "done", done.get("last_error"))
        self.assertEqual([(item.iteration, item.streak) for item in self.windows_of(done)], [(1, 1), (2, 2)])
        self.assertEqual(len(self.named(done, "progress_window")), 2)
        self.assertEqual(self.roles(), ["developer", "reviewer"] * 3)
        self.assertEqual(execution.load(done).budget.line(execution.Unit.PROVIDER_CALLS).used, len(self.cli.calls))
        self.assertEqual(self.named(done, "task_completed")[0]["gate"]["decision"], "PASS")

    def test_every_inconsistency_pauses_before_anything_and_is_kept_as_it_was(self):
        task_id, path, paused = self.stagnated()
        saved = self.saved(path)
        record = adaptive.load(saved)
        first, second = record.windows

        def lowered(state):
            state[KEY] = AdaptiveRecord(record.task_id, None, (first, dataclasses.replace(
                second, progressed=True, progress=("E-0001",), streak=0))).to_dict()

        def duplicated(state):
            window = next(entry for entry in reversed(state["history"]) if entry["event"] == "progress_window")
            state["history"].append({**window, "id": f"WE-{len(state['history']) + 1:04d}"})

        def unbound(state):
            bound = execution.load(state)
            state[execution.KEY] = dataclasses.replace(bound, policy={**bound.policy, "adaptive": False}).to_dict()

        cases = (
            ("an older copy", lambda state: state.update({KEY: AdaptiveRecord(record.task_id, None, (first,)).to_dict()}),
             "adaptive_inconsistent", "ADAPTIVE_WINDOWS_MISSING"),
            ("a lowered count", lowered, "adaptive_inconsistent", "ADAPTIVE_WINDOWS_CONTRADICTED"),
            ("a window recorded twice", duplicated, "adaptive_inconsistent", "ADAPTIVE_WINDOW_DUPLICATED"),
            ("an iteration set back", lambda state: state.update(iteration=2), "adaptive_inconsistent",
             "ADAPTIVE_ITERATION_MISMATCH"),
            ("a policy that is not adaptive", unbound, "adaptive_inconsistent", "ADAPTIVE_POLICY_MISMATCH"),
            ("a truncated record", lambda state: state[KEY].pop("calls"), "adaptive_unreadable", "ADAPTIVE_RECORD_UNREADABLE"),
            ("a newer record", lambda state: state[KEY].update(version=adaptive.VERSION + 1), "adaptive_unreadable",
             "ADAPTIVE_RECORD_UNREADABLE"),
        )
        for name, change, kind, code in cases:
            with self.subTest(name):
                save_json(path / "state.json", saved)
                state = self.write(path, change)
                refused = self.assert_refused(task_id, path, state, kind, code)
                self.assertEqual(self.outlook(path)["waits"], kind)
                self.assertEqual(refused[KEY], state[KEY])
        # A pause holds for the problem it saved: another problem of the same kind pauses again, saying which.
        save_json(path / "state.json", saved)
        self.write(path, cases[0][1])
        self.assertEqual(self.go(task_id)["last_error"]["integrity"]["code"], "ADAPTIVE_WINDOWS_MISSING")
        state = self.write(path, lowered)
        again = self.go(task_id)
        self.assertEqual((again["last_error"]["kind"], again["last_error"]["integrity"]["code"]),
                         ("adaptive_inconsistent", "ADAPTIVE_WINDOWS_CONTRADICTED"))
        self.assertEqual([entry["event"] for entry in again["history"][len(state["history"]):]], ["run_started", "task_paused"])
        # The execution record removed too: while the task's runs or history show recorded calls, that record is missed
        # first (Step 05.1; since Step 15B.1 the history counts without the runs); without any of them, the adaptive
        # record itself shows that the task was bound to an adaptive policy.
        save_json(path / "state.json", saved)
        state = self.write(path, lambda state: state.pop(execution.KEY))
        self.assertEqual(self.go(task_id)["last_error"]["kind"], "execution_record_missing")
        shutil.rmtree(path / runfiles.RUNS)
        save_json(path / "state.json", state)
        self.assertEqual(self.outlook(path)["refuses"], "execution_record_missing")
        missed = self.go(task_id)
        self.assertEqual((missed["last_error"]["kind"], missed["last_error"]["integrity"]["evidence"]),
                         ("execution_record_missing", ["attempt_events", "execution_pauses", "progress_windows"]))
        self.assertEqual(len(self.cli.calls), 4)
        state = self.write(path, lambda state: state.update(history=[
            entry for entry in state["history"] if execution.record_lost({"id": state["id"], "history": [entry]}) is None]))
        self.assertEqual(self.outlook(path)["refuses"], "adaptive_inconsistent")
        refused = self.assert_refused(task_id, path, state, "adaptive_inconsistent", "ADAPTIVE_POLICY_MISMATCH")
        self.assertNotIn(execution.KEY, refused)  # no record was opened from the project's configuration
        self.assertEqual(len(self.cli.calls), 4)

    def test_turning_the_project_s_execution_off_never_lifts_the_pause_or_the_policy(self):
        task_id, path, paused = self.stagnated()
        kept = copy.deepcopy(paused[KEY])
        self.configure(execution=None)
        state = self.write(path, lambda state: state.pop(KEY))
        self.assert_refused(task_id, path, state, "adaptive_state_missing", "ADAPTIVE_STATE_MISSING")
        self.configure(execution={"enabled": False, "profile": "standard", "adaptive": False})
        self.assertEqual(self.go(task_id)["last_error"]["kind"], "adaptive_state_missing")
        # Put back: the task is still bound to its adaptive policy, whatever the project says now.
        self.write(path, lambda state: state.update({KEY: kept}))
        self.cli.plan({"content": "bad-3"}, CHANGES)
        again = self.go(task_id)
        self.assertEqual((again["last_error"]["kind"], again["iteration"]), ("no_progress", 4))
        self.assertEqual([item.streak for item in self.windows_of(again)], [1, 2, 3])

    def test_a_record_lost_before_any_window_is_found_by_the_start_its_history_names(self):
        self.configure(execution={**ADAPTIVE, "continuation": {"checkpoint_resume": False}})
        task_id, path = self.task()
        self.cli.plan({"max_turns": True, "turns": 30, "content": "draft"})
        paused = self.go(task_id)
        self.assertEqual(paused["last_error"]["kind"], "max_turns")
        self.assertEqual([entry[MARK] for entry in self.named(paused, "development_started")], ["started"])
        start = adaptive.load(paused).baseline
        state = self.write(path, lambda state: state.pop(KEY))
        refused = self.assert_refused(task_id, path, state, "adaptive_state_missing", "ADAPTIVE_STATE_MISSING")
        self.assertEqual(refused["last_error"]["integrity"]["evidence"], ["window_start_events"])
        save_json(path / "state.json", paused)
        state = self.write(path, lambda state: state.update({KEY: AdaptiveRecord.open(task_id).to_dict()}))
        self.assert_refused(task_id, path, state, "adaptive_inconsistent", "ADAPTIVE_START_INCONSISTENT")
        # Put back: the Resume keeps the start taken before the first call, and says so.
        save_json(path / "state.json", paused)
        self.cli.plan({"content": "bad"}, CHANGES)
        state = self.go(task_id)
        first = self.windows_of(state)[0]
        self.assertEqual((first.start.fingerprint, first.cause), (start.boundary.fingerprint, Cause.VERIFIED_WINDOW))
        self.assertEqual([entry[MARK] for entry in self.named(state, "development_started")][:2], ["started", "kept"])

    def test_a_task_saved_before_window_starts_were_named_runs_as_it_did(self):
        task_id, path, paused = self.stagnated()
        state = self.write(path, lambda state: [entry.pop(MARK, None) for entry in state["history"]])
        self.assertIsNone(core._integrity(state))
        self.cli.plan({"content": "good"}, {})
        done = self.go(task_id)
        self.assertEqual(done["status"], "done", done.get("last_error"))
        self.assertEqual([item.streak for item in self.windows_of(done)], [1, 2])

    def test_a_window_whose_start_could_not_be_observed_neither_counts_nor_resets_the_count(self):
        real = progress.observe

        def observe(path, state, workspace, **options):
            if state["iteration"] in (1, 3) and "fingerprint" not in options:
                raise OSError("the start of this iteration cannot be observed")
            return real(path, state, workspace, **options)

        self.configure(max_iterations=5)
        task_id, path = self.task()
        self.cli.plan(*[plan for number in range(1, 5) for plan in ({"content": f"bad-{number}"}, CHANGES)])
        with patch("patchrondo.progress.observe", side_effect=observe):
            state = self.go(task_id)
        # The first start lost: the record is kept all the same, so that the history's mark always has its record.
        self.assertEqual([(item.iteration, item.cause, item.streak) for item in self.windows_of(state)],
                         [(1, Cause.BASELINE_UNAVAILABLE, 0), (2, Cause.VERIFIED_WINDOW, 1),
                          (3, Cause.BASELINE_UNAVAILABLE, 1), (4, Cause.VERIFIED_WINDOW, 2)])
        self.assertEqual((state["last_error"]["kind"], state["iteration"]), ("no_progress", 5))
        self.assertEqual([entry[MARK] for entry in self.named(state, "development_started")],
                         ["unavailable", "started", "unavailable", "started"])
        self.assertIsNone(core._integrity(state))

    def test_every_checkpoint_of_a_run_is_relied_on_and_verified_progress_starts_the_count_again(self):
        found = []
        real = core._save

        def save(path, state):
            found.append(core._integrity(state))
            real(path, state)

        task_id, path = self.task()
        self.cli.plan({"content": "bad-1"}, CHANGES, {"content": "good"}, CHANGES, {"content": "good"}, {})
        with patch("patchrondo.core._save", side_effect=save):
            state = self.go(task_id)
        self.assertEqual(state["status"], "done", state.get("last_error"))
        self.assertEqual([(item.iteration, item.progressed, item.streak) for item in self.windows_of(state)],
                         [(1, False, 1), (2, True, 0)])
        self.assertGreater(len(found), 10)
        self.assertEqual(set(found), {None})  # developer, tests, review and the next iteration: every save holds

    def test_a_window_whose_checkpoint_write_was_interrupted_is_counted_once(self):
        task_id, path = self.task()
        real, fired = core.save_json, []

        def interrupted(target, state):
            if target.name == "state.json" and not fired and any(entry.get("event") == "progress_window"
                                                                 for entry in state["history"]):
                fired.append(target)
                text = json.dumps(state)
                (target.parent / ".tmp-interrupted").write_text(text[:len(text) // 2], encoding="utf-8")
                raise Crash()  # killed while the window's checkpoint was written: never replaced
            return real(target, state)

        self.cli.plan({"content": "bad-1"}, CHANGES)
        with patch("patchrondo.core.save_json", side_effect=interrupted), self.assertRaises(Crash):
            self.go(task_id)
        saved = self.saved(path)  # the review's checkpoint, whole
        self.assertEqual((saved["phase"], saved["iteration"], self.windows_of(saved)), ("review", 1, []))
        self.assertIsNone(core._integrity(saved))
        self.cli.plan(CHANGES, {"content": "bad-2"}, CHANGES)
        state = self.go(task_id)
        self.assertEqual([(item.iteration, item.streak) for item in self.windows_of(state)], [(1, 1), (2, 2)])
        self.assertEqual(len(self.named(state, "progress_window")), 2)
        self.assertEqual(state["last_error"]["kind"], "no_progress")
        self.assertTrue((path / ".tmp-interrupted").exists())  # what the lost write left is read by nothing

    def test_a_continuation_that_was_due_never_starts_beside_the_problem(self):
        self.configure(tests=False)
        task_id, path = self.task()
        self.cli.plan({"max_turns": True, "turns": 41})
        real = runfiles.allocate

        def allocate(path_, iteration, phase, ordinal):
            if ordinal == 2:
                raise Crash()  # the continuation is saved as STARTING, with its decision, and never gets a folder
            return real(path_, iteration, phase, ordinal)

        with patch("patchrondo.core.runfiles.allocate", side_effect=allocate), self.assertRaises(Crash):
            self.go(task_id)
        kept = copy.deepcopy(self.saved(path)[KEY])
        self.write(path, lambda state: state.pop(KEY))
        refused = self.go(task_id)
        self.assertEqual((refused["last_error"]["kind"], len(self.cli.calls)), ("adaptive_state_missing", 1))
        self.assertEqual(len(self.named(refused, "continuation_started")), 1)  # the decision saved before the crash only
        step = execution.load(refused).step
        self.assertEqual([(item.attempt_id, item.termination) for item in step.attempts],
                         [("CX-0001", execution.Termination.EXITED), ("CX-0002", execution.Termination.NOT_STARTED)])
        self.assertEqual(execution.load(refused).budget.line(execution.Unit.PROVIDER_CALLS).used, 1)
        self.assert_idempotent(task_id, path, refused)
        # Put back: the continuation that was due is carried out then, at its size, and only then.
        self.write(path, lambda state: state.update({KEY: kept}))
        state = self.go(task_id)
        self.assertEqual(len(self.cli.calls), 2)
        self.assertEqual(self.named(state, "continuation_started")[-1].get("resumed"), True)

    def test_a_quota_retry_that_is_due_never_calls_beside_the_problem(self):
        task_id, path = self.task()
        self.cli.plan({"quota": True})
        paused = self.go(task_id, auto_resume=True, clock=lambda: core.recovery.utcnow())
        self.assertEqual((paused["last_error"]["kind"], self.events(paused).count("recovery_scheduled")), ("quota", 1))
        self.write(path, lambda state: state.pop(KEY))
        later = lambda: datetime.now(timezone.utc) + timedelta(days=2)  # noqa: E731 - every planned retry is due
        refused = self.go(task_id, auto_resume=True, clock=later)
        self.assertEqual((refused["status"], refused["last_error"]["kind"]), ("paused", "adaptive_state_missing"))
        self.assertEqual((len(self.cli.calls), self.events(refused).count("recovery_scheduled")), (1, 1))
        self.assert_idempotent(task_id, path, refused, auto_resume=True, clock=later)

    def test_a_request_for_tests_is_refused_while_the_record_cannot_be_relied_on(self):
        self.configure(tests=False)
        task_id, path = self.task()
        self.cli.plan({"content": "draft"})
        self.assertEqual(self.go(task_id)["last_error"]["kind"], "tests_disabled")
        self.write(path, lambda state: state.pop(KEY))
        drafted = core.draft_tests(self.home, task_id, environment=self.spy)
        self.assertEqual((drafted["test_draft"]["status"], drafted["test_draft"]["kind"]),
                         ("failed", "adaptive_state_missing"))
        self.assertEqual((len(self.cli.calls), drafted["last_error"]["kind"]), (1, "tests_disabled"))
        self.assertEqual(execution.load(drafted).budget.line(execution.Unit.PROVIDER_CALLS).used, 1)


class ReportTests(Stagnated, report_tests.AppCase):
    """The execution report, from the engine's own rule: what a Resume would do, and never a count of zero."""

    def files(self, path: Path) -> dict:
        return {str(file.relative_to(path)): file.read_bytes() for file in sorted(path.rglob("*")) if file.is_file()}

    def test_the_view_says_what_the_engine_does_before_and_after_the_pause(self):
        task_id, path, paused = self.stagnated()
        view = self.view(task_id)
        resume = {item["kind"]: item for item in view["actions"]}["resume"]
        self.assertEqual((view["integrity"]["status"], view["progress"]["streak"], resume["available"]), ("ok", 2, True))
        self.write(path, lambda state: state.pop(KEY))
        before = self.files(path)
        view = self.view(task_id)
        self.assertEqual(self.files(path), before)  # read only: nothing written, locked or started
        issue = view["integrity"]["issues"][0]
        self.assertEqual((view["integrity"]["status"], issue["code"], issue["release_blocking"]),
                         ("error", "ADAPTIVE_STATE_MISSING", False))
        self.assertIn("unknown, not zero", issue["message"])
        self.assertEqual((view["progress"]["state"], view["progress"]["streak"], view["progress"]["streak_basis"]),
                         ("unavailable", None, "unavailable"))
        self.assertEqual(view["progress"]["integrity"]["code"], "ADAPTIVE_STATE_MISSING")
        resume = {item["kind"]: item for item in view["actions"]}["resume"]
        self.assertEqual((resume["available"], resume["why"]),
                         (False, "A Resume would pause before any agent call: adaptive_state_missing"))
        refused = self.go(task_id)
        view = self.view(task_id)
        blocker = view["blocker"]
        self.assertEqual((blocker["kind"], blocker["source"], blocker["message_from"]),
                         ("adaptive_state_missing", "execution", "engine"))
        self.assertEqual(blocker["integrity"], refused["last_error"]["integrity"])
        resume = {item["kind"]: item for item in view["actions"]}["resume"]
        self.assertEqual((resume["available"], resume["why"]),
                         (False, "A Resume would return the saved state: adaptive_state_missing"))
        self.assertIn("ADAPTIVE_STATE_MISSING", "\n".join(execreport.rows(refused)))

    def test_each_problem_is_the_same_for_the_engine_the_outlook_and_the_view(self):
        task_id, path, paused = self.stagnated()
        saved = self.saved(path)
        record = adaptive.load(saved)
        for name, change in (("missing", lambda state: state.pop(KEY)),
                             ("older", lambda state: state.update({KEY: AdaptiveRecord(
                                 record.task_id, None, record.windows[:1]).to_dict()})),
                             ("unreadable", lambda state: state.update({KEY: {"windows": "many"}}))):
            with self.subTest(name):
                save_json(path / "state.json", saved)
                state = self.write(path, change)
                found = core._integrity(state)
                outlook = core.resume_outlook(path, state, core.effective_config(core.config(self.home), state), False)
                view = self.view(task_id)
                self.assertEqual(outlook["refuses"], found.kind)
                self.assertIn(str(found.problem), [item["code"] for item in view["integrity"]["issues"]])
                self.assertFalse({item["kind"]: item for item in view["actions"]}["resume"]["available"])
                self.assertIsNone(view["progress"]["streak"])
                self.assertEqual(self.go(task_id)["last_error"]["kind"], found.kind)


if __name__ == "__main__":
    unittest.main()
