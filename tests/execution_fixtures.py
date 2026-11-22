"""Task states for the Execution Center (Phase 2.5, Step 14), built with the records' own API.

Each scenario returns the fields to write over a real task's `state.json`: the execution record, the adaptive record,
the history and the pause, made with `ExecutionRecord`, `AdaptiveRecord` and `adaptive.decide` as the engine makes
them, so the views read from them come from the real `execreport.build` through the real `App` and dashboard.
Nothing here starts a process or reads a provider. Used by `tests/test_execution_center.py` and the `execution`
scenario of `tools/ui_e2e.py`.
"""
from __future__ import annotations

import dataclasses
from pathlib import Path

from patchrondo import adaptive, core, execution, sessions
from patchrondo.execution import (AttemptOutcome, CallLimits, ContinuationMode, ExecutionProfile, ExecutionRecord, Phase,
                                  ResumeChoice, Source, Termination, Unit, Usage)

AT = "2026-11-21T10:00:00+00:00"
LATER = "2026-11-21T10:05:00+00:00"
ADAPTIVE = {"enabled": True, "profile": "standard", "adaptive": True}
STANDARD_POLICY = {"enabled": True, "profile": "standard"}
NATIVE = {"enabled": True, "profile": "standard", "adaptive": True,
          "continuation": {"checkpoint_resume": True, "native_resume": "probe_then_use"}}
TASK_LIMITS = {Unit.PROVIDER_CALLS: 60, Unit.SECONDS: 162000}
STEP_LIMITS = {Unit.CLAUDE_TURNS: 150, Unit.PROVIDER_CALLS: 3, Unit.SECONDS: 8100}
CALL = CallLimits(40, Source.PROFILE, 2700, Source.PROFILE)
CODEX_CALL = CallLimits(None, Source.NOT_APPLICABLE, 2700, Source.PROFILE)
BEFORE, AFTER = "a" * 64, "b" * 64
SESSION_ID = "5e550001-0000-4000-8000-00000000c0de"  # a session a CLI reported: never shown anywhere
PROVIDER = {"develop": "claude", "review": "codex"}  # the roles every scenario's task was created with


class History:
    """The events the engine would have saved for these attempts, numbered as `history.append` numbers them."""

    def __init__(self, task: str):
        self.task, self.events = task, []

    def add(self, name: str, iteration: int, phase: str, **details) -> None:
        self.events.append({"version": 1, "id": f"WE-{len(self.events) + 1:04d}", "task_id": self.task, "event": name,
                            "at": AT, "iteration": iteration, "phase": phase, **details})

    def attempt(self, item: execution.AttemptRecord, *, after: str | None = None) -> None:
        phase = str(item.phase)
        if item.continuation is not ContinuationMode.NONE:
            self.add("continuation_started", item.iteration, phase, attempt=item.attempt_id, after=after,
                     mode=str(item.continuation), continuation=1, of=1)
        self.add("attempt_started", item.iteration, phase, attempt=item.attempt_id, ordinal=item.ordinal,
                 folder=f"iteration-{item.iteration:03d}/{phase}/attempt-{item.ordinal:03d}",
                 turn_limit=item.turn_limit, timeout_seconds=item.timeout_seconds,
                 **({"continuation": str(item.continuation), "after": after}
                    if item.continuation is not ContinuationMode.NONE else {}))
        if item.ended:
            self.add("attempt_ended", item.iteration, phase, attempt=item.attempt_id, outcome=str(item.outcome),
                     termination=str(item.termination), elapsed_seconds=item.elapsed_seconds,
                     turns=item.turns.value, tokens=item.tokens.value, failure_kind=item.failure_kind)


def opened(task: str, policy=None, limits=None) -> ExecutionRecord:
    return ExecutionRecord.open(task, dict(limits or TASK_LIMITS), policy=policy or ADAPTIVE)


def stepped(record: ExecutionRecord, iteration: int, phase: str, limits=None) -> ExecutionRecord:
    provider = PROVIDER[phase]
    budget = dict(limits or STEP_LIMITS)
    if provider != "claude":
        budget.pop(Unit.CLAUDE_TURNS, None)
    return record.begin_step(iteration, Phase(phase), provider, budget, CALL if provider == "claude" else CODEX_CALL,
                             ExecutionProfile.STANDARD)


def call(record: ExecutionRecord, history: History, outcome=AttemptOutcome.COMPLETED, *, continuing=False, turns=None,
         tokens=None, elapsed=120, termination=Termination.EXITED, kind=None, files_after=AFTER, resume=None,
         session=None, after=None) -> ExecutionRecord:
    """One call of the current step, ended as given, with its events."""
    mode = ContinuationMode.NONE if not continuing else (resume.selected if resume else ContinuationMode.CHECKPOINT_RESUME)
    record, item = record.new_attempt(started_at=AT, workspace_before=BEFORE, continuation=mode, resume=resume,
                                      call=record.step.call if continuing else None)
    claude = item.provider == "claude"
    kind = kind or {AttemptOutcome.TURN_LIMIT_REACHED: "max_turns", AttemptOutcome.INVALID_FINAL_OUTPUT: "invalid_review",
                    AttemptOutcome.TIMEOUT: "timeout"}.get(outcome)
    item = item.end(outcome, ended_at=LATER, elapsed_seconds=elapsed, termination=termination, failure_kind=kind,
                    workspace_after=files_after, turns=Usage.reported(Unit.CLAUDE_TURNS, turns) if claude else item.turns,
                    tokens=Usage.reported(Unit.TOKENS, tokens), session=session)
    history.attempt(item, after=after)
    return record.update(item)


def last_id(record: ExecutionRecord) -> str:
    return record.step.attempts[-1].attempt_id


def fields(record=None, *, adaptive_record=None, history: History | None = None, status="paused", phase="develop",
           iteration=1, last_error=None) -> dict:
    found = {"status": status, "phase": phase, "iteration": iteration, "last_error": last_error,
             "history": list(history.events) if history else [], "developer": "claude", "reviewer": "codex"}
    if record is not None:
        found[execution.KEY] = record.to_dict()
    if adaptive_record is not None:
        found[adaptive.KEY] = adaptive_record.to_dict()
    return found


def window(iteration: int, *, progressed=False, regressed=False, cause=adaptive.Cause.VERIFIED_WINDOW,
           classification="NO_VERIFIED_PROGRESS", files_changed=True) -> adaptive.Window:
    edge = adaptive.Edge(BEFORE, 1, "", 1)
    return adaptive.Window(iteration, edge, edge, classification, progressed, regressed, cause,
                           cause is not adaptive.Cause.VERIFICATION_NOT_RUN, files_changed,
                           ("E-0001",) if progressed else (), ("E-0002",) if regressed else (), (), (), (), 0)


def windows(task: str, *items: adaptive.Window) -> adaptive.AdaptiveRecord:
    """An adaptive record of these windows, each counted from the ones before it, as the engine counts them."""
    record = adaptive.AdaptiveRecord.open(task)
    for item in items:
        record = record.recorded(dataclasses.replace(item, streak=adaptive._after(record.streak, item.progressed, item.cause)))
    return record


# --- scenarios ------------------------------------------------------------------------------------------------------

def continuations(task: str) -> dict:
    """The developer continued once after its turn limit (iteration 1, from the history); the reviewer's answer could
    not be read and one new review followed, asked natively and made as a checkpoint resume (the current step)."""
    history = History(task)
    record = stepped(opened(task, NATIVE), 1, "develop")
    record = call(record, history, AttemptOutcome.TURN_LIMIT_REACHED, turns=41, elapsed=900,
                  session=sessions.reference(task, "CX-0001", "claude", "developer", SESSION_ID))
    first = last_id(record)
    record = call(record, history, continuing=True, turns=6, elapsed=300, after=first,
                  resume=ResumeChoice(ContinuationMode.CHECKPOINT_RESUME, "not_probed", None, None, "not_validated"))
    record = stepped(record, 1, "review")
    record = call(record, history, AttemptOutcome.INVALID_FINAL_OUTPUT, tokens=1200, elapsed=200, files_after=BEFORE)
    unreadable = last_id(record)
    record = call(record, history, continuing=True, tokens=None, elapsed=180, files_after=BEFORE, after=unreadable,
                  resume=ResumeChoice(ContinuationMode.CHECKPOINT_RESUME, "not_probed", None, None, "not_validated"),
                  session=sessions.reference(task, "CX-0004", "codex", "reviewer", SESSION_ID))
    return fields(record, history=history, phase="review",
                  last_error={"kind": "interrupted", "message": "The run was interrupted (Ctrl+C) after the review.",
                              "source": "engine"})


def budget(task: str) -> dict:
    """The developer's step of iteration 2 used both of its calls; one timed out with its usage unknown."""
    history = History(task)
    record = opened(task, ADAPTIVE)
    record = stepped(record, 1, "develop")
    record = call(record, history, turns=12)
    record = stepped(record, 1, "review")
    record = call(record, history, tokens=800, files_after=BEFORE)
    record = stepped(record, 2, "develop", {Unit.CLAUDE_TURNS: 80, Unit.PROVIDER_CALLS: 2, Unit.SECONDS: 5400})
    record = call(record, history, AttemptOutcome.TIMEOUT, termination=Termination.STOPPED, elapsed=2700)
    record = call(record, history, turns=9, elapsed=400)
    refusal = record.admission()
    assert refusal is not None
    error = {"kind": "budget_exhausted", "message": core._budget_message(refusal, "developer", 2), "budget": refusal.to_dict(),
             "source": "engine"}
    return fields(record, history=history, iteration=2, last_error=error)


def stagnation(task: str) -> dict:
    """Verified progress, then work that was not verified, then two iterations verified without progress: paused."""
    record = windows(task, window(1, progressed=True, classification="VERIFIED_PROGRESS"),
                     window(2, cause=adaptive.Cause.VERIFICATION_NOT_RUN, classification="OBSERVED_ACTIVITY"),
                     window(3), window(4))
    ruling = adaptive.decide(record, 2, 4)
    history = History(task)
    for item in record.windows:
        history.add("progress_window", item.iteration, "review", **adaptive.decide(
            windows(task, *record.windows[:item.iteration]), 2, item.iteration).brief(limits=False), **item.event())
    error = {"kind": "no_progress", "message": core._halt_message(ruling), "adaptive": ruling.brief(), "source": "engine"}
    return fields(opened(task), adaptive_record=record, history=history, iteration=5, last_error=error)


def regression(task: str) -> dict:
    record = windows(task, window(1, progressed=True, classification="VERIFIED_PROGRESS"),
                     window(2, regressed=True, classification="REGRESSION"))
    ruling = adaptive.decide(record, 2, 2)
    history = History(task)
    history.add("progress_window", 1, "review", **adaptive.decide(windows(task, record.windows[0]), 2, 1).brief(limits=False),
                **record.windows[0].event())  # each window has its event, saved with it
    history.add("progress_window", 2, "review", **ruling.brief(limits=False), **record.windows[-1].event())
    error = {"kind": "regression", "message": core._halt_message(ruling), "adaptive": ruling.brief(), "source": "engine"}
    return fields(opened(task), adaptive_record=record, history=history, iteration=3, last_error=error)


def adaptive_missing(task: str) -> dict:
    """The history recorded two progress windows; the adaptive record is gone."""
    history = History(task)
    history.add("progress_window", 1, "review", course="CONTINUE_ALLOWED", reason="below_threshold")
    history.add("progress_window", 2, "review", course="CONTINUE_ALLOWED", reason="below_threshold")
    return fields(opened(task), history=history, iteration=3,
                  last_error={"kind": "interrupted", "message": "The run was interrupted.", "source": "engine"})


def rolled_back(task: str) -> dict:
    """Step 15A: the adaptive record was put back as an older copy; the history recorded two windows, the record holds
    one. A Resume paused with the problem's code before any agent call."""
    record = windows(task, window(1), window(2))
    history = History(task)
    for item in record.windows:
        history.add("progress_window", item.iteration, "review", **adaptive.decide(
            windows(task, *record.windows[:item.iteration]), 2, item.iteration).brief(limits=False), **item.event())
    older = windows(task, window(1))
    found = adaptive.integrity({"id": task, "iteration": 3, "history": history.events, adaptive.KEY: older.to_dict()},
                               opened(task))
    assert found is not None and found.problem is adaptive.Problem.WINDOWS_MISSING
    history.add("run_started", 3, "develop", previous_status="paused")
    history.add("task_paused", 3, "develop", reason=found.kind, integrity=found.brief())
    error = {"kind": found.kind, "message": core._integrity_message(found), "integrity": found.brief(), "source": "engine"}
    return fields(opened(task), adaptive_record=older, history=history, iteration=3, last_error=error)


def record_missing(task: str) -> dict:
    """Step 15B.1: the execution record and the attempt folders are gone; the history recorded a developer call. A
    Resume paused before any agent call, with the engine's own message and diagnosis."""
    history = History(task)
    call(stepped(opened(task, STANDARD_POLICY), 1, "develop"), history, AttemptOutcome.TURN_LIMIT_REACHED, turns=41)
    history.add("task_paused", 1, "develop", reason="max_turns")
    state = {"id": task, "iteration": 1, "history": history.events}
    try:
        core._require_record(Path(task), state)  # no such folder: the history alone shows the record existed
    except core.ExecutionUnbound as exc:
        message, lost = str(exc), exc.lost
    else:
        raise AssertionError("the engine did not find the record missing")
    history.add("run_started", 1, "develop", previous_status="paused")
    history.add("task_paused", 1, "develop", reason="execution_record_missing", integrity=lost.brief())
    return fields(None, history=history, last_error={"kind": "execution_record_missing", "message": message,
                                                     "integrity": lost.brief(), "source": "engine"})


def corrupt(task: str) -> dict:
    found = fields(None, last_error={"kind": "execution_unreadable", "source": "engine",
                                     "message": "The saved execution record cannot be read: the record lacks fields."})
    found[execution.KEY] = {"version": 1, "task_id": task}
    return found


def uncertain(task: str) -> dict:
    history = History(task)
    record = stepped(opened(task), 1, "develop")
    record, item = record.new_attempt(started_at=AT, workspace_before=BEFORE)
    record = record.update(item.running())
    history.attempt(item)
    error = {"kind": "attempt_uncertain", "source": "engine",
             "message": f"Attempt {item.attempt_id} has no end on record: whether its processes stopped is not known.",
             "reconciliation": {"finding": "uncertain", "evidence": ["process_unknown"]}}
    return fields(record, history=history, last_error=error)


def many(task: str, iterations: int = 12) -> dict:
    """Iterations of a developer that continued once and a reviewer that asked for changes: more calls than one page."""
    history = History(task)
    record = opened(task, ADAPTIVE)
    for number in range(1, iterations + 1):
        record = stepped(record, number, "develop")
        record = call(record, history, AttemptOutcome.TURN_LIMIT_REACHED, turns=41, elapsed=600)
        record = call(record, history, continuing=True, turns=5, elapsed=120, after=last_id(record))
        if number < iterations:
            record = stepped(record, number, "review")
            record = call(record, history, tokens=500 + number, files_after=BEFORE)
    return fields(record, history=history, iteration=iterations,
                  last_error={"kind": "interrupted", "message": "The run was interrupted.", "source": "engine"})


SCENARIOS = {"continuations": continuations, "budget": budget, "stagnation": stagnation, "regression": regression,
             "adaptive_missing": adaptive_missing, "rolled_back": rolled_back, "record_missing": record_missing,
             "corrupt": corrupt, "uncertain": uncertain, "many": many}


def apply(path: Path, scenario: str, read_json, save_json) -> dict:
    """Write a scenario over the task at `path` (its folder), keeping everything else the task saved."""
    state = read_json(path / "state.json")
    state.update(SCENARIOS[scenario](state["id"]))
    save_json(path / "state.json", state)
    return state


def logs(path: Path, *names: str) -> None:
    """Small log files under the task's runs, where the Logs tab lists them (`runfiles.LOG_NAME`)."""
    for name in names:
        file = path / "runs" / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(f"{name}: synthetic log of a scenario\n", encoding="utf-8", newline="\n")
