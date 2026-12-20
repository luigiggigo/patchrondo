"""Execution reporting and its dashboard API (Phase 2.5, Step 13): one read-only view of a task's Adaptive Execution.

Most views are built from records made by hand with the records' own API
(`ExecutionRecord.open`, `begin_step`, `new_attempt`, `AttemptRecord.end`,
`release`, `reconcile`; `AdaptiveRecord.recorded`), as `test_adaptive` does.
A few come from tasks run with the emulated CLI of `test_attempts`, reached
only through `patchrondo.providers.execute`, and are read through the real
`App` and the real dashboard server. No real CLI is ever started.
"""
import ast
import copy
import dataclasses
import json
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import patch
import zipfile
import io

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_adaptive  # noqa: E402
import test_native_resume  # noqa: E402
from support import ServerCase  # noqa: E402

from patchrondo import adaptive, bundle, core, execreport, execution, gate, report, sessions  # noqa: E402
from patchrondo.app import App, Conflict  # noqa: E402
from patchrondo.execution import (AttemptOutcome, Availability, CallLimits, ContinuationMode, ExecutionProfile,  # noqa: E402
                                  ExecutionRecord, Phase, ResumeChoice, Source, Termination, Unit, Usage)
from patchrondo.storage import read_json, save_json  # noqa: E402
from patchrondo.workspace import Project  # noqa: E402

TASK = test_adaptive.TASK
ADAPTIVE = {"enabled": True, "profile": "standard", "adaptive": True}
STANDARD = {"enabled": True, "profile": "standard"}
TASK_LIMITS = {Unit.PROVIDER_CALLS: 60, Unit.SECONDS: 162000}
STEP = {Unit.CLAUDE_TURNS: 400, Unit.PROVIDER_CALLS: 2, Unit.SECONDS: 13500}
CALL = CallLimits(40, Source.PROFILE, 2700, Source.PROFILE)
CODEX_CALL = CallLimits(None, Source.NOT_APPLICABLE, 2700, Source.PROFILE)
AT, LATER = "2026-11-21T10:00:00+00:00", "2026-11-21T10:05:00+00:00"
FINGERPRINT_A, FINGERPRINT_B = "a" * 64, "b" * 64
SESSION_ID = "5e550001-0000-4000-8000-000000000000"
SOURCE = Path(execreport.__file__)


# --- records built by hand -------------------------------------------------------------------------------------------

def opened(policy=ADAPTIVE, task=TASK, limits=None) -> ExecutionRecord:
    return ExecutionRecord.open(task, dict(limits or TASK_LIMITS), policy=policy)


def step(record: ExecutionRecord, iteration=1, phase=Phase.DEVELOP, provider="claude", limits=None) -> ExecutionRecord:
    budget = dict(limits or STEP)
    if provider != "claude":
        budget.pop(Unit.CLAUDE_TURNS, None)
    return record.begin_step(iteration, phase, provider, budget, CALL if provider == "claude" else CODEX_CALL,
                             ExecutionProfile.STANDARD)


def started(record: ExecutionRecord, *, continuing=False, draft=None, **options) -> tuple[ExecutionRecord, execution.AttemptRecord]:
    return record.new_attempt(started_at=AT, workspace_before=options.pop("before", FINGERPRINT_A), draft=draft,
                              continuation=ContinuationMode.CHECKPOINT_RESUME if continuing else ContinuationMode.NONE,
                              call=record.step.call if continuing else None, **options)


def ended(record: ExecutionRecord, outcome=AttemptOutcome.COMPLETED, *, termination=Termination.EXITED, kind=None,
          turns=None, tokens=None, after=FINGERPRINT_B, elapsed=100, continuing=False, session=None) -> ExecutionRecord:
    record, item = started(record, continuing=continuing)
    kind = kind or {AttemptOutcome.TURN_LIMIT_REACHED: "max_turns", AttemptOutcome.INVALID_FINAL_OUTPUT: "invalid_review",
                    AttemptOutcome.TIMEOUT: "timeout"}.get(outcome)
    claude = item.provider == "claude"
    turns_usage = (Usage.reported(Unit.CLAUDE_TURNS, turns) if claude else item.turns)
    tokens_usage = Usage.reported(Unit.TOKENS, tokens)
    return record.update(item.end(outcome, ended_at=LATER, elapsed_seconds=elapsed, termination=termination,
                                  failure_kind=kind, workspace_after=after, turns=turns_usage, tokens=tokens_usage,
                                  session=session))


def event(number: int, name: str, iteration=1, phase="develop", task=TASK, **details) -> dict:
    return {"version": 1, "id": f"WE-{number:04d}", "task_id": task, "event": name, "at": AT, "iteration": iteration,
            "phase": phase, **details}


def state_of(record=None, *, adaptive_record=None, history=(), status="paused", phase="develop", iteration=1,
             last_error=None, task=TASK, **extra) -> dict:
    state = {"id": task, "title": "Feature", "status": status, "phase": phase, "iteration": iteration,
             "developer": "claude", "reviewer": "codex", "history": list(history), "last_error": last_error,
             "updated_at": AT, "worktree": "/private/worktree", "base_sha": "0" * 40, "tests": []}
    if record is not None:
        state[execution.KEY] = record.to_dict()
    if adaptive_record is not None:
        state[adaptive.KEY] = adaptive_record.to_dict()
    state.update(extra)
    return state


def keys_of(value) -> set:
    """Every key of every object in a JSON value."""
    if isinstance(value, dict):
        return set(value) | {key for item in value.values() for key in keys_of(item)}
    if isinstance(value, list):
        return {key for item in value for key in keys_of(item)}
    return set()


def attempt(view: dict, ident: str) -> dict:
    return next(item for item in view["attempts"]["items"] if item["id"] == ident)


def line(lines: list[dict], unit: str) -> dict:
    return next(item for item in lines if item["unit"] == unit)


# --- the view, from records built by hand ----------------------------------------------------------------------------

class ModeTests(unittest.TestCase):
    def test_a_legacy_task_gains_no_attempt_budget_or_section_and_nothing_is_changed(self):
        state = state_of(history=[event(1, "run_started"), event(2, "development_started")], status="paused",
                         last_error={"kind": "max_turns", "message": "The developer reached its turn limit"})
        before = copy.deepcopy(state)
        view = execreport.build(state)
        self.assertEqual(state, before)
        self.assertEqual((view["mode"], view["record"]["state"], view["policy"]), ("legacy", "absent", None))
        self.assertEqual((view["attempts"]["total"], view["attempts"]["items"]), (0, []))
        self.assertEqual((view["budgets"]["state"], view["budgets"]["task"], view["budgets"]["step"]),
                         ("not_applicable", None, None))
        self.assertEqual((view["progress"]["state"], view["progress"]["streak"]), ("not_applicable", None))
        self.assertEqual(view["integrity"], {"status": "ok", "issues": []})
        self.assertEqual(execreport.rows(state), [])  # report.md of a task never recorded keeps the sections it had
        self.assertEqual((view["schema"], view["version"]), (execreport.SCHEMA, 1))

    def test_an_adaptive_task_without_attempts_has_its_budget_and_no_count_yet(self):
        view = execreport.build(state_of(opened(), status="ready"))
        self.assertEqual((view["mode"], view["record"], view["attempts"]["total"]),
                         ("adaptive_enabled", {"state": "present", "schema": 2, "problem": None, "evidence": []}, 0))
        self.assertEqual([(item["unit"], item["limit"], item["charged"], item["remaining"], item["state"])
                          for item in view["budgets"]["task"]["lines"]],
                         [("provider_calls", 60, 0, 60, "available"), ("seconds", 162000, 0, 162000, "available")])
        self.assertIsNone(view["budgets"]["step"])
        progress = view["progress"]
        self.assertEqual((progress["state"], progress["streak"], progress["streak_basis"], progress["threshold"]),
                         ("no_window_recorded", 0, "no_window_recorded", 2))

    def test_the_bound_policy_and_the_profile_are_shown_as_the_task_was_bound(self):
        narrowed = {**STANDARD, "limits": {"task": {"provider_calls": 10}}}
        view = execreport.build(state_of(step(opened(policy=narrowed, limits={Unit.PROVIDER_CALLS: 10, Unit.SECONDS: 99}))),
                                configured={"readable": True, "present": True, "enabled": True, "profile": "fast",
                                            "adaptive": False})
        self.assertEqual(view["mode"], "adaptive_disabled")
        policy = view["policy"]
        self.assertEqual((policy["bound"], policy["profile"], policy["adaptive"], policy["explicit"]),
                         (True, "standard", False, ["task.provider_calls"]))
        self.assertEqual(policy["limits"]["task"], {"provider_calls": 10, "seconds": 162000})
        self.assertEqual(policy["limits"]["call"]["developer"], {"claude_turns": 40, "seconds": 2700})
        # The project's section as it is now is shown apart: it does not govern this task.
        self.assertEqual(view["configured"]["profile"], "fast")
        self.assertEqual(view["current"]["step"]["profile"], "standard")
        self.assertEqual(view["current"]["step"]["call_limits"],
                         {"claude_turns": {"value": 40, "source": "profile"}, "seconds": {"value": 2700, "source": "profile"}})
        # A record saved before the binding existed names no policy.
        unbound = execreport.build(state_of(step(opened(policy=None))))
        self.assertEqual((unbound["mode"], unbound["policy"]), ("adaptive_disabled", {"bound": False, "schema": 1}))

    def test_the_model_shown_is_the_one_the_step_was_frozen_with(self):
        runs = {"001:developer": {"provider": "claude", "values": {"model": "opus", "effort": "high"}, "digest": "0" * 16}}
        current = execreport.build(state_of(opened(), agent_runs=runs))["current"]
        self.assertEqual((current["role"], current["provider"], current["model"], current["effort"], current["frozen"]),
                         ("developer", "claude", "opus", "high", True))
        current = execreport.build(state_of(opened()))["current"]
        self.assertEqual((current["model"], current["frozen"]), (None, False))  # the CLI's own default


class AttemptTests(unittest.TestCase):
    def test_one_completed_attempt_with_its_usage_charges_and_logs(self):
        record = ended(step(opened()), turns=3)
        logs = [{"id": "iteration-001/develop/attempt-001/developer.stdout.log", "label": "developer.stdout.log",
                 "size": 10, "file": Path("/private/x")},
                {"id": "iteration-001/develop/attempt-002/developer.stdout.log", "label": "other", "size": 1},
                {"id": "iteration-001/developer.stdout.log", "label": "flat", "size": 1}]
        view = execreport.build(state_of(record, status="running"), logs=logs)
        item = attempt(view, "CX-0001")
        self.assertEqual((item["source"], item["iteration"], item["phase"], item["role"], item["provider"], item["ordinal"]),
                         ("execution_record", 1, "develop", "developer", "claude", 1))
        self.assertEqual((item["status"], item["lifecycle"], item["outcome"], item["termination"], item["process"]),
                         ("ended", "answer_received", "COMPLETED", "exited", "confirmed"))
        self.assertEqual(item["usage"], {"claude_turns": {"availability": "observed", "value": 3},
                                         "tokens": {"availability": "unknown", "value": None}})
        self.assertEqual(item["charges"], {"provider_calls": {"amount": 1, "basis": "call"},
                                           "seconds": {"amount": 100, "basis": "elapsed"},
                                           "claude_turns": {"amount": 3, "basis": "observed"}})
        self.assertEqual((item["elapsed_seconds"], item["limits"], item["files"]), (100, {"claude_turns": 40, "seconds": 2700},
                                                                                     "changed"))
        # Only the attempt's own listed logs, by ID: never the file behind them, never another attempt's.
        self.assertEqual(item["logs"], [{"id": "iteration-001/develop/attempt-001/developer.stdout.log",
                                         "label": "developer.stdout.log", "size": 10}])
        self.assertNotIn("file", keys_of(view))

    def test_a_developer_continuation_names_the_call_it_followed(self):
        record = ended(step(opened()), AttemptOutcome.TURN_LIMIT_REACHED, turns=41)
        record = ended(record, continuing=True, turns=5)
        history = [event(1, "attempt_started", attempt="CX-0001", ordinal=1, folder="iteration-001/develop/attempt-001"),
                   event(2, "attempt_ended", attempt="CX-0001", outcome="TURN_LIMIT_REACHED", termination="exited",
                         elapsed_seconds=100, turns=41, tokens=None, failure_kind="max_turns"),
                   event(3, "continuation_started", attempt="CX-0002", after="CX-0001", mode="checkpoint_resume",
                         continuation=1, of=1, adaptive={"course": "CONTINUE_ALLOWED", "reason": "files_changed",
                                                         "progress": "OBSERVED_ACTIVITY", "basis": "OBSERVED",
                                                         "threshold": 2, "idle": 0, "references": ["CX-0001"]}),
                   event(4, "attempt_started", attempt="CX-0002", ordinal=2, folder="iteration-001/develop/attempt-002",
                         continuation="checkpoint_resume", after="CX-0001")]
        view = execreport.build(state_of(record, history=history, status="running"))
        first, second = attempt(view, "CX-0001"), attempt(view, "CX-0002")
        self.assertEqual((first["lifecycle"], first["failure_kind"], first["continuation"]["is_continuation"]),
                         ("failed", "max_turns", False))
        self.assertEqual(second["continuation"], {"is_continuation": True, "mode": "checkpoint_resume", "after": "CX-0001",
                                                  "native_resume": None})
        continuation = view["continuation"]
        self.assertEqual((continuation["policy"], continuation["decisions"]),
                         ({"opted_in": True, "native_resume": "off"}, 1))
        self.assertEqual((continuation["last"]["event"], continuation["last"]["attempt"], continuation["last"]["after"]),
                         ("continuation_started", "CX-0002", "CX-0001"))
        step_view = view["current"]["step"]
        self.assertEqual((step_view["attempts"], step_view["continuations"], step_view["continuation_bound"]), (2, 1, 1))
        # The adaptive ruling behind it is activity, never verified progress.
        decided = view["progress"]["last_decision"]
        self.assertEqual((decided["source"], decided["course"], decided["progress"], decided["basis"]),
                         ("continuation_started", "CONTINUE_ALLOWED", "OBSERVED_ACTIVITY", "OBSERVED"))
        # Charged once per call: the step's budget is its two attempts.
        lines = view["budgets"]["step"]["lines"]
        self.assertEqual((line(lines, "provider_calls")["charged"], line(lines, "claude_turns")["charged"]), (2, 46))

    def test_a_reviewer_continuation_and_a_request_for_changes_that_is_an_answer(self):
        record = step(opened(), phase=Phase.REVIEW, provider="codex")
        record = ended(record, AttemptOutcome.INVALID_FINAL_OUTPUT, tokens=12, after=FINGERPRINT_A)
        record = ended(record, continuing=True, tokens=8, after=FINGERPRINT_A)
        history = [event(1, "continuation_started", phase="review", attempt="CX-0002", after="CX-0001",
                         mode="checkpoint_resume", continuation=1, of=1)]
        view = execreport.build(state_of(record, history=history, phase="develop", iteration=2, status="running"))
        first, second = attempt(view, "CX-0001"), attempt(view, "CX-0002")
        self.assertEqual((first["role"], first["lifecycle"], first["outcome"], first["failure_kind"]),
                         ("reviewer", "failed", "INVALID_FINAL_OUTPUT", "invalid_review"))
        # The new review answered (its verdict, whatever it is, is the workflow's): an answer, never a failed call.
        self.assertEqual((second["lifecycle"], second["outcome"], second["continuation"]["after"]),
                         ("answer_received", "COMPLETED", "CX-0001"))
        # A reviewer is read only: both calls left the files as they found them, as measured.
        self.assertEqual((first["files"], second["files"], view["current"]["step"]["continuation_bound"]),
                         ("unchanged", "unchanged", 1))

    def test_attempts_of_earlier_iterations_come_from_the_history_and_say_so(self):
        history = [event(1, "attempt_started", attempt="CX-0001", ordinal=1, folder="iteration-001/develop/attempt-001",
                         turn_limit=40, timeout_seconds=2700),
                   event(2, "attempt_ended", attempt="CX-0001", outcome="COMPLETED", termination="exited",
                         elapsed_seconds=12, turns=7, tokens=None),
                   event(3, "attempt_started", phase="review", attempt="CX-0002", ordinal=1,
                         folder="iteration-001/review/attempt-001", turn_limit=None, timeout_seconds=2700),
                   event(4, "attempt_ended", phase="review", attempt="CX-0002", outcome="COMPLETED", termination="exited",
                         elapsed_seconds=9, turns=None, tokens=30),
                   # Another task's event, as a copied history could hold: never read as this task's.
                   event(5, "attempt_ended", attempt="CX-0001", outcome="TIMEOUT", termination="stopped",
                         task="T-" + "f" * 12)]
        record = opened()
        record = dataclasses.replace(record, next_attempt=3, budget=record.budget.charged(
            {Unit.PROVIDER_CALLS: 2, Unit.SECONDS: 21}))
        record = ended(step(record, iteration=2), turns=4)
        view = execreport.build(state_of(record, history=history, iteration=2, status="running"))
        self.assertEqual([(item["id"], item["source"], item["iteration"], item["role"]) for item in view["attempts"]["items"]],
                         [("CX-0001", "history", 1, "developer"), ("CX-0002", "history", 1, "reviewer"),
                          ("CX-0003", "execution_record", 2, "developer")])
        self.assertEqual(view["attempts"]["from_history"], 2)
        developer, reviewer = attempt(view, "CX-0001"), attempt(view, "CX-0002")
        self.assertEqual((developer["outcome"], developer["termination"]), ("COMPLETED", "exited"))
        self.assertEqual((developer["usage"]["claude_turns"], developer["charges"], developer["limits"]["claude_turns"]),
                         ({"availability": "observed", "value": 7}, None, 40))  # no charges invented from the history
        # A Codex call has no Claude turns: not applicable, never zero, never unknown.
        self.assertEqual(reviewer["usage"], {"claude_turns": {"availability": "not_applicable", "value": None},
                                             "tokens": {"availability": "observed", "value": 30}})
        usage = view["budgets"]["usage"]
        self.assertEqual((usage["task"]["claude_turns"]["observed"], usage["task"]["tokens"]["observed"],
                          usage["task"]["tokens"]["calls_unknown"], usage["task_attempts_from_history"]), (11, 30, 2, 2))
        self.assertEqual(line(view["budgets"]["task"]["lines"], "provider_calls")["charged"], 3)

    def test_a_token_count_of_zero_is_unknown_unless_no_process_ran(self):
        # Codex writes zeros when it received no count, and versions before December 20, 2026 saved them as one. A call
        # that started no process used nothing (`core._unused`): its zero is true.
        unknown, nothing = {"availability": "unknown", "value": None}, {"availability": "observed", "value": 0}
        review = step(opened(), phase=Phase.REVIEW, provider="codex")
        ran = ended(review, tokens=0)
        never = ended(review, AttemptOutcome.INTERRUPTED, termination=Termination.NOT_STARTED, tokens=0, elapsed=0)
        for record, expected in ((ran, unknown), (never, nothing)):
            with self.subTest(source="execution_record", termination=str(record.step.last.termination)):
                state = state_of(record, phase="review")
                self.assertEqual(attempt(execreport.build(state), "CX-0001")["usage"]["tokens"], expected)
                self.assertIn("tokens unknown" if expected is unknown else "tokens 0", "\n".join(execreport.rows(state)))
        self.assertEqual(execreport.build(state_of(ran, phase="review"))["budgets"]["usage"]["step"]["tokens"],
                         {"observed": None, "calls_observed": 0, "calls_unknown": 1, "calls_not_applicable": 0})
        history = [event(1, "attempt_started", phase="review", attempt="CX-0001", ordinal=1,
                         folder="iteration-001/review/attempt-001", turn_limit=None, timeout_seconds=2700),
                   event(2, "attempt_ended", phase="review", attempt="CX-0001", outcome="COMPLETED", termination="exited",
                         elapsed_seconds=9, turns=None, tokens=0),
                   event(3, "attempt_started", phase="review", attempt="CX-0002", ordinal=2,
                         folder="iteration-001/review/attempt-002", turn_limit=None, timeout_seconds=2700),
                   event(4, "attempt_ended", phase="review", attempt="CX-0002", outcome="INTERRUPTED",
                         termination="not_started", elapsed_seconds=0, turns=None, tokens=0)]
        record = dataclasses.replace(opened(), next_attempt=3)
        view = execreport.build(state_of(step(record, iteration=2), history=history, iteration=2))
        self.assertEqual([attempt(view, ident)["usage"]["tokens"] for ident in ("CX-0001", "CX-0002")], [unknown, nothing])
        self.assertEqual((view["budgets"]["usage"]["task"]["tokens"]["observed"],
                          view["budgets"]["usage"]["task"]["tokens"]["calls_unknown"]), (0, 1))

    def test_ids_the_history_holds_are_checked_and_an_id_the_record_never_gave_is_left_out(self):
        record = ended(step(opened()))
        history = [event(1, "attempt_started", attempt="CX-0", folder="../../state.json"),
                   event(2, "attempt_ended", attempt="../state.json", outcome="COMPLETED"),
                   event(3, "attempt_ended", attempt="CX-0099", outcome="COMPLETED", termination="exited"),
                   event(4, "attempt_ended", attempt="CX-0001", outcome="NOT_AN_OUTCOME", termination="sideways"),
                   event(5, "attempt_started", attempt="CX-0001", folder="iteration-001/develop/attempt-001", task="T-" + "f" * 12)]
        view = execreport.build(state_of(record, history=history, status="running"))
        self.assertEqual([item["id"] for item in view["attempts"]["items"]], ["CX-0001"])
        self.assertEqual(attempt(view, "CX-0001")["outcome"], "COMPLETED")  # the record decides, not the history

    def test_a_reconciled_attempt_keeps_its_unknown_outcome(self):
        record, item = started(step(opened()))
        record = record.reconcile(item.attempt_id, ended_at=LATER)
        view = execreport.build(state_of(record, last_error={"kind": "attempt_reconciled", "message": "found ended"}))
        found = attempt(view, "CX-0001")
        self.assertEqual((found["lifecycle"], found["outcome"], found["termination"], found["process"], found["effects_unknown"]),
                         ("reconciled", "UNKNOWN", "reconciled", "confirmed", True))
        # Charged the most it was allowed: its timeout and turn limit, as the record keeps them.
        self.assertEqual(found["charges"]["claude_turns"], {"amount": 40, "basis": "turn_limit"})
        self.assertEqual(view["blocker"]["kind"], "attempt_reconciled")

    def test_a_released_attempt_is_your_statement_never_a_confirmed_stop(self):
        record, item = started(step(opened()))
        record = record.release(item.attempt_id, ended_at=LATER)
        found = attempt(execreport.build(state_of(record)), "CX-0001")
        self.assertEqual((found["lifecycle"], found["process"], found["effects_unknown"]), ("released", "user_stated", True))

    def test_an_attempt_without_an_end_is_uncertain_unless_a_live_run_holds_it(self):
        record, item = started(step(opened()))
        record = record.update(item.running())
        error = {"kind": "attempt_uncertain", "message": "Attempt CX-0001 has no end on record.",
                 "reconciliation": {"finding": "uncertain", "evidence": ["process_unknown"]}}
        state = state_of(record, last_error=error)
        view = execreport.build(state, runtime={"activity": "paused", "active": False, "can_start": True, "can_stop": False},
                                resume={"waits": "attempt_uncertain"})
        found = attempt(view, "CX-0001")
        self.assertEqual((found["status"], found["lifecycle"], found["process"]), ("running", "uncertain", "unresolved"))
        self.assertEqual((view["current"]["step"]["uncertain"], view["blocker"]["attempt"],
                          view["blocker"]["reconciliation"]), ("CX-0001", "CX-0001",
                                                               {"finding": "uncertain", "evidence": ["process_unknown"]}))
        actions = {item["kind"]: item for item in view["actions"]}
        self.assertFalse(actions["resume"]["available"])
        self.assertIn("attempt_uncertain", actions["resume"]["why"])
        self.assertEqual((actions["diagnose_attempt"]["via"], actions["diagnose_attempt"]["command"]),
                         ("cli", f"patchrondo release-attempt {TASK} CX-0001"))
        release = actions["release_attempt"]
        self.assertEqual((release["available"], release["via"], release["available_from_cli"]), (False, "cli", True))
        self.assertTrue(release["command"].endswith("--confirm-stopped"))
        # Held by the run that has the lock: running, not uncertain.
        live = execreport.build(state_of(record, status="running"), runtime={"activity": "running", "active": True})
        self.assertEqual((attempt(live, "CX-0001")["lifecycle"], attempt(live, "CX-0001")["process"]), ("running", "running"))

    def test_an_active_process_is_never_offered_for_release(self):
        record, item = started(step(opened()))
        error = {"kind": "attempt_uncertain", "message": "may still run", "reconciliation": {"finding": "active"}}
        actions = {entry["kind"]: entry for entry in execreport.build(state_of(record, last_error=error))["actions"]}
        self.assertFalse(actions["release_attempt"]["available_from_cli"])
        self.assertIn("may be running", actions["release_attempt"]["why"])


class BudgetTests(unittest.TestCase):
    def test_a_budget_exhausted_says_which_limit_and_why_the_resume_would_do_nothing(self):
        record = ended(step(opened(), limits={Unit.CLAUDE_TURNS: 80, Unit.PROVIDER_CALLS: 1, Unit.SECONDS: 5400}), turns=9)
        refusal = record.admission()
        self.assertIsNotNone(refusal)
        message = core._budget_message(refusal, "developer", 1)
        state = state_of(record, last_error={"kind": "budget_exhausted", "message": message, "budget": refusal.to_dict()})
        view = execreport.build(state, admission={"checked": True, "refusal": refusal}, resume={"waits": "budget_exhausted"},
                                runtime={"activity": "paused", "active": False, "can_start": True})
        budgets = view["budgets"]
        calls = line(budgets["step"]["lines"], "provider_calls")
        self.assertEqual((calls["limit"], calls["charged"], calls["remaining"], calls["state"], calls["refuses_next_call"]),
                         (1, 1, 0, "exhausted", True))
        self.assertEqual(line(budgets["step"]["lines"], "claude_turns")["state"], "available")
        self.assertEqual(budgets["exhausted"]["refusal"], {"scope": "phase", "unit": "provider_calls", "limit": 1, "used": 1,
                                                           "unknown": 0, "requested": 1})
        self.assertEqual(budgets["exhausted"]["message"], message)  # the engine's own words, not new ones
        self.assertEqual(budgets["next_call"], {"checked": True, "admitted": False, "refusal": refusal.to_dict()})
        self.assertEqual(view["blocker"]["budget"], refusal.to_dict())
        actions = {item["kind"]: item for item in view["actions"]}
        self.assertFalse(actions["resume"]["available"])
        self.assertFalse(actions["amend_budget"]["available"])
        self.assertIsNone(actions["amend_budget"]["via"])  # a control that does not exist is never offered as one

    def test_a_line_with_some_left_but_not_enough_for_the_next_call_is_insufficient(self):
        record = ended(step(opened(), limits={Unit.CLAUDE_TURNS: 80, Unit.PROVIDER_CALLS: 2, Unit.SECONDS: 2800}),
                       turns=3, elapsed=200)
        refusal = record.admission()
        self.assertEqual((str(refusal.unit), refusal.requested), ("seconds", 2700))
        lines = execreport.build(state_of(record), admission={"checked": True, "refusal": refusal})["budgets"]["step"]["lines"]
        self.assertEqual((line(lines, "seconds")["remaining"], line(lines, "seconds")["state"]), (2600, "insufficient"))
        self.assertEqual(line(lines, "provider_calls")["state"], "available")

    def test_unknown_usage_is_charged_the_most_allowed_and_never_shown_as_zero(self):
        record, item = started(step(opened()))
        record = record.update(item.end(AttemptOutcome.TIMEOUT, ended_at=LATER, elapsed_seconds=2700,
                                        termination=Termination.STOPPED, failure_kind="timeout"))
        view = execreport.build(state_of(record))
        found = attempt(view, "CX-0001")
        self.assertEqual(found["usage"]["claude_turns"], {"availability": "unknown", "value": None})
        self.assertEqual(found["charges"]["claude_turns"], {"amount": 40, "basis": "turn_limit"})
        usage = view["budgets"]["usage"]["step"]
        self.assertEqual((usage["claude_turns"]["observed"], usage["claude_turns"]["calls_unknown"],
                          usage["tokens"]["observed"], usage["tokens"]["calls_unknown"]), (None, 1, None, 1))
        self.assertEqual(line(view["budgets"]["step"]["lines"], "claude_turns")["charged"], 40)

    def test_observed_usage_is_kept_apart_from_what_was_charged(self):
        record = ended(step(opened()), turns=41, tokens=900)  # above the turn limit: charged as observed
        view = execreport.build(state_of(record))
        found = attempt(view, "CX-0001")
        self.assertEqual((found["usage"]["claude_turns"]["value"], found["charges"]["claude_turns"]),
                         (41, {"amount": 41, "basis": "observed"}))
        self.assertEqual(view["budgets"]["usage"]["step"]["tokens"], {"observed": 900, "calls_observed": 1,
                                                                      "calls_unknown": 0, "calls_not_applicable": 0})
        self.assertNotIn("tokens", [item["unit"] for item in view["budgets"]["step"]["lines"]])  # observed only, no limit

    def test_codex_reports_its_tokens_and_no_claude_turns_anywhere(self):
        record = ended(step(opened(), phase=Phase.REVIEW, provider="codex"), tokens=25)
        view = execreport.build(state_of(record, phase="review"))
        found = attempt(view, "CX-0001")
        self.assertEqual(found["usage"], {"claude_turns": {"availability": "not_applicable", "value": None},
                                          "tokens": {"availability": "observed", "value": 25}})
        self.assertNotIn("claude_turns", found["charges"])
        self.assertIsNone(found["limits"]["claude_turns"])
        self.assertEqual([item["unit"] for item in view["budgets"]["step"]["lines"]], ["provider_calls", "seconds"])
        self.assertEqual(view["budgets"]["usage"]["step"]["claude_turns"],
                         {"observed": None, "calls_observed": 0, "calls_unknown": 0, "calls_not_applicable": 1})

    def test_a_line_with_an_unknown_charge_admits_nothing_and_says_so(self):
        tokens_line = execreport._line(execution.BudgetLine(Unit.SECONDS, 100, 10, 1), "phase", None)
        self.assertEqual((tokens_line["remaining"], tokens_line["state"]), (0, "unknown_charge"))
        self.assertEqual(execreport._line(execution.BudgetLine(Unit.SECONDS, None, 10, 0), "task", None)["state"],
                         "unlimited")


class ProgressTests(unittest.TestCase):
    def test_verified_progress_names_its_records_and_starts_the_count_again(self):
        record = test_adaptive.windows(test_adaptive.flat(1), test_adaptive.flat(2, progressed=True))
        view = execreport.build(state_of(opened(), adaptive_record=record, history=test_adaptive.told(record), iteration=3))
        progress = view["progress"]
        self.assertEqual((progress["state"], progress["streak"], progress["threshold"], progress["streak_basis"]),
                         ("tracked", 0, 2, "adaptive_record"))
        self.assertEqual(progress["last_verified_progress"], {"iteration": 2, "records": ["E-0001"]})
        self.assertEqual([(item["iteration"], item["streak"], item["counted"]) for item in progress["windows"]],
                         [(1, 1, True), (2, 0, True)])
        self.assertEqual(view["verification"]["references"], ["E-0001"])

    def test_activity_without_verification_is_never_progress(self):
        active = dataclasses.replace(test_adaptive.flat(1), classification="OBSERVED_ACTIVITY", files_changed=True)
        unverified = dataclasses.replace(test_adaptive.flat(2, cause=adaptive.Cause.VERIFICATION_NOT_RUN),
                                         classification="OBSERVED_ACTIVITY", files_changed=True, verification_ran=False)
        record = test_adaptive.windows(active, unverified)
        view = execreport.build(state_of(opened(), adaptive_record=record, history=test_adaptive.told(record), iteration=3))
        progress = view["progress"]
        self.assertEqual((progress["classification"], progress["last_verified_progress"], progress["streak"]),
                         ("OBSERVED_ACTIVITY", None, 1))
        latest = progress["latest_window"]
        self.assertEqual((latest["files_changed"], latest["verified_progress"], latest["counted"], latest["cause"]),
                         (True, False, False, "verification_not_run"))

    def test_a_regression_pause_shows_its_records_and_the_ruling(self):
        record = test_adaptive.windows(test_adaptive.flat(1, progressed=True), test_adaptive.flat(2, regressed=True))
        ruling = adaptive.decide(record, 2, 2)
        error = {"kind": "regression", "message": core._halt_message(ruling), "adaptive": ruling.brief()}
        history = test_adaptive.told(record)  # each window's event, as the engine saves it with the window
        self.assertEqual(history[-1], event(2, "progress_window", iteration=2, phase="review", at=history[-1]["at"],
                                            **ruling.brief(limits=False), **record.windows[-1].event()))
        view = execreport.build(state_of(opened(), adaptive_record=record, history=history, iteration=3, last_error=error))
        self.assertEqual((view["blocker"]["kind"], view["blocker"]["source"], view["blocker"]["message_from"]),
                         ("regression", "execution", "engine"))
        self.assertEqual((view["blocker"]["adaptive"]["course"], view["blocker"]["adaptive"]["references"]),
                         ("PAUSE_REGRESSION", ["E-0002"]))
        decided = view["progress"]["last_decision"]
        self.assertEqual((decided["source"], decided["event_id"], decided["course"], decided["reason"]),
                         ("progress_window", "WE-0002", "PAUSE_REGRESSION", "regression"))
        self.assertEqual(decided["recommendation"], adaptive.RECOMMENDATIONS[adaptive.Reason.REGRESSION])
        self.assertTrue(view["progress"]["latest_window"]["regression"])
        self.assertEqual(view["verification"]["references"], ["E-0002"])

    def test_a_missing_adaptive_record_after_tracking_began_is_never_a_count_of_zero(self):
        record = test_adaptive.windows(test_adaptive.flat(1), test_adaptive.flat(2))
        history = [event(1, "progress_window", iteration=1, course="CONTINUE_ALLOWED", reason="below_threshold"),
                   event(2, "progress_window", iteration=2, course="PAUSE_STAGNATION", reason="no_progress_windows")]
        whole = execreport.build(state_of(opened(), adaptive_record=record, history=history, iteration=3))
        self.assertEqual((whole["progress"]["streak"], whole["integrity"]["status"]), (2, "ok"))
        removed = state_of(opened(), history=history, iteration=3)
        view = execreport.build(removed)
        self.assertEqual((view["progress"]["state"], view["progress"]["streak"], view["progress"]["streak_basis"]),
                         ("unavailable", None, "unavailable"))
        self.assertEqual(view["progress"]["windows_in_history"], [1, 2])
        issue = view["integrity"]["issues"][0]
        self.assertEqual((view["integrity"]["status"], issue["code"], issue["release_blocking"]),
                         ("error", "ADAPTIVE_STATE_MISSING", False))  # Step 15A: a run refuses it; no longer a limitation
        self.assertIn("unknown, not zero", issue["message"])
        self.assertIn("ADAPTIVE_STATE_MISSING", "\n".join(execreport.rows(removed)))
        # An older copy, with fewer windows than the history recorded, is not counted either.
        older = execreport.build(state_of(opened(), adaptive_record=test_adaptive.windows(test_adaptive.flat(1)),
                                          history=history, iteration=3))
        self.assertEqual((older["progress"]["streak"], [item["code"] for item in older["integrity"]["issues"]]),
                         (None, ["ADAPTIVE_WINDOWS_MISSING"]))
        # Before any window was recorded there is nothing to conceal: no window, a count of zero.
        fresh = execreport.build(state_of(opened(), history=[event(1, "attempt_started", attempt="CX-0001",
                                                                     folder="iteration-001/develop/attempt-001")]))
        self.assertEqual((fresh["progress"]["state"], fresh["progress"]["streak"]), ("no_window_recorded", 0))

    def test_an_unreadable_adaptive_record_is_kept_and_shown_as_unreadable(self):
        state = state_of(opened(), iteration=2)
        state[adaptive.KEY] = {"version": 9, "task_id": TASK}
        view = execreport.build(state)
        self.assertEqual((view["progress"]["state"], view["progress"]["streak"]), ("unavailable", None))
        self.assertIn("newer version", view["progress"]["problem"])
        self.assertEqual([item["code"] for item in view["integrity"]["issues"]], ["ADAPTIVE_RECORD_UNREADABLE"])
        self.assertEqual(state[adaptive.KEY], {"version": 9, "task_id": TASK})


class RecordTests(unittest.TestCase):
    def test_a_corrupt_record_is_unavailable_with_its_reason_and_kept(self):
        state = state_of(None)
        state[execution.KEY] = {"version": 1, "task_id": TASK}
        view = execreport.build(state)
        self.assertEqual((view["mode"], view["record"]["state"], view["budgets"]["state"]),
                         ("unavailable", "unreadable", "unavailable"))
        self.assertIn("fields of schema", view["record"]["problem"])
        self.assertEqual(view["budgets"]["reason"], view["record"]["problem"])
        self.assertEqual([item["code"] for item in view["integrity"]["issues"]], ["EXECUTION_RECORD_UNREADABLE"])
        self.assertEqual(state[execution.KEY], {"version": 1, "task_id": TASK})
        for raw in (None, [], "text"):
            state[execution.KEY] = raw
            self.assertEqual(execreport.build(state)["record"]["state"], "unreadable", raw)

    def test_a_record_of_a_newer_schema_is_unsupported(self):
        state = state_of(None)
        state[execution.KEY] = {**opened().to_dict(), "version": 99}
        view = execreport.build(state)
        self.assertEqual((view["mode"], view["record"]["state"]), ("unavailable", "newer"))
        self.assertEqual([item["code"] for item in view["integrity"]["issues"]], ["EXECUTION_RECORD_NEWER"])

    def test_a_missing_record_of_a_recorded_task_is_never_shown_as_legacy(self):
        history = [event(1, "attempt_started", attempt="CX-0001", folder="iteration-001/develop/attempt-001"),
                   event(2, "attempt_ended", attempt="CX-0001", outcome="COMPLETED", termination="exited")]
        view = execreport.build(state_of(None, history=history))
        self.assertEqual((view["mode"], view["record"]["state"], view["budgets"]["state"]),
                         ("unavailable", "missing", "unavailable"))
        self.assertEqual([item["code"] for item in view["integrity"]["issues"]], ["EXECUTION_RECORD_MISSING"])
        self.assertEqual(attempt(view, "CX-0001")["source"], "history")
        # Attempt folders on disk say it too, without any history.
        on_disk = execreport.build(state_of(None), record_missing=True)
        self.assertEqual((on_disk["mode"], on_disk["record"]["state"]), ("unavailable", "missing"))

    def test_an_unreadable_history_is_said_and_nothing_is_invented(self):
        state = state_of(ended(step(opened())))
        state["history"] = "not a list"
        view = execreport.build(state)
        self.assertEqual(view["attempts"]["total"], 1)
        # Step 15A: a task bound to an adaptive policy, without its adaptive record, whose history cannot show that no
        # window was recorded: its count is unknown, never zero.
        self.assertEqual([item["code"] for item in view["integrity"]["issues"]],
                         ["HISTORY_UNREADABLE", "ADAPTIVE_STATE_MISSING"])
        self.assertEqual((view["progress"]["integrity"]["evidence"], view["progress"]["streak"]), (["history_unreadable"], None))
        self.assertIsNone(view["progress"]["last_decision"])


class PrivacyTests(unittest.TestCase):
    def test_no_session_reference_fingerprint_digest_or_secret_reaches_the_view(self):
        record = ended(step(opened()), AttemptOutcome.TURN_LIMIT_REACHED, turns=41, session="S-" + "0" * 24)
        record, item = started(record, continuing=False)
        record = record.update(item.end(AttemptOutcome.PROVIDER_ERROR, ended_at=LATER, elapsed_seconds=3,
                                        termination=Termination.EXITED, failure_kind="agent_error"))
        secret = "sk-" + "a" * 32
        error = {"kind": "agent_error", "message": f'boom {{"session_id": "{SESSION_ID}"}} key {secret}'}
        state = state_of(record, last_error=error, agent_runs={"001:developer": {"values": {"model": secret},
                                                                                  "digest": "1" * 16}})
        view = execreport.build(state)
        text = json.dumps(view)
        for hidden in ("S-" + "0" * 24, SESSION_ID, secret, FINGERPRINT_A, FINGERPRINT_B, "1" * 16, "/private/worktree"):
            self.assertNotIn(hidden, text, hidden)
        self.assertEqual(attempt(view, "CX-0001")["session_kept"], True)
        self.assertEqual(view["blocker"]["message_from"], "provider_output")
        self.assertIn(sessions.MASK, view["blocker"]["message"])
        self.assertFalse(keys_of(view) & {"pid", "pids", "session", "session_id", "workspace_before", "workspace_after",
                                          "settings_digest", "worktree", "launch", "processes", "lock"})
        report_text = "\n".join(execreport.rows(state))
        for hidden in ("S-" + "0" * 24, SESSION_ID, secret, FINGERPRINT_A):
            self.assertNotIn(hidden, report_text, hidden)

    def test_process_truth_is_reduced_to_what_the_page_needs(self):
        runtime = {"activity": "running", "active": True, "can_start": False, "can_stop": True,
                   "lock": {"pid": 4242, "since": AT}, "processes": [{"pid": 4242}], "unverified": [4243]}
        view = execreport.build(state_of(opened(), status="running"), runtime=runtime)
        self.assertEqual(view["runtime"], {"activity": "running", "active": True, "can_start": False})
        self.assertNotIn("4242", json.dumps(view))
        self.assertNotIn("4243", json.dumps(view))


class PagingTests(unittest.TestCase):
    def history_of(self, count: int) -> list[dict]:
        history = []
        for number in range(1, count + 1):
            iteration = (number - 1) // 2 + 1
            phase = "develop" if number % 2 else "review"
            history.append(event(2 * number - 1, "attempt_started", iteration=iteration, phase=phase,
                                 attempt=f"CX-{number:04d}", folder=f"iteration-{iteration:03d}/{phase}/attempt-001"))
            history.append(event(2 * number, "attempt_ended", iteration=iteration, phase=phase, attempt=f"CX-{number:04d}",
                                 outcome="COMPLETED", termination="exited", elapsed_seconds=5, turns=2 if number % 2 else None,
                                 tokens=None if number % 2 else 7))
        return history

    def test_a_large_history_is_listed_in_order_by_pages_quickly(self):
        count = 1800  # 900 iterations of two attempts: the most iterations a task has
        state = state_of(opened(), history=self.history_of(count), iteration=900, status="running")
        state[execution.KEY]["next_attempt"] = count + 1
        began = time.monotonic()
        view = execreport.build(state)
        took = time.monotonic() - began
        self.assertLess(took, 5.0)
        self.assertEqual((view["attempts"]["total"], view["attempts"]["listed"]), (count, execreport.RECENT))
        self.assertEqual(view["attempts"]["items"][0]["id"], f"CX-{count - execreport.RECENT + 1:04d}")
        found = execreport.page(state, offset=100, limit=50)
        self.assertEqual([item["number"] for item in found["items"]], list(range(101, 151)))
        self.assertEqual((found["total"], found["offset"], found["limit"]), (count, 100, 50))
        self.assertEqual(execreport.page(state, offset=count, limit=10)["items"], [])
        for offset, limit in ((-1, 10), (0, 0), (0, execreport.PAGE_LIMIT + 1), ("x", 1), (0, "1.5")):
            with self.assertRaises(ValueError):
                execreport.page(state, offset=offset, limit=limit)
        self.assertEqual(execreport.one(state, "CX-0007")["attempt"]["iteration"], 4)
        for wrong in ("CX-9999", "CX-0", "../state.json", "T-0123456789ab", None, 7):
            with self.assertRaises(KeyError):
                execreport.one(state, wrong)

    def test_equal_inputs_give_equal_views_and_a_change_gives_another_revision(self):
        state = state_of(ended(step(opened())), history=self.history_of(2))
        first, second = execreport.build(copy.deepcopy(state)), execreport.build(copy.deepcopy(state))
        self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True))
        self.assertEqual(first["revision"], execreport.revision(first))
        changed = copy.deepcopy(state)
        changed["status"] = "running"
        self.assertNotEqual(execreport.build(changed)["revision"], first["revision"])


class StructureTests(unittest.TestCase):
    def test_the_report_reads_writes_and_starts_nothing(self):
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported |= {alias.name for alias in node.names}
            elif isinstance(node, ast.ImportFrom):
                imported |= {f"{'.' * node.level}{node.module or ''}:{alias.name}" for alias in node.names}
        self.assertEqual(imported, {"__future__:annotations", "hashlib", "json", "re", "typing:Iterable", "typing:Mapping",
                                    ".:adaptive", ".:execution", ".:sessions", ".activity:clip", ".activity:redact"})
        names = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
        names |= {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        self.assertFalse(names & {"open", "write_text", "write_bytes", "save_json", "atomic_text", "TaskLock", "mkdir",
                                  "unlink", "new_attempt", "release", "reconcile", "begin_step", "evaluate", "observe",
                                  "assess", "summarize", "decide", "sized_call", "next_call", "Popen", "execute",
                                  "subprocess", "read_marker"})

    def test_the_execution_report_is_not_in_the_live_snapshot(self):
        live = (SOURCE.parent / "live.py").read_text(encoding="utf-8")
        self.assertNotIn("execreport", live)
        self.assertNotIn("execution_view", live)


# --- through the real App, from tasks run with the emulated CLI --------------------------------------------------------

class AppCase(test_adaptive.WorkflowCase):
    def setUp(self):
        super().setUp()
        self.app = App(self.home.parent / "dashboard")
        self.project = Project("P-00000000", "alpha", self.home, "imported")

    def view(self, task_id: str) -> dict:
        return self.app.execution_view(self.project, task_id)

    def files(self, path: Path) -> dict:
        return {str(file.relative_to(path)): (file.stat().st_size, file.stat().st_mtime_ns)
                for file in sorted(path.rglob("*")) if file.is_file()}


class AppTests(AppCase):
    def test_a_paused_task_is_read_without_a_lock_a_call_a_check_a_gate_or_a_write(self):
        task_id, path = self.task()
        self.cli.plan({"content": "bad-1"}, test_adaptive.CHANGES, {"content": "bad-2"}, test_adaptive.CHANGES)
        paused = self.go(task_id)
        self.assertEqual((paused["status"], paused["last_error"]["kind"]), ("paused", "no_progress"))
        calls, before = len(self.cli.calls), self.files(path)
        forbidden = AssertionError("the execution report started something")
        with patch("patchrondo.providers.execute", side_effect=forbidden), \
                patch("patchrondo.providers.probe", side_effect=forbidden), \
                patch("patchrondo.process.execute", side_effect=forbidden), \
                patch("patchrondo.core.execute", side_effect=forbidden), \
                patch.object(gate, "evaluate", side_effect=forbidden), \
                patch("patchrondo.core.TaskLock", side_effect=forbidden), \
                patch("patchrondo.app.TaskLock", side_effect=forbidden), \
                patch("patchrondo.core._environment", side_effect=forbidden), \
                patch("patchrondo.progress.observe", side_effect=forbidden):
            views = [self.view(task_id) for _ in range(3)]
            pages = [self.app.execution_attempts(self.project, task_id, {}) for _ in range(2)]
            one = self.app.execution_attempt(self.project, task_id, "CX-0001")
        self.assertEqual(len(self.cli.calls), calls)
        self.assertEqual(self.files(path), before)  # no checkpoint, no lock, no log, nothing written beside the task
        self.assertEqual(read_json(path / "state.json"), paused)
        self.assertEqual(len({json.dumps(view, sort_keys=True) for view in views}), 1)
        self.assertEqual(pages[0], pages[1])
        view = views[0]
        # The stagnation pause as the engine saved it: its count, its threshold, its ruling, and Resume available.
        self.assertEqual((view["mode"], view["blocker"]["kind"], view["progress"]["streak"], view["progress"]["threshold"]),
                         ("adaptive_enabled", "no_progress", 2, 2))
        self.assertEqual(view["progress"]["last_decision"]["course"], "PAUSE_STAGNATION")
        self.assertEqual(view["progress"]["latest_window"]["findings_repeated"], ["RF-001"])
        actions = {item["kind"]: item for item in view["actions"]}
        self.assertTrue(actions["resume"]["available"])  # this pause is not one a Resume skips: it starts iteration 3
        self.assertTrue(actions["view_logs"]["available"])
        self.assertEqual(view["budgets"]["next_call"], {"checked": True, "admitted": True, "refusal": None})
        self.assertEqual(view["verification"]["gate"]["decision"], paused["gate"]["decision"])
        self.assertEqual(view["verification"]["stale_evidence"]["checked"], True)
        # Every attempt, the reviews that asked for changes included, is an answer; four calls, one per step.
        self.assertEqual([(item["id"], item["role"], item["lifecycle"]) for item in view["attempts"]["items"]],
                         [("CX-0001", "developer", "answer_received"), ("CX-0002", "reviewer", "answer_received"),
                          ("CX-0003", "developer", "answer_received"), ("CX-0004", "reviewer", "answer_received")])
        self.assertEqual(one["attempt"]["id"], "CX-0001")
        self.assertEqual({role: (item["provider"], item["last_attempt"]["id"], item["last_attempt"]["lifecycle"])
                          for role, item in view["roles"].items()},
                         {"developer": ("claude", "CX-0003", "answer_received"),
                          "reviewer": ("codex", "CX-0004", "answer_received")})
        # The logs of each attempt are IDs the Logs tab lists, which the log route accepts.
        listed = {entry["id"] for entry in self.app.task_detail(self.project, task_id)["logs"]}
        named = [entry["id"] for item in view["attempts"]["items"] for entry in item["logs"]]
        self.assertTrue(named)
        self.assertLessEqual(set(named), listed)
        chunk = self.app.log_chunk(self.project, task_id, named[0], 0, 100)
        self.assertEqual(chunk["id"], named[0])
        # No path, PID or private record anywhere in what is answered.
        text = json.dumps(views + pages + [one])
        for hidden in (str(self.home), json.dumps(str(self.home))[1:-1], paused["worktree"],
                       json.dumps(paused["worktree"])[1:-1], "launch.json", "active-process"):
            self.assertNotIn(hidden, text, hidden)
        self.assertFalse(keys_of(views[0]) & {"pid", "lock", "processes", "worktree"})
        # report.md has the same view as a section.
        written = (path / "report.md").read_text(encoding="utf-8")
        self.assertIn("## Execution", written)
        self.assertIn("`CX-0004`", written)
        self.assertIn("iterations in a row verified without progress: 2 of 2", written)

    def test_the_verification_center_and_the_task_page_answer_as_before(self):
        task_id, path = self.task()
        self.cli.plan({"content": "good"}, {})
        done = self.go(task_id)
        self.assertEqual(done["status"], "done", done.get("last_error"))
        center = self.app.verification_view(self.project, task_id)
        self.assertEqual(set(center), {"task", "tracked", "problems", "runtime", "gate", "gate_state", "freshness", "code",
                                       "outcome", "summary", "counts", "reverify", "criteria", "ledger", "words", "actions"})
        self.assertEqual((center["gate"]["decision"], center["gate_state"]), ("PASS", "historical"))
        detail = self.app.task_detail(self.project, task_id)
        self.assertTrue(all(set(entry) == {"id", "label", "group", "size"} for entry in detail["logs"]))
        view = self.view(task_id)
        self.assertEqual((view["verification"]["gate"]["decision"], view["blocker"]), ("PASS", None))
        actions = {item["kind"]: item for item in view["actions"]}
        self.assertEqual((actions["resume"]["available"], actions["resume"]["why"]), (False, "The task has ended"))
        self.assertEqual(done, read_json(path / "state.json"))

    def test_the_outlook_is_the_engine_s_own_and_a_budget_that_refuses_keeps_resume_unavailable(self):
        self.configure(execution={**ADAPTIVE, "limits": {"phase": {"developer": {"provider_calls": 1}}}})
        task_id, path = self.task()
        self.cli.plan({"content": "bad-1"}, test_adaptive.CHANGES, {"max_turns": True})
        state = self.go(task_id)
        # The second iteration's developer: one call, reached its turn limit; its step admits no second call.
        self.assertEqual((state["status"], state["last_error"]["kind"]), ("paused", "max_turns"))
        again = self.go(task_id)
        self.assertEqual((again["status"], again["last_error"]["kind"]), ("paused", "budget_exhausted"))
        view = self.view(task_id)
        actions = {item["kind"]: item for item in view["actions"]}
        self.assertFalse(actions["resume"]["available"])
        self.assertIn("budget_exhausted", actions["resume"]["why"])
        self.assertEqual(view["budgets"]["exhausted"]["refusal"]["unit"], "provider_calls")
        self.assertFalse(view["budgets"]["next_call"]["admitted"])
        # What the view said is what a Resume does: it returns the saved state, starting nothing.
        calls = len(self.cli.calls)
        self.assertEqual(self.go(task_id), again)
        self.assertEqual(len(self.cli.calls), calls)


class SessionTests(test_native_resume.NativeCase):
    def test_a_native_resume_shows_how_it_was_made_and_never_the_session(self):
        self.configure(tests=False)
        task_id, path = self.task()
        self.cli.plan({"max_turns": True, "turns": 41})
        state = self.go(task_id)
        kept = read_json(self.folder(path, "develop", 1) / "launch.json")["session"]
        raw, ref = kept["id"], kept["ref"]
        app = App(self.home.parent / "dashboard")
        project = Project("P-00000000", "alpha", self.home, "imported")
        view = app.execution_view(project, task_id)
        second = attempt(view, "CX-0002")
        self.assertEqual((second["continuation"]["mode"], second["continuation"]["after"],
                          second["continuation"]["native_resume"]["selected"], second["session_kept"]),
                         ("native_resume", "CX-0001", "native_resume", True))
        shown = [json.dumps(view), json.dumps(app.execution_attempts(project, task_id, {})),
                 json.dumps(app.execution_attempt(project, task_id, "CX-0002")), report.render_report(state)]
        made = bundle.build(path, "detailed")
        with zipfile.ZipFile(io.BytesIO(made.data)) as archive:
            shown += [archive.read(name).decode("utf-8", errors="replace") for name in archive.namelist()]
        for text in shown:
            self.assertNotIn(raw, text)
        for text in shown[:4]:
            self.assertNotIn(ref, text)  # not even the opaque reference: the page has no use for it


# --- through the dashboard's HTTP API ---------------------------------------------------------------------------------

class RouteTests(ServerCase):
    def setUp(self):
        super().setUp()
        self.project, _repo = self.add_project()
        self.task_id, self.path = self.add_task(self.project)
        self.base = f"/api/projects/{self.project['id']}/tasks/{self.task_id}/execution"

    def install(self, record: ExecutionRecord | None, **options) -> dict:
        state = read_json(self.path / "state.json")
        if record is not None:
            state[execution.KEY] = record.to_dict()
        state.update(options)
        save_json(self.path / "state.json", state)
        return state

    def test_every_route_needs_the_token_and_a_local_host(self):
        for route in ("", "/attempts", "/attempts/CX-0001"):
            response, data = self.get(self.base + route, token=False)
            self.assertEqual((response.status, data["code"]), (401, "unauthorized"), route)
            response, data = self.get(self.base + route, host="attacker.example:80")
            self.assertEqual(response.status, 403, route)

    def test_a_legacy_task_answers_and_its_task_page_is_unchanged(self):
        before = self.get(f"/api/projects/{self.project['id']}/tasks/{self.task_id}")[1]
        response, view = self.get(self.base)
        self.assertEqual(response.status, 200, view)
        self.assertEqual((view["mode"], view["attempts"]["total"], view["schema"]), ("legacy", 0, execreport.SCHEMA))
        self.assertEqual(response.getheader("Content-Type"), "application/json; charset=utf-8")
        after = self.get(f"/api/projects/{self.project['id']}/tasks/{self.task_id}")[1]
        self.assertEqual(set(after), set(before))
        self.assertNotIn(execution.KEY, after["state"])

    def test_malformed_unknown_and_foreign_references_are_refused(self):
        self.install(ended(step(opened(task=self.task_id))))
        response, found = self.get(self.base + "/attempts/CX-0001")
        self.assertEqual((response.status, found["attempt"]["id"]), (200, "CX-0001"))
        other = f"/api/projects/{self.project['id']}/tasks/T-000000000000/execution"
        for route, status in ((self.base + "/attempts/CX-0002", 404), (self.base + "/attempts/CX-0", 404),
                              (self.base + "/attempts/..%2Fstate.json", 404), (self.base + "/attempts/%2E%2E", 404),
                              (self.base + "/attempts/CX-0001%2F..%2F..", 404), (other, 404), (other + "/attempts", 404),
                              ("/api/projects/P-00000000/tasks/T-000000000000/execution", 404),
                              (self.base + "/attempts?limit=0", 400), (self.base + "/attempts?offset=-3", 400),
                              (self.base + "/attempts?limit=many", 400), (self.base + "/attempts?limit=100000", 400)):
            response, data = self.get(route)
            self.assertEqual(response.status, status, route)
            self.assertIn("error", data, route)
            self.assertNotIn(str(self.home), data["error"], route)
        # A log is fetched by a listed ID only: one that names a private record or leaves the task is refused.
        log = f"/api/projects/{self.project['id']}/tasks/{self.task_id}/log"
        for forged in ("iteration-001/develop/attempt-001/launch.json", "../state.json", "state.json",
                       "iteration-001/develop/attempt-001/developer.active-process.json"):
            response, data = self.get(f"{log}?file={forged}")
            self.assertEqual(response.status, 404, forged)

    def test_a_record_that_cannot_be_read_is_answered_with_its_reason(self):
        state = self.install(None)
        state[execution.KEY] = {"version": 7}
        save_json(self.path / "state.json", state)
        response, view = self.get(self.base)
        self.assertEqual(response.status, 200, view)
        self.assertEqual((view["mode"], view["record"]["state"], view["integrity"]["status"]),
                         ("unavailable", "newer", "error"))
        (self.path / "state.json").write_text("{not json", encoding="utf-8")
        response, data = self.get(self.base)
        self.assertEqual((response.status, data["code"]), (409, "conflict"))
        self.assertIn("cannot be read now", data["error"])

    def test_reads_while_checkpoints_are_replaced_are_each_one_of_the_saved_states(self):
        one = ended(step(opened(task=self.task_id)), AttemptOutcome.TURN_LIMIT_REACHED, turns=41)
        two = ended(one, continuing=True, turns=3)
        first = self.install(one, status="running", phase="develop")
        second = {**first, execution.KEY: two.to_dict(), "updated_at": "2026-11-21T11:00:00+00:00"}
        expected = {}
        for state in (first, second):
            save_json(self.path / "state.json", state)
            time.sleep(0.05)
            expected[len(state[execution.KEY]["step"]["attempts"])] = self.get(self.base)[1]
        stop = threading.Event()

        def write() -> None:
            turn = 0
            while not stop.is_set():
                try:
                    save_json(self.path / "state.json", (first, second)[turn % 2])
                except OSError:
                    pass  # a reader holds the file on Windows: the next write replaces it
                turn += 1

        writer = threading.Thread(target=write, daemon=True)
        writer.start()
        answered = 0
        try:
            for _ in range(40):
                response, view = self.get(self.base)
                if response.status == 409:
                    continue  # the file was being replaced: asked again, nothing invented
                self.assertEqual(response.status, 200, view)
                answered += 1
                total = view["attempts"]["total"]
                self.assertIn(total, expected)
                calls = line(view["budgets"]["step"]["lines"], "provider_calls")["charged"]
                self.assertEqual(calls, total)  # the budget and the attempts come from the same reading
                self.assertEqual({key: value for key, value in view.items() if key not in ("revision", "runtime", "actions")},
                                 {key: value for key, value in expected[total].items()
                                  if key not in ("revision", "runtime", "actions")})
        finally:
            stop.set()
            writer.join(5)
        self.assertGreater(answered, 0)


if __name__ == "__main__":
    unittest.main()
