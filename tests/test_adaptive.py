"""Adaptive decision policy (Phase 2.5, Step 12): progress signals turned into a bounded course of the workflow.

The policy itself is pure (`adaptive.py`, and the developer's rule of
`execution.next_call`): most tests give it observations and records built by
hand, as `test_progress` and `test_auto_continuation` do. The workflow's two
points (the end of an iteration, the developer's continuation) are checked
on tasks run with the emulated CLI of `test_attempts`, reached only through
`patchrondo.providers.execute`, with a developer that writes what its plan
says and a reviewer that can ask for changes. No real CLI is started.
"""
import ast
import copy
import dataclasses
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import outcomes  # noqa: E402
from test_attempts import Crash, FakeCLI  # noqa: E402
from test_budgets import BudgetCase  # noqa: E402
from test_progress import A, B, C, OTHER, TASK, attempt, crit, finding, obs, rec  # noqa: E402

from patchrondo import adaptive, core, execution, process, progress  # noqa: E402
from patchrondo.adaptive import AdaptiveRecord, Cause, Course, Reason  # noqa: E402
from patchrondo.execution import (AttemptOutcome, CallLimits, ContinuationMode, Declined, ExecutionProfile,  # noqa: E402
                                  ExecutionRecord, Phase, Source, Termination, Unit, Usage)
from patchrondo.progress import Change, Signal  # noqa: E402
from patchrondo.storage import read_json, save_json  # noqa: E402

ADAPTIVE = {"enabled": True, "profile": "standard", "adaptive": True}
ISSUE = {"severity": "high", "path": "feature.txt", "description": "The feature is not finished.",
         "kind": "CODE_CHANGES_REQUIRED", "finding_id": "", "criterion_id": ""}
SOURCE = Path(adaptive.__file__)


# --- windows built by hand ------------------------------------------------------------------------------------------

def window(start: progress.Observation, end: progress.Observation, iteration: int = 1, streak: int = 0) -> adaptive.Window:
    return adaptive.summarize(progress.Baseline.of(start), end, iteration, streak)


def review(identifier: str, on: str = B, result: str = "changes_requested") -> dict:
    return rec(identifier, result, kind="review", check=None, on=on)


def windows(*items: adaptive.Window, task: str = TASK) -> AdaptiveRecord:
    """A record of these windows as iterations 1, 2, … in order, each counted from the ones before it."""
    record = AdaptiveRecord.open(task)
    for number, item in enumerate(items, 1):
        record = record.recorded(dataclasses.replace(item, iteration=number, streak=adaptive._after(
            record.streak, item.progressed, item.cause)))
    return record


def told(record: AdaptiveRecord, threshold: int = 2, first: int = 1) -> list[dict]:
    """The `progress_window` events the engine saves with these windows, one per window, numbered from `first`."""
    events = []
    for number, item in enumerate(record.windows):
        upto = dataclasses.replace(record, windows=record.windows[:number + 1], baseline=None, calls=())
        events.append({"version": 1, "id": f"WE-{first + number:04d}", "task_id": record.task_id,
                       "event": "progress_window", "at": "2026-11-11T10:00:00+00:00", "iteration": item.iteration,
                       "phase": "review", **adaptive.decide(upto, threshold, item.iteration).brief(limits=False),
                       **item.event()})
    return events


def ruled(*items: adaptive.Window, threshold: int = 2) -> adaptive.Ruling:
    record = windows(*items)
    return adaptive.decide(record, threshold, record.windows[-1].iteration)


def hashed(seen: progress.Observation) -> progress.Observation:
    """An observation whose records carry digests of the form the ledger writes (SHA-256), as a kept start needs."""
    records = tuple(dataclasses.replace(item, digest=hashlib.sha256(item.id.encode()).hexdigest()) for item in seen.records)
    head = records[-1].digest if records else ""
    return dataclasses.replace(seen, records=records, boundary=dataclasses.replace(seen.boundary, ledger_head=head))


def flat(iteration: int, *, cause: Cause = Cause.VERIFIED_WINDOW, repeated=(), progressed=False,
         regressed=False) -> adaptive.Window:
    """A window as recorded, for counting: only what the count and the ruling read."""
    edge = adaptive.Edge(A, 1, "", 1)
    return adaptive.Window(iteration, edge, edge, "NO_VERIFIED_PROGRESS", progressed, regressed, cause, True, True,
                           ("E-0001",) if progressed else (), ("E-0002",) if regressed else (), (), tuple(repeated), (), 0)


# --- records of a step built by hand --------------------------------------------------------------------------------

STEP = {Unit.CLAUDE_TURNS: 400, Unit.PROVIDER_CALLS: 5, Unit.SECONDS: 13500}
CALL = CallLimits(40, Source.PROFILE, 2700, Source.PROFILE)
REVIEW_CALL = CallLimits(None, Source.NOT_APPLICABLE, 2700, Source.PROFILE)


def stepped(policy=ADAPTIVE, step=None, phase=Phase.DEVELOP, provider="claude") -> ExecutionRecord:
    record = ExecutionRecord.open(TASK, {Unit.PROVIDER_CALLS: 60, Unit.SECONDS: 162000}, policy=policy)
    limits = dict(step or STEP)
    if provider != "claude":
        limits.pop(Unit.CLAUDE_TURNS, None)
    return record.begin_step(1, phase, provider, limits, CALL if provider == "claude" else REVIEW_CALL,
                             ExecutionProfile.STANDARD)


def made(record: ExecutionRecord, before: str | None = A, after: str | None = A, *,
         outcome=AttemptOutcome.TURN_LIMIT_REACHED, termination=Termination.EXITED, kind=None,
         continuing: bool | None = None) -> ExecutionRecord:
    """A call of the current step that ended: a continuation from the second call on, unless told otherwise."""
    step = record.step
    continuing = bool(step.attempts) if continuing is None else continuing
    record, item = record.new_attempt(
        started_at="2026-11-11T10:00:00+00:00", workspace_before=before,
        continuation=ContinuationMode.CHECKPOINT_RESUME if continuing else ContinuationMode.NONE,
        call=step.call if continuing else None)
    kind = kind or {AttemptOutcome.TURN_LIMIT_REACHED: "max_turns", AttemptOutcome.TIMEOUT: "timeout",
                    AttemptOutcome.INVALID_FINAL_OUTPUT: "invalid_output", AttemptOutcome.QUOTA_EXHAUSTED: "quota"}.get(outcome)
    turns = Usage.reported(Unit.CLAUDE_TURNS, 10) if item.provider == "claude" else item.turns
    ended = item.end(outcome, ended_at="2026-11-11T10:05:00+00:00", elapsed_seconds=100, termination=termination,
                     failure_kind=kind, workspace_after=after, turns=turns)
    return record.update(ended)


class Case(unittest.TestCase):
    def assertCourse(self, ruling: adaptive.Ruling, course: Course, reason: Reason) -> None:
        self.assertEqual((ruling.course, ruling.reason), (course, reason), ruling.brief())


# --- the windows of an iteration ------------------------------------------------------------------------------------

class WindowTests(Case):
    def test_a_first_passing_check_is_verified_progress_and_never_a_completion(self):
        found = window(obs(), obs(fingerprint=B, records=(rec("E-0001", on=B), review("E-0002"))))
        self.assertEqual((found.progressed, found.regressed, found.cause), (True, False, Cause.VERIFIED_WINDOW))
        self.assertEqual(found.progress, ("E-0001",))
        ruling = ruled(found)
        self.assertCourse(ruling, Course.CONTINUE_ALLOWED, Reason.VERIFIED_PROGRESS)
        self.assertEqual((ruling.progress, ruling.basis, ruling.streak), (Signal.VERIFIED_PROGRESS, progress.Trust.VERIFIED, 0))
        self.assertIn("not completion", ruling.recommendation)
        # A ruling has nothing a reader could take for a status of the task, an approval or a gate.
        fields = {item.name for item in dataclasses.fields(adaptive.Ruling)}
        self.assertFalse(fields & {"status", "done", "approved", "verdict", "gate", "action", "completed"})

    def test_verified_progress_starts_the_count_again(self):
        record = windows(flat(1), flat(2, progressed=True), flat(3))
        self.assertEqual([item.streak for item in record.windows], [1, 0, 1])
        self.assertCourse(adaptive.decide(record, 2, 3), Course.CONTINUE_ALLOWED, Reason.BELOW_THRESHOLD)

    def test_a_repeated_identical_pass_is_not_progress_again(self):
        start = obs(records=(rec("E-0001", on=A),))
        found = window(start, obs(fingerprint=B, records=(rec("E-0001", on=A), rec("E-0002", on=B), review("E-0003"))))
        self.assertEqual((found.progressed, found.cause, found.streak), (False, Cause.VERIFIED_WINDOW, 1))
        self.assertEqual(found.classification, "OBSERVED_ACTIVITY")  # the files changed; nothing verified advanced

    def test_two_verified_windows_without_progress_reach_the_default_threshold_one_does_not(self):
        one = windows(flat(1, repeated=("RF-001",)))
        self.assertCourse(adaptive.decide(one, 2, 1), Course.CONTINUE_ALLOWED, Reason.BELOW_THRESHOLD)
        two = windows(flat(1, repeated=("RF-001",)), flat(2, repeated=("RF-001", "RF-002")))
        ruling = adaptive.decide(two, 2, 2)
        self.assertCourse(ruling, Course.PAUSE_STAGNATION, Reason.NO_PROGRESS_WINDOWS)
        self.assertEqual((ruling.streak, ruling.threshold, ruling.windows, ruling.repeated_findings),
                         (2, 2, (1, 2), ("RF-001",)))
        # A finding first reported in the first window of the count and again in the next one is the same problem.
        absent = ruled(flat(1, repeated=()), dataclasses.replace(flat(2, repeated=("RF-001",)), findings_new=("RF-002",)))
        self.assertEqual(absent.repeated_findings, ())  # not reported in the first window of the count
        new_only = ruled(dataclasses.replace(flat(1), findings_new=("RF-001",)), flat(2, repeated=("RF-001",)))
        self.assertEqual(new_only.repeated_findings, ("RF-001",))
        self.assertEqual(ruled(flat(1, repeated=("RF-001",))).repeated_findings, ())  # one window repeats nothing yet
        self.assertEqual((ruling.progress, ruling.basis), (Signal.NO_VERIFIED_PROGRESS, progress.Trust.VERIFIED))
        self.assertCourse(adaptive.decide(two, 3, 2), Course.CONTINUE_ALLOWED, Reason.BELOW_THRESHOLD)
        self.assertCourse(adaptive.decide(windows(flat(1)), 1, 1), Course.PAUSE_STAGNATION, Reason.NO_PROGRESS_WINDOWS)

    def test_a_window_without_verification_is_not_counted_and_keeps_the_count(self):
        # The developer changed the files and nothing was verified: activity, neither progress nor stagnation.
        found = window(obs(), obs(fingerprint=B), streak=1)
        self.assertEqual((found.cause, found.streak, found.files_changed), (Cause.VERIFICATION_NOT_RUN, 1, True))
        ruling = ruled(flat(1), found)
        self.assertCourse(ruling, Course.DEFER_UNVERIFIED, Reason.WINDOW_NOT_COUNTED)
        self.assertEqual((ruling.streak, ruling.progress, ruling.basis, ruling.cause),
                         (1, Signal.UNKNOWN, progress.Trust.UNKNOWN, Cause.VERIFICATION_NOT_RUN))

    def test_a_missing_fingerprint_is_never_counted(self):
        found = window(obs(), obs(fingerprint=None, records=(rec("E-0001", on=B), review("E-0002"))), streak=1)
        self.assertEqual((found.cause, found.progressed, found.streak), (Cause.SNAPSHOT_UNKNOWN, False, 1))
        self.assertIn("SNAPSHOT_UNKNOWN", found.unknown)
        self.assertCourse(ruled(flat(1), found), Course.DEFER_UNVERIFIED, Reason.WINDOW_NOT_COUNTED)

    def test_stale_positive_evidence_is_neither_regression_nor_progress(self):
        # The pass of the start no longer applies to the files: invalidated, and no failure shows anything.
        start = obs(records=(rec("E-0001", on=A),))
        found = window(start, obs(fingerprint=B, records=(rec("E-0001", on=A), review("E-0002"))))
        self.assertEqual((found.regressed, found.progressed, found.cause), (False, False, Cause.VERIFIED_WINDOW))
        self.assertNotIn(found.classification, ("REGRESSION", "VERIFIED_PROGRESS"))
        # A pass again after an earlier pass had gone stale is kept, not advanced.
        stale = obs(fingerprint=B, records=(rec("E-0001", on=A),))
        again = window(stale, obs(fingerprint=C, records=(rec("E-0001", on=A), rec("E-0002", on=C), review("E-0003", C))))
        self.assertEqual((again.progressed, again.regressed), (False, False))

    def test_contradictory_evidence_is_not_counted(self):
        end = obs(fingerprint=B, records=(rec("E-0001", on=B), rec("E-0002", "failed", on=B), review("E-0003")))
        found = window(obs(), end, streak=1)
        self.assertEqual((found.cause, found.progressed, found.regressed, found.streak),
                         (Cause.EVIDENCE_CONTRADICTED, False, False, 1))

    def test_a_confirmed_regression_pauses_with_its_records(self):
        start = obs(records=(rec("E-0001", on=A),))
        found = window(start, obs(fingerprint=B, records=(rec("E-0001", on=A), rec("E-0002", "failed", on=B),
                                                          review("E-0003"))))
        self.assertEqual((found.regressed, found.regression), (True, ("E-0001", "E-0002")))
        ruling = ruled(found)
        self.assertCourse(ruling, Course.PAUSE_REGRESSION, Reason.REGRESSION)
        self.assertEqual((ruling.references, ruling.progress, ruling.basis),
                         (("E-0001", "E-0002"), Signal.REGRESSION, progress.Trust.VERIFIED))
        # A regression decides over progress made in the same window, and the count of stagnation starts again.
        both = window(obs(records=(rec("E-0001", on=A), rec("E-0002", "failed", check="lint", on=A))),
                      obs(fingerprint=B, records=(rec("E-0001", on=A), rec("E-0002", "failed", check="lint", on=A),
                                                  rec("E-0003", "failed", on=B), rec("E-0004", check="lint", on=B),
                                                  review("E-0005"))))
        self.assertEqual((both.progressed, both.regressed, both.streak), (True, True, 0))
        self.assertCourse(ruled(both), Course.PAUSE_REGRESSION, Reason.REGRESSION)

    def test_a_first_failure_or_an_inconclusive_check_is_never_a_regression(self):
        first = window(obs(), obs(fingerprint=B, records=(rec("E-0001", "failed", on=B), review("E-0002"))))
        self.assertEqual((first.regressed, first.cause, first.streak), (False, Cause.VERIFIED_WINDOW, 1))
        start = obs(records=(rec("E-0001", on=A),))
        error = window(start, obs(fingerprint=B, records=(rec("E-0001", on=A), rec("E-0002", "error", on=B),
                                                          review("E-0003"))))
        self.assertEqual((error.regressed, error.cause), (False, Cause.NOT_CONCLUSIVE))

    def test_a_valid_request_for_changes_is_a_verified_window_without_progress(self):
        found = window(obs(), obs(fingerprint=B, records=(review("E-0001"),)))
        self.assertEqual((found.cause, found.progressed, found.regressed), (Cause.VERIFIED_WINDOW, False, False))
        # A review of other files than those at the end verifies nothing about them.
        other = window(obs(), obs(fingerprint=B, records=(review("E-0001", on=C),)), streak=1)
        self.assertEqual((other.cause, other.streak), (Cause.VERIFICATION_NOT_APPLICABLE, 1))

    def test_findings_reported_again_are_named_and_count_as_no_progress(self):
        start = obs(records=(review("E-0001", A),), findings=(finding("RF-001", reported=("E-0001",)),))
        end = obs(fingerprint=B, records=(review("E-0001", A), review("E-0002")),
                  findings=(finding("RF-001", reported=("E-0001", "E-0002")), finding("RF-002", reported=("E-0002",))))
        found = window(start, end)
        self.assertEqual((found.findings_repeated, found.findings_new, found.progressed), (("RF-001",), ("RF-002",), False))

    def test_a_finding_resolved_by_a_record_that_counts_is_progress_a_claim_is_not(self):
        start = obs(records=(review("E-0001", A),), findings=(finding("RF-001", reported=("E-0001",)),))
        resolved = obs(fingerprint=B, records=(review("E-0001", A), rec("E-0002", on=B), review("E-0003")),
                       findings=(finding("RF-001", "RESOLVED", reported=("E-0001",), resting=("E-0002",)),))
        self.assertTrue(window(start, resolved).progressed)
        claimed = obs(fingerprint=B, records=(review("E-0001", A), review("E-0002")),
                      findings=(finding("RF-001", "RESOLVED", reported=("E-0001",), resting=("E-0001",)),))
        found = window(start, claimed)
        self.assertEqual((found.progressed, found.cause), (False, Cause.VERIFIED_WINDOW))
        self.assertNotEqual(found.classification, "VERIFIED_PROGRESS")

    def test_a_window_whose_start_was_not_kept_or_cannot_be_restored_is_not_counted(self):
        end = obs(fingerprint=B, records=(rec("E-0001", on=B), review("E-0002")))
        for baseline, iteration in ((None, 1), (progress.Baseline.of(obs(iteration=1)), 2)):
            with self.subTest(iteration=iteration):
                found = adaptive.summarize(baseline, dataclasses.replace(
                    end, boundary=dataclasses.replace(end.boundary, iteration=iteration)), iteration, 3)
                self.assertEqual((found.cause, found.classification, found.progressed, found.streak),
                                 (Cause.BASELINE_UNAVAILABLE, None, False, 3))
        # A ledger that no longer holds the start's records as it read them: nothing earlier is invented.
        start = obs(records=(rec("E-0001", on=A),))
        moved = obs(fingerprint=B, records=(rec("E-0009", on=B), review("E-0002")))
        self.assertEqual(window(start, moved).cause, Cause.BASELINE_UNAVAILABLE)
        lost = obs(fingerprint=B, records=())
        self.assertEqual(window(start, lost).cause, Cause.BASELINE_UNAVAILABLE)
        # The same IDs with other hashes: an edited or restarted ledger, which only the hash chain tells apart.
        edited = obs(fingerprint=B, records=(rec("E-0001", "failed", on=A), review("E-0002")))
        edited = dataclasses.replace(edited, records=(dataclasses.replace(edited.records[0], digest="h-edited"),
                                                      edited.records[1]))
        self.assertIsNone(progress.Baseline.of(start).restore(edited))
        self.assertEqual(window(start, edited).cause, Cause.BASELINE_UNAVAILABLE)
        self.assertEqual(adaptive.summarize(progress.Baseline.of(start), None, 1, 2).cause, Cause.OBSERVATION_UNAVAILABLE)

    def test_a_call_whose_effects_are_unknown_or_an_unreadable_source_keeps_the_window_out(self):
        end = obs(fingerprint=B, records=(review("E-0001"),),
                  attempts=(attempt("CX-0001", termination="released"),))
        self.assertEqual(window(obs(attempts=()), end).cause, Cause.EFFECTS_UNKNOWN)
        unreadable = obs(fingerprint=B, records=(review("E-0001"),), unreadable=(progress.Source.FINDINGS,))
        self.assertEqual(window(obs(), unreadable).cause, Cause.SOURCE_UNREADABLE)

    def test_windows_of_other_tasks_or_iterations_are_never_compared(self):
        with self.assertRaises(ValueError):
            adaptive.summarize(progress.Baseline.of(obs()), obs(iteration=2), 1)
        other = obs(task=OTHER, fingerprint=B, records=(review("E-0001"),))
        self.assertEqual(window(obs(), other).cause, Cause.BASELINE_UNAVAILABLE)
        self.assertIsNone(progress.Baseline.of(obs()).restore(other))

    def test_the_same_inputs_give_the_same_window_and_ruling(self):
        start = obs(records=(rec("E-0001", "failed", on=A),), findings=(finding("RF-001", reported=("E-0001",)),))
        end = obs(fingerprint=B, records=(rec("E-0001", "failed", on=A), rec("E-0002", "failed", on=B), review("E-0003")),
                  findings=(finding("RF-001", reported=("E-0001", "E-0003")),))
        before = (copy.deepcopy(start), copy.deepcopy(end))
        first, second = window(start, end, streak=1), window(start, end, streak=1)
        self.assertEqual(first, second)
        self.assertEqual((start, end), before)
        self.assertEqual(ruled(flat(1), first), ruled(flat(1), second))


class BaselineTests(Case):
    """A start kept between runs is assessed as the observation it was taken from."""

    PAIRS = (
        (obs(), obs(fingerprint=B, records=(rec("E-0001", on=B), review("E-0002")))),
        (obs(records=(rec("E-0001", on=A),)), obs(fingerprint=B, records=(rec("E-0001", on=A), rec("E-0002", "failed", on=B)))),
        (obs(records=(rec("E-0001", "failed", on=A),), criteria=(crit("AC-01"),)),
         obs(fingerprint=B, records=(rec("E-0001", "failed", on=A), rec("E-0002", on=B, criteria=("AC-01",))),
             criteria=(crit("AC-01", "VERIFIED", ("E-0002",)),))),
        (obs(records=(rec("E-0001", on=C),)), obs(fingerprint=B, records=(rec("E-0001", on=C), rec("E-0002", on=B)))),
        (obs(records=(review("E-0001", A),), findings=(finding("RF-001", reported=("E-0001",)),),
             attempts=(attempt("CX-0001"),), events=("WE-0001", "WE-0002")),
         obs(fingerprint=B, records=(review("E-0001", A), review("E-0002")),
             findings=(finding("RF-001", reported=("E-0001", "E-0002")),),
             attempts=(attempt("CX-0001"), attempt("CX-0002", before=A, after=B)), events=("WE-0001", "WE-0002", "WE-0003"))),
        (obs(fingerprint=None), obs(fingerprint=B, records=(review("E-0001"),))),
    )

    def test_a_restored_start_gives_the_assessment_of_the_start_itself(self):
        for number, (start, end) in enumerate(self.PAIRS):
            with self.subTest(number):
                restored = progress.Baseline.of(start).restore(end)
                self.assertIsNotNone(restored)
                self.assertEqual(progress.assess(restored, end), progress.assess(start, end))

    def test_a_start_that_did_not_trust_its_ledger_is_never_restored(self):
        start = obs(records=(rec("E-0001", on=A, trusted=False),))
        end = obs(fingerprint=B, records=(rec("E-0001", on=A, trusted=False), review("E-0002")))
        self.assertIsNone(progress.Baseline.of(start).restore(end))

    def test_the_kept_start_round_trips_through_the_record(self):
        for number, (start, end) in enumerate(self.PAIRS):
            start, end = hashed(start), hashed(end)
            with self.subTest(number):
                record = AdaptiveRecord(TASK, progress.Baseline.of(start))
                again = AdaptiveRecord.from_dict(record.to_dict())
                self.assertEqual(again, record)
                self.assertEqual(progress.assess(again.baseline.restore(end), end), progress.assess(start, end))


# --- the record ----------------------------------------------------------------------------------------------------

class RecordTests(Case):
    def test_an_iteration_is_counted_once(self):
        record = windows(flat(1))
        with self.assertRaises(adaptive.InvalidRecord):
            record.recorded(dataclasses.replace(flat(1), streak=2))
        with self.assertRaises(adaptive.InvalidRecord):
            record.recorded(dataclasses.replace(flat(2), streak=5))  # not what the windows before it count

    def test_a_count_that_does_not_follow_its_windows_or_a_record_of_another_shape_is_refused(self):
        raw = windows(flat(1), flat(2)).to_dict()
        for change in (lambda r: r["windows"][1].update(streak=0), lambda r: r["windows"][1].update(iteration=1),
                       lambda r: r.update(version=0), lambda r: r.update(extra=1), lambda r: r.pop("windows"),
                       lambda r: r["windows"][0].update(cause="stalled"), lambda r: r["windows"][0].update(progress=["x"]),
                       lambda r: r["windows"][0].update(progressed=True), lambda r: r.update(task_id="T-1"),
                       lambda r: r["windows"][0].update(streak=True)):
            broken = copy.deepcopy(raw)
            change(broken)
            with self.subTest(broken=broken), self.assertRaises(adaptive.InvalidRecord):
                AdaptiveRecord.from_dict(broken)
        newer = {**raw, "version": 2}
        with self.assertRaises(adaptive.InvalidRecord) as raised:
            AdaptiveRecord.from_dict(newer)
        self.assertTrue(raised.exception.newer)

    def test_different_tasks_never_share_a_count(self):
        record = windows(flat(1), flat(2))
        state = {"id": OTHER, adaptive.KEY: record.to_dict()}
        with self.assertRaises(adaptive.InvalidRecord):
            adaptive.load(state)
        with self.assertRaises(adaptive.InvalidRecord):
            AdaptiveRecord(TASK, progress.Baseline.of(obs(task=OTHER)))
        with self.assertRaises(adaptive.InvalidRecord):
            AdaptiveRecord(TASK, progress.Baseline.of(obs(iteration=1)), (flat(1),))  # a start at or before its windows
        self.assertIsNone(adaptive.load({"id": TASK}))
        self.assertEqual(adaptive.load({"id": TASK, adaptive.KEY: record.to_dict()}), record)

    def test_the_policy_applies_only_to_a_task_bound_to_an_adaptive_policy(self):
        self.assertIsNone(adaptive.threshold_of(None))
        self.assertIsNone(adaptive.threshold_of(stepped(policy=None)))
        self.assertIsNone(adaptive.threshold_of(stepped(policy={"enabled": True, "profile": "standard"})))
        self.assertEqual(adaptive.threshold_of(stepped()), 2)
        self.assertEqual(adaptive.threshold_of(stepped(policy={**ADAPTIVE, "no_progress_windows": 4})), 4)


# --- a developer's calls in one step --------------------------------------------------------------------------------

class CallTests(Case):
    def ruling(self, record: ExecutionRecord) -> tuple[execution.NextCall, adaptive.Ruling | None]:
        decided = execution.next_call(record)
        return decided, adaptive.of_call(decided, record, TASK, 1)

    def test_a_call_that_changed_the_files_is_activity_and_the_step_goes_on(self):
        decided, ruling = self.ruling(made(stepped(), A, B))
        self.assertTrue(decided.allowed)
        self.assertCourse(ruling, Course.CONTINUE_ALLOWED, Reason.FILES_CHANGED)
        self.assertEqual((ruling.progress, ruling.basis), (Signal.OBSERVED_ACTIVITY, progress.Trust.OBSERVED))
        # Several continuations, as long as the files keep changing and the budgets admit a call.
        record = made(made(made(stepped(), A, B), B, C), C, A)
        self.assertTrue(execution.next_call(record).allowed)

    def test_calls_that_leave_the_files_unchanged_twice_stop_the_step_as_observed_not_verified(self):
        decided, ruling = self.ruling(made(stepped(), A, A))
        self.assertTrue(decided.allowed)  # once: another call may still change them
        self.assertCourse(ruling, Course.CONTINUE_ALLOWED, Reason.FILES_UNCHANGED)
        decided, ruling = self.ruling(made(made(stepped(), A, A), A, A))
        self.assertEqual(decided.declined, Declined.IDLE_CALLS)
        self.assertCourse(ruling, Course.PAUSE_STAGNATION, Reason.IDLE_CALLS)
        self.assertEqual((ruling.progress, ruling.basis, ruling.idle, ruling.threshold),
                         (Signal.NO_VERIFIED_PROGRESS, progress.Trust.OBSERVED, 2, execution.IDLE_CALLS))
        self.assertNotIn("regress", ruling.recommendation.lower())
        # A call that changed them between two that did not breaks the run.
        self.assertTrue(execution.next_call(made(made(made(stepped(), A, A), A, B), B, B)).allowed)

    def test_a_call_whose_effect_on_the_files_was_not_measured(self):
        decided, ruling = self.ruling(made(stepped(), None, A))
        self.assertTrue(decided.allowed)  # the first continuation, as before Step 12
        self.assertCourse(ruling, Course.DEFER_UNVERIFIED, Reason.FIRST_CALL_NOT_MEASURED)
        decided, ruling = self.ruling(made(made(stepped(), A, B), B, None))
        self.assertEqual(decided.declined, Declined.FILES_NOT_MEASURED)
        self.assertCourse(ruling, Course.PAUSE_UNCERTAIN, Reason.FILES_NOT_MEASURED)
        self.assertEqual((ruling.progress, ruling.basis), (Signal.UNKNOWN, progress.Trust.UNKNOWN))

    def test_every_earlier_rule_decides_before_the_adaptive_one(self):
        two = {**STEP, Unit.PROVIDER_CALLS: 2}
        cases = (
            # The budget refuses a third call, however much the files changed: the profile is the upper bound.
            (made(made(stepped(step=two), A, B), B, C), Declined.BUDGET),
            # ... and over two idle calls: the budget is the reason given.
            (made(made(stepped(step=two), A, A), A, A), Declined.BUDGET),
            (made(stepped(), A, B, outcome=AttemptOutcome.TIMEOUT, termination=Termination.STOPPED),
             Declined.NOT_A_TURN_LIMIT),
            (made(stepped(), A, B, outcome=AttemptOutcome.QUOTA_EXHAUSTED), Declined.NOT_A_TURN_LIMIT),
            (made(stepped(), A, B, termination=Termination.UNVERIFIED), Declined.NOT_SETTLED),
        )
        for record, reason in cases:
            with self.subTest(reason):
                decided, ruling = self.ruling(record)
                self.assertEqual((decided.declined, decided.allowed), (reason, False))
                if ruling is not None:
                    self.assertCourse(ruling, Course.NO_ADAPTIVE_ACTION, Reason.HARD_LIMIT)

    def test_a_released_call_of_the_step_is_never_followed(self):
        record = stepped()
        record, item = record.new_attempt(started_at="2026-11-11T10:00:00+00:00", workspace_before=A)
        record = record.release(item.attempt_id, ended_at="2026-11-11T11:00:00+00:00")
        decided, ruling = self.ruling(made(record, A, B, continuing=False))
        self.assertEqual(decided.declined, Declined.RELEASED_ATTEMPT)
        self.assertCourse(ruling, Course.NO_ADAPTIVE_ACTION, Reason.HARD_LIMIT)

    def test_the_reviewer_makes_one_new_review_whatever_its_budget(self):
        record = stepped(phase=Phase.REVIEW, provider="codex", step={Unit.PROVIDER_CALLS: 5, Unit.SECONDS: 13500})
        once = made(record, A, A, outcome=AttemptOutcome.INVALID_FINAL_OUTPUT)
        self.assertTrue(execution.next_call(once).allowed)
        self.assertIsNone(adaptive.of_call(execution.next_call(once), once, TASK, 1))  # not the adaptive policy's
        twice = made(once, A, A, outcome=AttemptOutcome.INVALID_FINAL_OUTPUT)
        self.assertEqual(execution.next_call(twice).declined, Declined.LIMIT_REACHED)
        self.assertEqual(execution.continuation_bound(twice.step), 1)

    def test_a_task_that_did_not_opt_in_gets_no_ruling(self):
        record = made(stepped(policy={"enabled": True, "profile": "standard"}), A, B)
        self.assertIsNone(adaptive.of_call(execution.next_call(record), record, TASK, 1))

    def test_the_same_record_gives_the_same_decision(self):
        record = made(made(stepped(), A, A), A, B)
        self.assertEqual(self.ruling(record), self.ruling(copy.deepcopy(record)))

    def test_the_bound_shown_is_what_the_step_budget_leaves_after_its_first_call(self):
        self.assertEqual(execution.continuation_bound(stepped().step), 4)
        self.assertEqual(execution.continuation_bound(stepped(step={**STEP, Unit.PROVIDER_CALLS: 2}).step), 1)


# --- the workflow ---------------------------------------------------------------------------------------------------

class Scripted(FakeCLI):
    """The emulated CLI with a developer that writes `content` into feature.txt and a reviewer that may ask for changes."""

    def claude(self, argv, cwd, stdin, reviewer, plan):
        answer = super().claude(argv, cwd, stdin, reviewer, plan)
        if not reviewer and "content" in plan:
            (Path(cwd) / "feature.txt").write_text(plan["content"], encoding="utf-8")
        return answer

    def codex(self, argv, cwd, stdin, reviewer, plan):
        if reviewer and plan.get("verdict") == "CHANGES_REQUESTED":
            text = json.dumps({"verdict": "CHANGES_REQUESTED", "summary": "Fake review.",
                               "issues": plan.get("issues", [ISSUE]), "criteria": outcomes(stdin, "NOT_ASSESSED")})
            Path(argv[argv.index("--output-last-message") + 1]).write_text(text, encoding="utf-8")
            return [{"type": "thread.started", "thread_id": "fake"},
                    {"type": "turn.completed", "usage": {"input_tokens": 1, "output_tokens": 1}}], 0, ""
        return super().codex(argv, cwd, stdin, reviewer, plan)


CHANGES = {"verdict": "CHANGES_REQUESTED"}


class WorkflowCase(BudgetCase):
    EXECUTION = ADAPTIVE

    def setUp(self):
        super().setUp()
        self.cli = Scripted()
        guard = patch("patchrondo.providers.execute", side_effect=self.cli)
        guard.start()
        self.addCleanup(guard.stop)

    def configure(self, *, max_iterations: int = 4, **options) -> None:
        super().configure(**options)
        cfg = read_json(self.home / "config.json")
        cfg["workflow"]["max_iterations"] = max_iterations
        save_json(self.home / "config.json", cfg)

    def windows_of(self, state: dict) -> list:
        record = adaptive.load(state)
        return [] if record is None else list(record.windows)

    def roles(self) -> list[str]:
        return [call["role"] for call in self.cli.calls]

    def named(self, state: dict, name: str) -> list[dict]:
        return [entry for entry in state["history"] if entry["event"] == name]


class IterationTests(WorkflowCase):
    def test_two_verified_iterations_without_progress_pause_then_a_resume_starts_the_next_one(self):
        task_id, path = self.task()
        self.cli.plan({"content": "bad-1"}, CHANGES, {"content": "bad-2"}, CHANGES)
        state = self.go(task_id)
        self.assertEqual((state["status"], state["last_error"]["kind"], state["phase"], state["iteration"]),
                         ("paused", "no_progress", "develop", 3))
        found = self.windows_of(state)
        self.assertEqual([(item.iteration, item.cause, item.progressed, item.regressed, item.streak) for item in found],
                         [(1, Cause.VERIFIED_WINDOW, False, False, 1), (2, Cause.VERIFIED_WINDOW, False, False, 2)])
        self.assertEqual(found[1].findings_repeated, ("RF-001",))
        error = state["last_error"]
        self.assertEqual({key: error["adaptive"][key] for key in ("course", "reason", "streak", "threshold", "windows",
                                                                   "repeated_findings")},
                         {"course": "PAUSE_STAGNATION", "reason": "no_progress_windows", "streak": 2, "threshold": 2,
                          "windows": [1, 2], "repeated_findings": ["RF-001"]})
        self.assertIn("2 iterations in a row (iterations 1, 2) were verified without any verified progress",
                      error["message"])
        # The events say why each window counted, and the pause says why it paused: references and codes only.
        events = self.named(state, "progress_window")
        self.assertEqual([(entry["iteration"], entry["course"], entry["streak"]) for entry in events],
                         [(1, "CONTINUE_ALLOWED", 1), (2, "PAUSE_STAGNATION", 2)])
        self.assertEqual(events[0]["window"]["cause"], "verified_window")
        self.assertEqual(self.named(state, "task_paused")[-1]["adaptive"]["reason"], "no_progress_windows")
        # Not an approval, not a verdict, not a failed criterion: the reviews asked for changes, the code is not approved.
        self.assertEqual([entry["verdict"] for entry in self.named(state, "review_completed")],
                         ["CHANGES_REQUESTED", "CHANGES_REQUESTED"])
        self.assertNotIn("code_approved", self.events(state))
        self.assertNotEqual(state["acceptance"]["code"]["status"], "APPROVED")
        self.assertEqual(self.roles(), ["developer", "reviewer", "developer", "reviewer"])

        # The user's Resume starts the third iteration; nothing is counted twice and the count is kept.
        self.cli.plan({"content": "good"}, {})
        done = self.go(task_id)
        self.assertEqual(done["status"], "done", done.get("last_error"))
        self.assertEqual([item.streak for item in self.windows_of(done)], [1, 2])  # an approval records no window
        self.assertEqual(len(self.named(done, "progress_window")), 2)
        self.assertEqual(self.roles(), ["developer", "reviewer"] * 3)
        commands = [entry for entry in core.evidence.read(path).records if entry["kind"] == "command"]
        self.assertEqual(len(commands), 3)  # one run of the check per iteration, never repeated
        self.assertEqual(execution.load(done).budget.line(Unit.PROVIDER_CALLS).used, len(self.cli.calls))
        self.assertEqual(self.named(done, "task_completed")[0]["gate"]["decision"], "PASS")

    def test_a_check_that_passed_and_then_fails_pauses_with_a_regression(self):
        task_id, path = self.task()
        self.cli.plan({"content": "good"}, CHANGES, {"content": "bad"}, CHANGES)
        state = self.go(task_id)
        self.assertEqual((state["status"], state["last_error"]["kind"], state["iteration"]), ("paused", "regression", 3))
        first, second = self.windows_of(state)
        self.assertEqual((first.progressed, first.streak), (True, 0))  # the first pass: progress, not completion
        self.assertTrue(second.regressed)
        self.assertEqual(len(second.regression), 2)
        self.assertEqual(state["last_error"]["adaptive"]["references"], list(second.regression))
        self.assertIn("ended with a regression that the evidence ledger shows", state["last_error"]["message"])
        self.assertEqual([entry["course"] for entry in self.named(state, "progress_window")],
                         ["CONTINUE_ALLOWED", "PAUSE_REGRESSION"])

    def test_an_iteration_handed_back_at_validation_records_its_window_too(self):
        # Approved code, then a check by the user that failed: the iteration ends at validation, not at a review.
        task_id, _ = core.create_task(self.home, title="Feature", description="Create feature.txt",
                                      acceptance=["Tests pass", "Verified inside Mod Organizer 2"],
                                      developer="claude", reviewer="codex")
        self.cli.plan({"content": "good"}, {})
        waiting = self.go(task_id)
        self.assertEqual((waiting["phase"], waiting["last_error"]["kind"]), ("validate", "awaiting_validation"))
        self.assertEqual(self.windows_of(waiting), [])  # an approval records no window
        core.attach_evidence(self.home, task_id, "AC-02", summary="The mod does not load", passed=False)
        self.cli.plan({"content": "good"}, {})
        state = self.go(task_id)
        self.assertEqual((state["phase"], state["iteration"], state["last_error"]["kind"]),
                         ("validate", 2, "awaiting_validation"))
        self.assertEqual(self.events(state).count("validation_failed"), 1)
        first = self.windows_of(state)[0]
        self.assertEqual((first.iteration, first.progressed, first.streak), (1, True, 0))  # its passing check counted
        self.assertEqual([entry["iteration"] for entry in self.named(state, "progress_window")], [1])

    def test_a_task_without_the_adaptive_policy_decides_as_before(self):
        plans = ({"content": "bad-1"}, CHANGES, {"content": "bad-2"}, CHANGES)
        results = []
        for section in ({"enabled": True, "profile": "standard"}, None):
            with self.subTest(section=section):
                self.configure(execution=section, max_iterations=2)
                self.cli.calls.clear()
                task_id, path = self.task()
                self.cli.plan(*plans)
                state = self.go(task_id)
                self.assertEqual((state["status"], state["last_error"]), ("blocked", "max_iterations_reached"))
                self.assertNotIn(adaptive.KEY, state)
                self.assertNotIn("progress_window", self.events(state))
                results.append([name for name in self.events(state) if not name.startswith("attempt_")])
        self.assertEqual(results[0], results[1])

    def test_a_crash_before_the_window_was_saved_counts_it_once(self):
        task_id, path = self.task()
        real = core._end_window

        def crash_after(*args, **kwargs):
            real(*args, **kwargs)
            raise Crash()  # the window was made in memory, never saved

        self.cli.plan({"content": "bad-1"}, CHANGES)
        with patch("patchrondo.core._end_window", side_effect=crash_after), self.assertRaises(Crash):
            self.go(task_id)
        saved = self.saved(path)
        self.assertEqual((saved["phase"], saved["iteration"]), ("review", 1))
        self.assertEqual(self.windows_of(saved), [])
        self.cli.plan(CHANGES, {"content": "bad-2"}, CHANGES)
        state = self.go(task_id)  # the review is asked again, as for any crash there; its window is counted once
        self.assertEqual([(item.iteration, item.streak) for item in self.windows_of(state)], [(1, 1), (2, 2)])
        self.assertEqual(len(self.named(state, "progress_window")), 2)
        self.assertEqual(state["last_error"]["kind"], "no_progress")

    def test_a_crash_after_the_pause_never_resets_the_count(self):
        task_id, path = self.task()
        self.cli.plan({"content": "bad-1"}, CHANGES, {"content": "bad-2"}, CHANGES)
        paused = self.go(task_id)
        kept = paused[adaptive.KEY]
        self.cli.plan({"crash": "running"})
        with self.assertRaises(Crash):
            self.go(task_id)  # the third iteration's developer is lost while it runs
        saved = self.saved(path)
        self.assertEqual(saved[adaptive.KEY]["windows"], kept["windows"])
        self.assertEqual(adaptive.load(saved).streak, 2)
        self.assertEqual(adaptive.load(saved).baseline.boundary.iteration, 3)

    def test_a_resume_never_moves_the_start_of_a_window(self):
        # The developer changes the files and stops at its turn limit; the Resume of the step keeps the start that was
        # taken before its first call, so the window measures the whole iteration.
        self.configure(execution={**ADAPTIVE, "continuation": {"checkpoint_resume": False}})
        task_id, path = self.task()
        self.cli.plan({"max_turns": True, "turns": 30, "content": "draft"})
        paused = self.go(task_id)
        self.assertEqual(paused["last_error"]["kind"], "max_turns")
        before = execution.load(paused).step.attempts[0].workspace_before
        self.assertEqual(adaptive.load(paused).baseline.boundary.fingerprint, before)
        self.cli.plan({"content": "bad"}, CHANGES)
        state = self.go(task_id)
        first = self.windows_of(state)[0]
        self.assertEqual((first.start.fingerprint, first.files_changed), (before, True))
        self.assertEqual(len(self.named(state, "progress_window")), 1)

    def test_an_unreadable_or_newer_adaptive_record_pauses_and_is_kept(self):
        for broken in ({"version": 2, "task_id": "T-000000000000"}, {"windows": "many"}, None):
            with self.subTest(broken=broken):
                self.spy.checks = 0
                task_id, path = self.task()
                state = self.saved(path)
                state[adaptive.KEY] = broken
                save_json(path / "state.json", state)
                paused = self.go(task_id)
                self.assertEqual((paused["status"], paused["last_error"]["kind"]), ("paused", "adaptive_unreadable"))
                self.assertEqual(paused[adaptive.KEY], broken)
                self.assertEqual((len(self.cli.calls), self.spy.checks), (0, 0))  # before any check or call
                self.assert_idempotent(task_id, path, paused)
                self.cli.calls.clear()

    def test_quota_stays_with_recovery_and_no_continuation_or_window_follows_it(self):
        task_id, path = self.task()
        self.cli.plan({"quota": True})
        state = self.go(task_id, auto_resume=True, clock=lambda: core.recovery.utcnow())
        self.assertEqual((state["status"], state["last_error"]["kind"]), ("paused", "quota"))
        self.assertIn("recovery_scheduled", self.events(state))
        self.assertFalse([name for name in self.events(state) if name.startswith(("continuation_", "progress_"))])
        self.assertEqual(len(self.cli.calls), 1)

    def test_a_timeout_is_never_continued(self):
        task_id, path = self.task()
        self.cli.plan({"timeout": True, "content": "draft"})
        state = self.go(task_id)
        self.assertEqual((state["status"], state["last_error"]["kind"]), ("paused", "timeout"))
        self.assertFalse([name for name in self.events(state) if name.startswith("continuation_")])
        self.assertEqual(len(self.cli.calls), 1)


class StepTests(WorkflowCase):
    def go_until_paused(self, plans: list[dict]) -> tuple[dict, Path]:
        self.configure(tests=False)  # stops at the test consent after the developer's step
        task_id, path = self.task()
        self.cli.plan(*plans)
        return self.go(task_id), path

    def test_the_standard_profile_keeps_its_two_calls_per_developer_step(self):
        state, _ = self.go_until_paused([{"max_turns": True, "turns": 30, "content": f"draft-{n}"} for n in range(5)])
        self.assertEqual((state["last_error"]["kind"], len(self.cli.calls)), ("max_turns", 2))
        self.assertEqual(self.named(state, "continuation_declined")[-1]["reason"], "budget")
        started = self.named(state, "continuation_started")
        self.assertEqual((len(started), started[0]["of"]), (1, 1))
        self.assertEqual(started[0]["adaptive"]["reason"], "files_changed")

    def test_the_deep_profile_keeps_its_three_calls_and_files_that_change_use_them(self):
        self.configure(execution={**ADAPTIVE, "profile": "deep_autonomous"})
        calls = []
        real = core._tree_declined

        def counted(held, live):
            calls.append(held.get("attempt"))
            return real(held, live)

        with patch("patchrondo.core._tree_declined", side_effect=counted):
            state, _ = self.go_until_paused([{"max_turns": True, "turns": 41, "content": f"draft-{n}"} for n in range(5)])
        self.assertEqual(len(self.cli.calls), 3)
        self.assertEqual([entry["continuation"] for entry in self.named(state, "continuation_started")], [1, 2])
        self.assertEqual([entry["of"] for entry in self.named(state, "continuation_started")], [2, 2])
        self.assertEqual(self.named(state, "continuation_declined")[-1]["reason"], "budget")
        # Each continuation passed the process check again (D4): the policy never skips it for a later call.
        self.assertEqual(calls, ["CX-0001", "CX-0002"])
        self.assertEqual(execution.load(state).step.budget.line(Unit.PROVIDER_CALLS).used, 3)

    def test_a_continuation_uses_what_the_budgets_have_left_and_never_more_than_the_step(self):
        limits = {"call": {role: {"claude_turns": 40, "seconds": 2700} for role in ("developer", "reviewer")},
                  "phase": {role: {"claude_turns": 100, "provider_calls": 4, "seconds": 10800}
                            for role in ("developer", "reviewer")},
                  "task": {"provider_calls": 60, "seconds": 162000}}
        self.configure(execution={"enabled": True, "profile": "custom", "adaptive": True, "limits": limits})
        state, _ = self.go_until_paused([{"max_turns": True, "turns": turns, "content": f"draft-{turns}-{n}"}
                                         for n, turns in enumerate((40, 40, 20, 5))])
        turns = [call["argv"][call["argv"].index("--max-turns") + 1] for call in self.cli.calls]
        self.assertEqual(turns, ["40", "40", "20"])  # lowered to the 20 turns left, never raised
        self.assertTrue(all(call["timeout"] <= 2700 for call in self.cli.calls))
        self.assertEqual(self.named(state, "continuation_declined")[-1]["budget"]["unit"], "claude_turns")
        record = execution.load(state)
        self.assertEqual((record.step.budget.line(Unit.CLAUDE_TURNS).used, record.budget.line(Unit.PROVIDER_CALLS).used),
                         (100, 3))

    def test_files_left_unchanged_twice_stop_the_step_with_an_observed_reason(self):
        self.configure(execution={**ADAPTIVE, "profile": "deep_autonomous"})
        state, _ = self.go_until_paused([{"max_turns": True, "turns": 41}, {"max_turns": True, "turns": 41}])
        self.assertEqual(len(self.cli.calls), 2)
        declined = self.named(state, "continuation_declined")[-1]
        self.assertEqual((declined["reason"], declined["adaptive"]["course"], declined["adaptive"]["basis"]),
                         ("idle_calls", "PAUSE_STAGNATION", "OBSERVED"))
        self.assertIn("observed, not a verified lack of progress", state["last_error"]["message"])
        self.assertEqual(state["last_error"]["kind"], "max_turns")  # the failure keeps its kind

    @unittest.skipUnless(sys.platform == "win32", "the native Windows rule")
    def test_a_real_cli_on_native_windows_is_never_continued(self):
        held = {"tree": process.JOB, "refused": False, "ended": True, "left": False}
        self.assertEqual(core._tree_declined(held, True)[0], Declined.WINDOWS_NOT_VALIDATED)
        self.assertEqual(core._tree_declined(held, False), (None, {}))
        self.assertFalse(core.WINDOWS_REAL_CONTINUATION)


class StructureTests(unittest.TestCase):
    def test_the_policy_reads_writes_and_starts_nothing(self):
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
        imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.level == 1
                    for alias in node.names}
        self.assertEqual(imported, {"acceptance", "evidence", "execution", "findings", "history", "progress", "Trust",
                                    "Change", "Signal"})
        forbidden = {"new_attempt", "update", "release", "reconcile", "begin_step", "charged", "append", "invalidate",
                     "observe", "settle", "approved", "save_json", "atomic_text", "write_text", "write_bytes", "open",
                     "evaluate", "admission", "sized_call", "next_call", "unlink", "mkdir"}
        calls = {(node.func.value.id if isinstance(node.func.value, ast.Name) else "", node.func.attr)
                 for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)}
        local = {"count", "criteria", "found", "raw"}  # local lists and dicts: they write no record
        self.assertFalse({(owner, name) for owner, name in calls if name in forbidden and owner not in local})
        self.assertFalse([node for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                          and node.func.id in ("open", "exec", "eval")])

    def test_the_courses_are_not_the_gate_s_actions(self):
        from patchrondo import gate
        self.assertFalse({str(item) for item in Course} & {str(item) for item in gate.Action})
        self.assertNotIn("CONTINUE", {str(item) for item in Course})

    def test_core_uses_the_policy_at_its_two_points_only(self):
        tree = ast.parse(Path(core.__file__).read_text(encoding="utf-8"))
        users = {function.name for function in ast.walk(tree) if isinstance(function, ast.FunctionDef)
                 for node in ast.walk(function) if isinstance(node, ast.Attribute)
                 and isinstance(node.value, ast.Name) and node.value.id == "adaptive"}
        # Step 15A: the integrity of the record (`_integrity`, its message, the idempotent Resume of its pauses in
        # `run_task` and `resume_outlook`): reading and refusing only.
        self.assertEqual(users, {"_adaptive", "_start_window", "_keep_calls", "_end_window", "_halt_message", "__init__",
                                 "_attempt", "_next_call", "_integrity", "_integrity_message", "run_task",
                                 "resume_outlook"})


if __name__ == "__main__":
    unittest.main()
