"""Execution reporting (Phase 2.5, Step 13): one read-only view of a task's Adaptive Execution.

`build` turns what a task saved into the one representation that the
dashboard API (`App.execution_view`, `…/execution`) and `report.md`
(`report._execution_rows`) show: the execution mode, the policy the task is
bound to, the current step, every attempt with a stable ID, the budgets in
their units, observed usage apart from what was charged, continuations, the
progress windows and the adaptive policy's last decision, the blocker, the
actions the backend offers and references to verification evidence.

It decides nothing. Every value is read from a record the engine saved, or
from a function that already decides it: the attempt and budget records
(`execution.load`, `BudgetLine.remaining`, `AttemptRecord.charges`,
`continuation_bound`, `call_activity`), the adaptive record
(`adaptive.load`, `threshold_of`, `AdaptiveRecord.streak`) and, through the
caller, `core._refusal` and the idempotent-Resume predicates of
`core.run_task`. Nothing here admits a call, judges progress, evaluates the
gate or counts a window. Pure: no file is read or written, no lock is
taken, no process is started; the caller passes what it read.

Sources and their weight:

    execution record   `state["execution"]`: the current step and its attempts, both budgets. Authoritative.
    adaptive record    `state["adaptive"]`: the windows, the count, the window under way. Authoritative.
    workflow history   `state["history"]`: attempts of earlier steps, which leave the execution record
                       with their step, and the decisions recorded as events. It records what the
                       orchestration did and proves nothing: an attempt known only from it says so
                       (`source: "history"`) and has no charges, and nothing read there is a count.
    last_error         the pause as saved: its kind, the engine's message, the refusal of a budget, the
                       ruling of the adaptive policy, the diagnosis of an uncertain attempt (codes).

What the history shows is also used to refuse to conceal: a task whose
history records progress windows while its adaptive record is missing, or
holds fewer windows, has no count to show (`ADAPTIVE_STATE_MISSING`,
`ADAPTIVE_WINDOWS_MISSING`), never a count of zero. Since Step 15A the rule
is the engine's own (`adaptive.integrity`, every `ADAPTIVE_*` code), and a
Resume the engine would refuse before any agent call is not offered
(`resume.refuses`, from `core.resume_outlook`). Likewise, since Step 15B.1,
a task without an execution record whose history or runs show recorded
calls is `EXECUTION_RECORD_MISSING` by the engine's own rule
(`execution.record_lost`), its budgets unknown, never legacy.

Never in the view: a PID, a job handle, a process start time, a session ID or
its `S-` reference, a fingerprint, an absolute path, the launch record, a
prompt or a transcript. Logs are named by the IDs the Logs tab lists
(`App._logs`), which `…/log` accepts and nothing else. Text the engine saved
(a pause's message) passes through `sessions.mask` and `activity.redact`,
and is bounded.

The shape is versioned (`SCHEMA`, `VERSION`); a field is added, never
renamed or given another meaning, within a version. `revision` is a digest
of the whole view: equal for equal inputs, so a poller can tell that
nothing changed.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Iterable, Mapping

from . import adaptive, execution, sessions
from .activity import clip, redact

SCHEMA = "patchrondo.execution-report"
VERSION = 1
RECENT = 20             # attempts the view itself lists, the latest ones; `page` gives the others
PAGE = 50               # attempts of one page
PAGE_LIMIT = 200
EVENTS = 50             # continuation decisions listed, the latest ones
TEXT = 1200             # characters of a message the engine saved
LIST = 100              # IDs of one list (records, findings)

EXECUTION_KINDS = frozenset({"attempt_uncertain", "attempt_reconciled", "attempt_folder_exists",
                             "attempt_limit_reached", "execution_unreadable", "execution_record_missing",
                             "execution_policy_missing", "budget_exhausted", "no_progress", "regression",
                             "adaptive_unreadable", "resume_unconfirmed", "process_tree_unconfirmed",
                             "adaptive_state_missing", "adaptive_inconsistent"})
FOLDER = re.compile(r"iteration-(\d{3})/(?:(develop|review)/attempt-(\d{3})|(test-draft-\d{2,6}))")
ROLE_OF = {"develop": "developer", "review": "reviewer"}
SIGNALS = frozenset(str(signal) for signal in adaptive.Signal)
COURSES = frozenset(str(course) for course in adaptive.Course)
REASONS = frozenset(str(reason) for reason in adaptive.Reason)
CAUSES = frozenset(str(cause) for cause in adaptive.Cause)
DECLINED = frozenset(str(code) for code in execution.Declined)
OUTCOMES = frozenset(str(outcome) for outcome in execution.AttemptOutcome)
TERMINATIONS = frozenset(str(item) for item in execution.Termination)
MODES = frozenset(str(mode) for mode in execution.ContinuationMode)
TRUST = frozenset({"VERIFIED", "OBSERVED", "REPORTED", "UNKNOWN"})
UNITS = frozenset(str(unit) for unit in execution.Unit)
SCOPES = frozenset(str(scope) for scope in execution.Scope)
REFERENCE = adaptive.REFERENCE

# Whether an attempt's processes are known to have stopped, from its termination.
PROCESS = {execution.Termination.EXITED: "confirmed", execution.Termination.STOPPED: "confirmed",
           execution.Termination.NOT_STARTED: "confirmed", execution.Termination.RECONCILED: "confirmed",
           execution.Termination.RELEASED: "user_stated", execution.Termination.UNVERIFIED: "unresolved"}

WORDS = {
    "modes": {
        "legacy": "No execution record: this task's steps run as before Adaptive Execution, without attempts or "
                  "budgets. A task whose project enables execution is recorded from its next step.",
        "adaptive_disabled": "Each call is recorded as an attempt and admitted by the task's frozen budgets; the "
                             "adaptive policy is off for this task.",
        "adaptive_enabled": "Each call is recorded and admitted by the frozen budgets, and the adaptive policy may "
                            "continue a step or pause the task between iterations.",
        "unavailable": "The execution record cannot be used: nothing about attempts or budgets can be shown.",
    },
    "lifecycle": {
        "running": "The call is running in the run that holds the task's lock.",
        "uncertain": "No end on record, or stopped while what it started may still run: no other call starts.",
        "answer_received": "The CLI gave a final answer; the workflow judged it (a request for changes is an answer).",
        "failed": "The call ended without the answer its role needs.",
        "not_started": "No process was started for it.",
        "released": "You stated that its processes stopped; what it did is not known.",
        "reconciled": "PatchRondo later found it and everything it started gone; what it did is not known.",
        "unknown": "Only the history names this attempt, without its end.",
    },
    "process": {
        "confirmed": "Its process and what it started are known to have stopped.",
        "running": "Its process runs in the active run.",
        "unresolved": "Whether something it started still runs is not known: no other call starts beside it.",
        "user_stated": "You stated that its processes stopped; PatchRondo could not verify it.",
        "unknown": "Not on record.",
    },
    "budget_states": {
        "available": "Has room for what the next call may use.",
        "insufficient": "Has some left, but not what the next call may use.",
        "exhausted": "Nothing left.",
        "unknown_charge": "A call's usage in this unit is unknown, so nothing more can be admitted.",
        "unlimited": "Not limited in this unit.",
    },
    "declined": {
        "not_a_turn_limit": "The developer's call did not end at Claude's own turn limit.",
        "not_an_unusable_answer": "The reviewer's call did not end with an answer that could not be used.",
        "policy_unbound": "The task is not bound to an execution policy.",
        "adaptive_off": "The task's policy has the adaptive policy off.",
        "checkpoint_resume_off": "The task's policy has checkpoint resume off.",
        "not_the_developer": "A reviewer's step (Step 07).",
        "test_request": "A request for tests is not a call of the step.",
        "not_settled": "The call did not end by itself.",
        "released_attempt": "A call of the step was released: its effects are unknown.",
        "workspace_changed": "The review call changed the files, or they could not be compared.",
        "limit_reached": "The review step already made its one new review.",
        "budget": "No call fits what the budgets have left.",
        "reconciled_attempt": "A call of the step was reconciled: its effects are unknown.",
        "process_tree_unverified": "Nothing confirmed that the call and everything it started ended.",
        "brief_unavailable": "The continuation brief could not be prepared.",
        "descendants_left": "The CLI exited while processes it started still ran.",
        "windows_not_validated": "Real CLIs are not continued on native Windows before the validation with real "
                                 "providers.",
        "idle_calls": "Calls in a row reached the turn limit and left the files unchanged.",
        "files_not_measured": "After a continuation, a call whose effect on the files is unknown.",
    },
    "causes": {
        "verified_window": "Counted: verified on the files as they are.",
        "baseline_unavailable": "Not counted: its start was not kept or cannot be restored.",
        "observation_unavailable": "Not counted: its end could not be observed.",
        "snapshot_unknown": "Not counted: the files could not be fingerprinted.",
        "ledger_discontinuous": "Not counted: the ledger is not the one its start read.",
        "source_unreadable": "Not counted: a source on record could not be used.",
        "effects_unknown": "Not counted: a call may still run, was released or was reconciled.",
        "evidence_contradicted": "Not counted: records that count disagree on the same files.",
        "not_conclusive": "Not counted: a check proved nothing either way.",
        "verification_not_run": "Not counted: no check, review or user's check in the window.",
        "verification_not_applicable": "Not counted: what was verified is not about the files now.",
    },
    "recommendations": {str(reason): text for reason, text in adaptive.RECOMMENDATIONS.items()},
}

ISSUES = {
    "EXECUTION_RECORD_UNREADABLE": ("error", False, "The saved execution record cannot be read by this version; it is "
                                    "kept as it is. A run pauses with execution_unreadable."),
    "EXECUTION_RECORD_NEWER": ("error", False, "The saved execution record was written by a newer version; it is kept as "
                               "it is."),
    "EXECUTION_RECORD_MISSING": ("error", False, "The task's history or runs show recorded agent calls (or its history "
                                 "cannot be read to show it made none), but its state has no execution record: it may "
                                 "have been removed or replaced by an older copy. The budget it used and the policy it "
                                 "was bound to are unknown, not zero and not open again. A run pauses with "
                                 "execution_record_missing before any agent call and opens no new record; nothing is "
                                 "shown as if the task had never been recorded. Put back the task's state.json, or "
                                 "create a follow-up task."),
    # Step 15A: the engine's own rule (`adaptive.integrity`); a run pauses with the problem's kind before any call.
    **{str(problem): ("error", False, f"{words} A run pauses with {adaptive.PAUSE_OF[problem]} before any agent call"
                                      + ("." if problem is adaptive.Problem.RECORD_UNREADABLE
                                         else "; put back the task's state.json."))
       for problem, words in adaptive.PROBLEM_WORDS.items()},
    "HISTORY_UNREADABLE": ("warning", False, "The saved history is not a list: attempts of earlier steps and decisions "
                           "cannot be shown."),
    "ATTEMPT_END_NOT_IN_HISTORY": ("warning", False, "The history names attempts of earlier steps without their end; "
                                   "they are shown as unknown."),
}


# --- reading saved values strictly --------------------------------------------------------------------------------

def _text(value, limit: int = TEXT) -> str | None:
    return clip(redact(sessions.mask(value)), limit) if isinstance(value, str) else None


def _count(value, high: int = execution.COUNT_LIMIT) -> int | None:
    return value if type(value) is int and 0 <= value <= high else None


def _code(value, allowed) -> str | None:
    return value if type(value) is str and value in allowed else None


def _attempt_id(value) -> str | None:
    if type(value) is not str or not execution.ATTEMPT_ID.fullmatch(value):
        return None
    try:
        execution.attempt_number(value)
    except execution.InvalidRecord:
        return None
    return value


def attempt_id(value) -> str | None:
    """`value` when it is a valid attempt ID (`CX-0001`), None otherwise: checked before anything is read for it."""
    return _attempt_id(value)


def _ids(value, pattern: re.Pattern = REFERENCE) -> list[str]:
    if not isinstance(value, (list, tuple)):
        return []
    return [item for item in value if type(item) is str and pattern.fullmatch(item)][:LIST]


def _instant(value) -> str | None:
    return value if type(value) is str and len(value) <= 40 and re.fullmatch(r"[0-9T:.+\-Z ]+", value) else None


def _events(state: dict) -> tuple[list[dict], bool]:
    """The events of the task's history, in order; whether the history could be read. Another task's are left out."""
    history = state.get("history")
    if not isinstance(history, list):
        return [], "history" not in state
    task = state.get("id")
    return [entry for entry in history if isinstance(entry, dict)
            and (entry.get("task_id") is None or entry.get("task_id") == task)], True


def _folder(iteration: int, phase: str, ordinal: int | None, draft: str | None) -> str:
    """The folder of an attempt under `runs`, as `core._folder_of` names it."""
    if draft is not None:
        return f"iteration-{iteration:03d}/{draft}"
    return f"iteration-{iteration:03d}/{phase}/attempt-{ordinal:03d}"


def _logs_of(folder: str | None, logs: list[dict]) -> list[dict]:
    if folder is None:
        return []
    prefix = folder + "/"
    return [{"id": entry["id"], "label": entry.get("label"), "size": entry.get("size")}
            for entry in logs if entry["id"].startswith(prefix) and "/" not in entry["id"][len(prefix):]]


def _listed(logs: Iterable[Mapping]) -> list[dict]:
    """Log entries as the Logs tab lists them: an ID, a label and a size; never the file behind them."""
    found = []
    for entry in logs or ():
        if isinstance(entry, Mapping) and type(entry.get("id")) is str and len(entry["id"]) <= 300:
            found.append({"id": entry["id"], "label": entry.get("label") if isinstance(entry.get("label"), str) else None,
                          "size": _count(entry.get("size"))})
    return sorted(found, key=lambda item: item["id"])


# --- attempts -------------------------------------------------------------------------------------------------------

def _usage(item: execution.Usage, termination: str | None = None) -> dict:
    if item.unit is execution.Unit.TOKENS and item.availability is execution.Availability.OBSERVED \
            and _no_count(item.value, termination):
        return {"availability": "unknown", "value": None}
    return {"availability": str(item.availability), "value": item.value}


def _no_count(tokens, termination) -> bool:
    """Whether `tokens`, saved for a call, is a zero that counts nothing: the call's process ran, or may have.

    A CLI writes zeros when it received no count (`providers._claude_usage`,
    `streams.CodexStream`), and versions before December 20, 2026 saved
    Codex's as a count. Only a call that started no process used none
    (`core._unused`). The record is read as it was saved, never rewritten.
    """
    return tokens == 0 and termination != "not_started"


def _charges(item: execution.AttemptRecord) -> dict:
    """What the attempt charged each budget unit (`AttemptRecord.charges`) and on what basis: observed or the most allowed."""
    charged = item.charges()
    found = {
        "provider_calls": {"amount": charged[execution.Unit.PROVIDER_CALLS],
                           "basis": "not_started" if item.termination is execution.Termination.NOT_STARTED else "call"},
        "seconds": {"amount": charged[execution.Unit.SECONDS], "basis": "elapsed" if item.ended else "timeout"},
    }
    if execution.Unit.CLAUDE_TURNS in charged:
        observed = item.turns.availability is execution.Availability.OBSERVED
        found["claude_turns"] = {"amount": charged[execution.Unit.CLAUDE_TURNS],
                                 "basis": "observed" if observed else "turn_limit"}
    return found


def _lifecycle(ended: bool | None, outcome: str | None, termination: str | None, live: bool) -> str:
    if ended is None:
        return "unknown"
    if not ended:
        return "running" if live else "uncertain"
    if termination == "unverified":
        return "uncertain"
    if termination in ("released", "reconciled", "not_started"):
        return termination
    if outcome is None:
        return "unknown"
    return "answer_received" if outcome == "COMPLETED" else "failed"


def _process(ended: bool | None, termination: str | None, live: bool) -> str:
    if ended is None:
        return "unknown"
    if not ended:
        return "running" if live else "unresolved"
    return PROCESS.get(execution.Termination(termination), "unknown") if termination in TERMINATIONS else "unknown"


def _of_record(item: execution.AttemptRecord, told: dict, live: bool, activity: str | None, logs: list[dict]) -> dict:
    outcome = None if item.outcome is None else str(item.outcome)
    termination = None if item.termination is None else str(item.termination)
    usage = {"claude_turns": _usage(item.turns), "tokens": _usage(item.tokens, termination)}
    resume = item.resume
    return {
        "id": item.attempt_id, "number": item.number, "source": "execution_record",
        "iteration": item.iteration, "phase": str(item.phase), "role": item.role, "ordinal": item.ordinal,
        "provider": item.provider, "purpose": "test_draft" if item.draft is not None else "step",
        "status": str(item.status), "lifecycle": _lifecycle(item.ended, outcome, termination, live),
        "outcome": outcome, "failure_kind": item.failure_kind, "termination": termination,
        "process": _process(item.ended, termination, live),
        "effects_unknown": item.termination in execution.EFFECTS_UNKNOWN or item.outcome is execution.AttemptOutcome.UNKNOWN,
        "continuation": {"is_continuation": item.continuation is not execution.ContinuationMode.NONE,
                         "mode": str(item.continuation), "after": told.get("after"),
                         "native_resume": None if resume is None else {
                             "selected": str(resume.selected), "capability": resume.capability,
                             "fallback_reason": resume.reason}},
        "started_at": item.started_at, "ended_at": item.ended_at, "elapsed_seconds": item.elapsed_seconds,
        "limits": {"claude_turns": item.turn_limit, "seconds": item.timeout_seconds},
        "usage": usage, "charges": _charges(item), "files": activity,
        "session_kept": item.session is not None,
        "logs": _logs_of(_folder(item.iteration, str(item.phase), item.ordinal, item.draft), logs),
    }


def _told(events: list[dict]) -> dict[str, dict]:
    """What the history says of each attempt it names: start, end, release, reconciliation, continuation."""
    found: dict[str, dict] = {}
    for entry in events:
        name = entry.get("event")
        if name not in ("attempt_started", "attempt_ended", "attempt_released", "attempt_reconciled",
                        "continuation_started"):
            continue
        ident = _attempt_id(entry.get("attempt"))
        if ident is None:
            continue
        told = found.setdefault(ident, {})
        if name == "attempt_started":
            match = FOLDER.fullmatch(entry["folder"]) if type(entry.get("folder")) is str else None
            if match is not None:
                told.update(iteration=int(match.group(1)), phase=match.group(2) or "develop",
                            ordinal=int(match.group(3)) if match.group(3) else None, draft=match.group(4),
                            folder=entry["folder"])
            told.update(started_at=_instant(entry.get("at")), turn_limit=_count(entry.get("turn_limit")),
                        timeout_seconds=_count(entry.get("timeout_seconds")),
                        purpose="test_draft" if entry.get("purpose") == "test_draft" else "step")
            if _code(entry.get("continuation"), MODES):
                told["mode"] = entry["continuation"]
            if _attempt_id(entry.get("after")):
                told["after"] = entry["after"]
        elif name == "attempt_ended":
            told.update(ended=True, ended_at=_instant(entry.get("at")), outcome=_code(entry.get("outcome"), OUTCOMES),
                        termination=_code(entry.get("termination"), TERMINATIONS),
                        elapsed_seconds=_count(entry.get("elapsed_seconds")),
                        failure_kind=entry.get("failure_kind") if type(entry.get("failure_kind")) is str
                        and execution.FAILURE_KIND.fullmatch(entry["failure_kind"]) else None,
                        turns=_count(entry.get("turns")), tokens=_count(entry.get("tokens")))
        elif name == "attempt_released":
            told["termination"] = "released"
        elif name == "attempt_reconciled":
            told["termination"] = "reconciled"
            if _code(entry.get("outcome"), OUTCOMES):
                told.update(ended=True, outcome=entry["outcome"])
        elif name == "continuation_started":
            if _attempt_id(entry.get("after")):
                told["after"] = entry["after"]
            if _code(entry.get("mode"), MODES):
                told["mode"] = entry["mode"]
    return found


def _of_history(ident: str, told: dict, state: dict, logs: list[dict]) -> dict:
    """An attempt of an earlier step, as the history tells it: no charges, nothing it does not say."""
    phase = told.get("phase")
    role = ROLE_OF.get(phase)
    provider = state.get(role) if role and state.get(role) in execution.PROVIDERS else None
    ended = told.get("ended")
    outcome, termination = told.get("outcome"), told.get("termination")
    claude = provider == "claude"

    def observed(name: str, applies: bool) -> dict:
        if not applies:
            return {"availability": "not_applicable", "value": None}
        if not ended or told.get(name) is None or (name == "tokens" and _no_count(told[name], termination)):
            return {"availability": "unknown", "value": None}
        return {"availability": "observed", "value": told[name]}

    mode = told.get("mode", "none")
    folder = told.get("folder")
    if folder is None and told.get("iteration") and phase and (told.get("ordinal") or told.get("draft")):
        folder = _folder(told["iteration"], phase, told.get("ordinal"), told.get("draft"))
    return {
        "id": ident, "number": execution.attempt_number(ident), "source": "history",
        "iteration": told.get("iteration"), "phase": phase, "role": role, "ordinal": told.get("ordinal"),
        "provider": provider, "purpose": told.get("purpose", "step"),
        "status": "ended" if ended else None,
        "lifecycle": _lifecycle(True if ended else None, outcome, termination, False),
        "outcome": outcome, "failure_kind": told.get("failure_kind"), "termination": termination,
        "process": _process(True if ended else None, termination, False),
        "effects_unknown": termination in ("released", "reconciled") or outcome == "UNKNOWN" or not ended,
        "continuation": {"is_continuation": mode != "none", "mode": mode, "after": told.get("after"),
                         "native_resume": None},
        "started_at": told.get("started_at"), "ended_at": told.get("ended_at"),
        "elapsed_seconds": told.get("elapsed_seconds"),
        "limits": {"claude_turns": told.get("turn_limit") if claude else None, "seconds": told.get("timeout_seconds")},
        "usage": {"claude_turns": observed("turns", claude if provider else True),
                  "tokens": observed("tokens", True)},
        "charges": None, "files": None, "session_kept": None,
        "logs": _logs_of(folder if type(folder) is str and FOLDER.fullmatch(folder) else None, logs),
    }


def _attempts(state: dict, record: execution.ExecutionRecord | None, events: list[dict], logs: list[dict],
              live: bool) -> tuple[list[dict], bool]:
    """Every attempt of the task, by attempt number: the current step's from the record, earlier ones from the history.

    Also whether some attempt of an earlier step is named without its end.
    """
    told = _told(events)
    found: dict[str, dict] = {}
    step = record.step if record is not None else None
    if step is not None:
        ran = [item for item in step.attempts if item.draft is None and not (
            item.continuation is not execution.ContinuationMode.NONE
            and item.termination is execution.Termination.NOT_STARTED)]
        activity = dict(zip((item.attempt_id for item in ran), (str(kind) for kind in execution.call_activity(step))))
        for item in step.attempts:
            found[item.attempt_id] = _of_record(item, told.get(item.attempt_id, {}), live and item is step.last,
                                                activity.get(item.attempt_id), logs)
    incomplete = False
    for ident, entry in told.items():
        if ident in found:
            continue
        if record is not None and execution.attempt_number(ident) >= record.next_attempt:
            continue  # an ID the record never gave: the history is not this task's record
        found[ident] = _of_history(ident, entry, state, logs)
        incomplete = incomplete or not entry.get("ended")
    return sorted(found.values(), key=lambda item: item["number"]), incomplete


# --- budgets and usage ----------------------------------------------------------------------------------------------

def _line(line: execution.BudgetLine, scope: str, refusal: Mapping | None) -> dict:
    refuses = bool(refusal) and refusal.get("scope") == scope and refusal.get("unit") == str(line.unit)
    if line.limit is None:
        state = "unlimited"
    elif line.unknown:
        state = "unknown_charge"
    elif line.remaining == 0:
        state = "exhausted"
    elif refuses:
        state = "insufficient"
    else:
        state = "available"
    return {"unit": str(line.unit), "limit": line.limit, "charged": line.used, "unknown_charges": line.unknown,
            "remaining": line.remaining, "state": state, "refuses_next_call": refuses}


def _refusal_of(raw) -> dict | None:
    """A refusal of a budget as saved (`Refusal.to_dict`), checked field by field; None when it is not one."""
    if not isinstance(raw, dict) or _code(raw.get("scope"), SCOPES) is None or _code(raw.get("unit"), UNITS) is None:
        return None
    numbers = {name: _count(raw.get(name)) for name in ("limit", "used", "unknown", "requested")}
    if any(value is None for value in numbers.values()):
        return None
    return {"scope": raw["scope"], "unit": raw["unit"], **numbers}


def _observed(attempts: list[dict]) -> dict:
    """Usage the CLIs reported for the attempts listed, apart from what was charged: unknown is never 0."""
    found = {}
    for unit in ("claude_turns", "tokens"):
        values = [item["usage"][unit] for item in attempts]
        found[unit] = {"observed": sum(value["value"] for value in values if value["availability"] == "observed"),
                       "calls_observed": sum(value["availability"] == "observed" for value in values),
                       "calls_unknown": sum(value["availability"] == "unknown" for value in values),
                       "calls_not_applicable": sum(value["availability"] == "not_applicable" for value in values)}
        if not found[unit]["calls_observed"]:
            found[unit]["observed"] = None
    elapsed = [item["elapsed_seconds"] for item in attempts if type(item["elapsed_seconds"]) is int]
    found["seconds"] = {"elapsed": sum(elapsed) if elapsed else None, "calls_measured": len(elapsed),
                        "calls_unmeasured": len(attempts) - len(elapsed)}
    return found


def _budgets(state: dict, record: execution.ExecutionRecord | None, problem: str | None, attempts: list[dict],
             admission: Mapping | None) -> dict:
    error = state.get("last_error") if isinstance(state.get("last_error"), dict) else {}
    exhausted = None
    if error.get("kind") == "budget_exhausted":
        exhausted = {"refusal": _refusal_of(error.get("budget")), "message": _text(error.get("message"))}
    if record is None:
        return {"state": "unavailable" if problem else "not_applicable", "reason": problem, "task": None, "step": None,
                "exhausted": exhausted, "next_call": {"checked": False}, "usage": {"task": _observed(attempts)}}
    checked = admission is not None and admission.get("checked") is True
    refusal = None
    if checked and admission.get("refusal") is not None:
        found = admission["refusal"]
        refusal = _refusal_of(found.to_dict() if hasattr(found, "to_dict") else found)
    step = record.step
    step_attempts = [item for item in attempts if item["source"] == "execution_record"]
    return {
        "state": "available", "reason": None,
        "task": {"lines": [_line(line, "task", refusal) for line in record.budget.lines]},
        "step": None if step is None else {
            "iteration": step.iteration, "phase": str(step.phase), "role": step.role, "provider": step.provider,
            "lines": [_line(line, "phase", refusal) for line in step.budget.lines]},
        "exhausted": exhausted,
        "next_call": {"checked": checked, **({"admitted": refusal is None, "refusal": refusal} if checked else {})},
        "usage": {"step": _observed(step_attempts), "task": _observed(attempts),
                  "task_attempts_from_history": sum(item["source"] == "history" for item in attempts)},
    }


# --- policy, step, continuation ---------------------------------------------------------------------------------------

def _policy(record: execution.ExecutionRecord | None) -> dict | None:
    if record is None:
        return None
    if record.policy is None:
        return {"bound": False, "schema": 1}
    settings = execution.ExecutionSettings.parse(record.policy)  # valid: `bound_policy` checked it when it was loaded
    return {"bound": True, "schema": 2, "profile": None if settings.profile is None else str(settings.profile),
            "adaptive": settings.adaptive, "checkpoint_resume": settings.checkpoint_resume,
            "native_resume": settings.native_resume, "no_progress_windows": settings.no_progress_windows,
            "limits": None if settings.limits is None else settings.limits.to_dict(),
            "explicit": sorted(f"{scale}.{role + '.' if role else ''}{unit}" for scale, role, unit in settings.explicit)}


def _frozen(state: dict, role: str | None) -> dict:
    runs = state.get("agent_runs") if isinstance(state.get("agent_runs"), dict) else {}
    iteration = state.get("iteration")
    record = runs.get(f"{iteration:03d}:{role}") if role and type(iteration) is int else None
    values = record.get("values") if isinstance(record, dict) and isinstance(record.get("values"), dict) else {}
    return {name: _text(values.get(name), 80) for name in ("model", "effort")} | {"frozen": isinstance(record, dict)}


def _current(state: dict, record: execution.ExecutionRecord | None) -> dict:
    phase = state.get("phase") if isinstance(state.get("phase"), str) else None
    role = ROLE_OF.get(phase)
    provider = state.get(role) if role and state.get(role) in execution.PROVIDERS else None
    step = record.step if record is not None else None
    found = {"iteration": _count(state.get("iteration")), "phase": phase, "role": role, "provider": provider,
             **_frozen(state, role), "step": None}
    if step is not None:
        found["step"] = {
            "iteration": step.iteration, "phase": str(step.phase), "role": step.role, "provider": step.provider,
            "profile": str(step.profile), "status": str(step.status),
            "current": (step.iteration, str(step.phase)) == (state.get("iteration"), phase),
            "call_limits": {"claude_turns": {"value": step.call.turn_limit, "source": str(step.call.turn_source)},
                            "seconds": {"value": step.call.timeout_seconds, "source": str(step.call.timeout_source)}},
            "attempts": len(step.attempts),
            "continuations": sum(1 for item in step.attempts if item.continuation is not execution.ContinuationMode.NONE
                                 and item.termination is not execution.Termination.NOT_STARTED),
            "continuation_bound": execution.continuation_bound(step),
            "uncertain": None if step.uncertain is None else step.uncertain.attempt_id,
        }
    return found


def _roles(state: dict, attempts: list[dict]) -> dict:
    """Each role's provider and its last call of a step (not a request for tests), from the attempts listed."""
    found = {}
    for role in ROLE_OF.values():
        last = next((item for item in reversed(attempts) if item["role"] == role and item["purpose"] == "step"), None)
        found[role] = {"provider": state.get(role) if state.get(role) in execution.PROVIDERS else None,
                       "last_attempt": None if last is None else {
                           key: last[key] for key in ("id", "iteration", "lifecycle", "outcome", "process", "source")}}
    return found


def _decision(entry: dict, name: str) -> dict:
    found = {"event": name, "event_id": entry.get("id") if isinstance(entry.get("id"), str) else None,
             "at": _instant(entry.get("at")), "iteration": _count(entry.get("iteration"))}
    if name == "continuation_started":
        found.update(attempt=_attempt_id(entry.get("attempt")), after=_attempt_id(entry.get("after")),
                     mode=_code(entry.get("mode"), MODES), continuation=_count(entry.get("continuation")),
                     of=_count(entry.get("of")), resumed=entry.get("resumed") is True)
    else:
        reason = _code(entry.get("reason"), DECLINED)
        found.update(after=_attempt_id(entry.get("after")), reason=reason, made=_count(entry.get("made")),
                     words=WORDS["declined"].get(reason) if reason else None)
    return found


def _continuation(record: execution.ExecutionRecord | None, events: list[dict]) -> dict:
    policy = None
    if record is not None and record.policy is not None:
        settings = execution.ExecutionSettings.parse(record.policy)
        policy = {"opted_in": settings.adaptive and settings.checkpoint_resume, "native_resume": settings.native_resume}
    decided = [_decision(entry, entry["event"]) for entry in events
               if entry.get("event") in ("continuation_started", "continuation_declined")]
    return {"policy": policy, "decisions": len(decided), "last": decided[-1] if decided else None,
            "history": decided[-EVENTS:]}


# --- progress and the adaptive policy ---------------------------------------------------------------------------------

def _edge(item: adaptive.Edge | None) -> dict | None:
    if item is None:
        return None
    return {"fingerprint_known": item.fingerprint is not None, "ledger_records": item.ledger_records,
            "attempts_made": item.attempts_made}


def _window(item: adaptive.Window) -> dict:
    return {"iteration": item.iteration, "classification": item.classification, "cause": str(item.cause),
            "counted": item.eligible, "verified_progress": item.progressed, "regression": item.regressed,
            "verification_ran": item.verification_ran, "files_changed": item.files_changed,
            "progress_records": list(item.progress), "regression_records": list(item.regression),
            "findings_new": list(item.findings_new), "findings_repeated": list(item.findings_repeated),
            "unknown": list(item.unknown), "streak": item.streak, "start": _edge(item.start), "end": _edge(item.end)}


def _ruling(raw, event: str | None, entry: dict | None) -> dict | None:
    """A decision of the adaptive policy as saved (`Ruling.brief`): its codes, counts and references, checked."""
    if not isinstance(raw, dict) or _code(raw.get("course"), COURSES) is None or _code(raw.get("reason"), REASONS) is None:
        return None
    return {"source": event, "event_id": entry.get("id") if entry and isinstance(entry.get("id"), str) else None,
            "at": _instant(entry.get("at")) if entry else None,
            "iteration": _count(entry.get("iteration")) if entry else None,
            "course": raw["course"], "reason": raw["reason"], "progress": _code(raw.get("progress"), SIGNALS),
            "basis": _code(raw.get("basis"), TRUST), "threshold": _count(raw.get("threshold")),
            "streak": _count(raw.get("streak")), "idle": _count(raw.get("idle")), "cause": _code(raw.get("cause"), CAUSES),
            "windows": [value for value in raw.get("windows") or [] if _count(value)][:LIST]
            if isinstance(raw.get("windows"), list) else [],
            "references": _ids(raw.get("references")), "repeated_findings": _ids(raw.get("repeated_findings")),
            "recommendation": WORDS["recommendations"].get(raw["reason"])}


def _last_ruling(state: dict, events: list[dict]) -> dict | None:
    for entry in reversed(events):
        name = entry.get("event")
        if name == "progress_window":
            found = _ruling(entry, name, entry)
        elif name in ("continuation_started", "continuation_declined", "task_paused"):
            found = _ruling(entry.get("adaptive"), name, entry)
        else:
            continue
        if found is not None:
            return found
    error = state.get("last_error") if isinstance(state.get("last_error"), dict) else {}
    return _ruling(error.get("adaptive"), "last_error", None)


def _progress(state: dict, record: execution.ExecutionRecord | None, events: list[dict], issues: list[str],
              stale: list[dict] | None, policy_known: bool = True, record_unknown: bool = False) -> dict:
    """`record_unknown`: the execution record is missing or cannot be read, so whether the task was bound to an
    adaptive policy is not known (Step 15B.1): never shown as a task without one."""
    threshold = adaptive.threshold_of(record) if record is not None else None
    told = sorted({entry["iteration"] for entry in events if entry.get("event") == "progress_window"
                   and type(entry.get("iteration")) is int})
    # The engine's rule (Step 15A): whatever keeps a run from relying on the record keeps the view from showing a count.
    found = adaptive.integrity(state, record, policy_known=policy_known)
    problem = found.reason if found is not None and found.problem is adaptive.Problem.RECORD_UNREADABLE else None
    kept = None if found is not None and problem is not None else adaptive.load(state)
    if found is not None:
        issues.append(str(found.problem))
    trusted = kept is not None and found is None
    if found is not None or (record_unknown and kept is None):
        state_ = "unavailable"
    elif threshold is None and kept is None:
        state_ = "not_applicable"
    elif kept is None or not kept.windows:
        state_ = "no_window_recorded"
    else:
        state_ = "tracked"
    windows = list(kept.windows) if trusted else []
    if trusted:
        streak, basis = kept.streak, "adaptive_record"
    elif state_ == "no_window_recorded":
        streak, basis = 0, "no_window_recorded"
    else:
        streak, basis = None, "unavailable"
    if state_ == "not_applicable":
        streak, basis = None, "not_applicable"
    latest = windows[-1] if windows else None
    progressed = next((item for item in reversed(windows) if item.progressed), None)
    under_way = None
    if trusted and kept.baseline is not None:
        under_way = {"iteration": kept.baseline.boundary.iteration, "attempts_made": kept.baseline.boundary.attempts_made,
                     "calls_kept": len(kept.calls)}
    return {
        "state": state_, "problem": None if problem is None else _text(str(problem), 300),
        "integrity": None if found is None else found.brief(),  # Step 15A: the code a run pauses with, and why
        "threshold": threshold, "streak": streak, "streak_basis": basis,
        "classification": latest.classification if latest is not None else None,
        "latest_window": None if latest is None else _window(latest),
        "windows": [_window(item) for item in windows],
        "windows_in_history": told,
        "window_under_way": under_way,
        "last_verified_progress": None if progressed is None else {"iteration": progressed.iteration,
                                                                    "records": list(progressed.progress)},
        "last_decision": _last_ruling(state, events),
        "stale_evidence": {"checked": stale is not None, "checks": list(stale or [])},
    }


# --- blocker and actions --------------------------------------------------------------------------------------------

def _blocker(state: dict, record: execution.ExecutionRecord | None) -> dict | None:
    if state.get("status") not in ("paused", "blocked"):
        return None
    error = state.get("last_error")
    if isinstance(error, str):
        return {"kind": _text(error, 80), "source": "engine", "message": None, "attempt": None}
    if not isinstance(error, dict):
        return None
    kind = error.get("kind") if type(error.get("kind")) is str and execution.FAILURE_KIND.fullmatch(error["kind"]) \
        else None
    engine = kind in execution.ENGINE_KINDS or kind in EXECUTION_KINDS
    uncertain = record.step.uncertain if record is not None and record.step is not None else None
    reconciliation = error.get("reconciliation") if isinstance(error.get("reconciliation"), dict) else None
    found = {"kind": kind, "source": error.get("source") if error.get("source") in ("environment", "acceptance", "gate")
             else "execution" if kind in EXECUTION_KINDS else "engine" if engine else "agent",
             "provider": error.get("provider") if error.get("provider") in execution.PROVIDERS else None,
             "at": _instant(error.get("at")), "message": _text(error.get("message")),
             "message_from": "engine" if engine else "provider_output",
             "attempt": uncertain.attempt_id if uncertain is not None else None}
    if kind == "budget_exhausted":
        found["budget"] = _refusal_of(error.get("budget"))
    if reconciliation is not None:
        found["reconciliation"] = {
            "finding": _code(reconciliation.get("finding"), {"never_started", "terminated_unrecorded", "active",
                                                             "uncertain", "corrupt"}),
            "evidence": [value for value in reconciliation.get("evidence") or [] if type(value) is str
                         and re.fullmatch(r"[a-z][a-z_]{0,63}", value)][:LIST]
            if isinstance(reconciliation.get("evidence"), list) else []}
    if isinstance(error.get("adaptive"), dict):
        found["adaptive"] = _ruling(error["adaptive"], "last_error", None)
    integrity = error.get("integrity")
    if isinstance(integrity, dict):
        # Step 15A: the adaptive record's problem as the pause saved it (`adaptive.Integrity.brief`), checked; Step
        # 15B.1: or what showed that the missing execution record existed (`execution.Lost.brief`).
        lost = integrity.get("code") == execution.RECORD_MISSING
        known = frozenset(execution.LOST_EVIDENCE) if lost else adaptive.EVIDENCE
        found["integrity"] = {
            "code": _code(integrity.get("code"), frozenset(str(problem) for problem in adaptive.Problem)
                          | {execution.RECORD_MISSING}),
            "iterations": [value for value in integrity.get("iterations") or [] if _count(value)][:LIST]
            if isinstance(integrity.get("iterations"), list) else [],
            "evidence": [value for value in integrity.get("evidence") or [] if _code(value, known)][:LIST]
            if isinstance(integrity.get("evidence"), list) else []}
        if lost:
            found["integrity"]["attempts"] = [value for value in integrity.get("attempts") or []
                                              if _attempt_id(value)][:LIST] \
                if isinstance(integrity.get("attempts"), list) else []
    if type(error.get("retry_at")) is str:
        found["retry_at"] = _instant(error["retry_at"])
    return found


def _action(kind: str, label: str, available: bool, via: str | None, reason: str | None = None, **extra) -> dict:
    return {"kind": kind, "label": label, "available": available, "via": via,
            "why": None if available else reason, **extra}


def _actions(state: dict, record: execution.ExecutionRecord | None, runtime: Mapping | None, resume: Mapping | None,
             blocker: dict | None, logs: list[dict]) -> list[dict]:
    """The operations the backend carries out from here, and those Step 14 may show but that do not exist."""
    status = state.get("status")
    ended = status in ("done", "blocked")
    task = state.get("id") if type(state.get("id")) is str and execution.TASK_ID.fullmatch(state["id"]) else None
    found = []
    if runtime is None:
        found.append(_action("resume", "Resume", False, "dashboard:run", "Not evaluated here: the dashboard says it"))
    else:
        waits = resume.get("waits") if resume else None
        refuses = resume.get("refuses") if resume else None  # Step 15A: a run would pause before any agent call
        can = bool(runtime.get("can_start")) and not ended
        reason = ("The task has ended" if ended else "Available when the task is not running" if not can
                  else f"A Resume would return the saved state: {waits}" if waits
                  else f"A Resume would pause before any agent call: {refuses}" if refuses else None)
        found.append(_action("resume", "Run" if status == "ready" else "Resume", can and not waits and not refuses,
                             "dashboard:run", reason, calls_agents=True))
        # Step 15B.2: on native Windows the backend's reason, the run a stop would name and where a stop stands.
        stop = runtime.get("stop") if isinstance(runtime.get("stop"), Mapping) else {}
        shown = stop.get("status") if isinstance(stop.get("status"), Mapping) else None
        found.append(_action("stop", "Stop the run", bool(runtime.get("can_stop")), "dashboard:stop",
                             stop.get("explanation") or "Only a live run on POSIX can be stopped from the dashboard",
                             stop_via=stop.get("via"), run_id=stop.get("run_id"), stop_code=stop.get("why"),
                             stop_status=None if shown is None else
                             {key: shown.get(key) for key in ("status", "code", "message", "acknowledged")}))
    uncertain = record.step.uncertain if record is not None and record.step is not None else None
    if uncertain is not None and task:
        found.append(_action("diagnose_attempt", f"Diagnose {uncertain.attempt_id}", True, "cli",
                             command=f"patchrondo release-attempt {task} {uncertain.attempt_id}"))
        active = (blocker or {}).get("reconciliation", {}).get("finding") == "active"
        found.append(_action("release_attempt", f"Release {uncertain.attempt_id}", False, "cli",
                             "A process of this attempt may be running" if active else
                             "Your statement that its processes stopped; the dashboard has no control for it",
                             command=f"patchrondo release-attempt {task} {uncertain.attempt_id} --confirm-stopped",
                             available_from_cli=not active))
    if record is not None:
        found.append(_action("amend_budget", "Change the task's budget", False, None,
                             "Budgets are frozen with the task; no amendment exists in this version"))
        found.append(_action("change_execution_policy", "Change the execution policy", False, None,
                             "The task is bound to the policy it was first recorded with; a change to the project's "
                             "section applies to tasks recorded afterwards"))
    gate_like = (blocker or {}).get("source") in ("gate", "acceptance") or isinstance(state.get("gate"), dict)
    found.append(_action("open_verification", "Open the Verification Center", gate_like, "dashboard:verification",
                         "No gate decision or criterion waits for verification"))
    found.append(_action("view_logs", "Open the logs", bool(logs), "dashboard:log", "No log of this task is listed"))
    return found


# --- the view -------------------------------------------------------------------------------------------------------

def _record(state: dict) -> tuple[execution.ExecutionRecord | None, str, str | None, int | None]:
    """The execution record, its state (`present`, `absent`, `unreadable`, `newer`), the problem and its schema."""
    try:
        record = execution.load(state)
    except execution.InvalidRecord as exc:
        return None, "newer" if exc.newer else "unreadable", _text(str(exc), 300), None
    if record is None:
        return None, "absent", None, None
    return record, "present", None, 1 if record.policy is None else 2


def build(state: dict, *, logs: Iterable[Mapping] = (), runtime: Mapping | None = None,
          admission: Mapping | None = None, resume: Mapping | None = None, record_missing: bool | None = None,
          stale: list[dict] | None = None, configured: Mapping | None = None, lost: Mapping | None = None) -> dict:
    """The execution view of one task, from its saved state and what the caller read. Pure and deterministic.

    `logs` are the entries the Logs tab lists (ID, label, size). `runtime`
    is `runinfo.runtime` (only `activity`, `active`, `can_start` and
    `can_stop` are read). `admission` is `{"checked": True, "refusal": …}`
    from `core._refusal`; `resume` is `{"waits": code}` when a Resume would
    return the saved state (the predicates of `core.run_task`), and
    `"refuses": code` when it would pause before any agent call (Step 15A);
    `record_missing` is `core._record_missing` and `lost` what showed it
    (`execution.Lost.brief`); `stale` the checks whose evidence no longer
    counts (`provenance.overview`); `configured` the project's `execution`
    section as it is now. Each may be left out: the view then says it was
    not checked. Without `record_missing`, the state's part of the engine's
    rule (`execution.record_lost`, Step 15B.1) still says a missing record:
    the runs are what was not checked.
    """
    if not isinstance(state, dict):
        raise ValueError("a task state is a JSON object")
    listed = _listed(logs)
    record, saved, problem, schema = _record(state)
    events, readable = _events(state)
    issues: list[str] = []
    if not readable:
        issues.append("HISTORY_UNREADABLE")
    if saved == "unreadable":
        issues.append("EXECUTION_RECORD_UNREADABLE")
    elif saved == "newer":
        issues.append("EXECUTION_RECORD_NEWER")
    shown = execution.record_lost(state) if saved == "absent" else None  # the engine's rule, on the state alone
    evidence: list[str] = []
    if saved == "absent" and (record_missing or shown is not None):
        saved = "missing"
        issues.append("EXECUTION_RECORD_MISSING")
        given = lost.get("evidence") if isinstance(lost, Mapping) and isinstance(lost.get("evidence"), list) else []
        evidence = [code for code in execution.LOST_EVIDENCE
                    if code in given or (shown is not None and code in shown.evidence)]
    live = bool(runtime and runtime.get("active"))
    attempts, incomplete = _attempts(state, record, events, listed, live)
    if incomplete:
        issues.append("ATTEMPT_END_NOT_IN_HISTORY")
    if record is not None:
        mode = "adaptive_enabled" if adaptive.threshold_of(record) is not None else "adaptive_disabled"
    else:
        mode = "legacy" if saved == "absent" else "unavailable"
    progress_view = _progress(state, record, events, issues, stale, policy_known=saved not in ("unreadable", "newer"),
                              record_unknown=saved in ("missing", "unreadable", "newer"))
    blocker = _blocker(state, record)
    gate = state.get("gate") if isinstance(state.get("gate"), dict) else None
    window = progress_view["latest_window"] or {}
    view = {
        "schema": SCHEMA, "version": VERSION,
        "task": {"id": state.get("id") if type(state.get("id")) is str and execution.TASK_ID.fullmatch(state["id"])
                 else None, "title": _text(state.get("title"), 200), "status": _text(state.get("status"), 40),
                 "phase": _text(state.get("phase"), 40), "iteration": _count(state.get("iteration")),
                 "updated_at": _instant(state.get("updated_at"))},
        "mode": mode,
        "record": {"state": saved, "schema": schema, "problem": problem, "evidence": evidence},
        "configured": None if configured is None else dict(configured),
        "policy": _policy(record),
        "current": _current(state, record),
        "roles": _roles(state, attempts),
        "runtime": None if runtime is None else {key: runtime.get(key) for key in ("activity", "active", "can_start")},
        "attempts": {"total": len(attempts), "listed": min(len(attempts), RECENT),
                     "from_history": sum(item["source"] == "history" for item in attempts),
                     "items": attempts[-RECENT:]},
        "budgets": _budgets(state, record, problem if saved in ("unreadable", "newer") else
                            ISSUES["EXECUTION_RECORD_MISSING"][2] if saved == "missing" else None, attempts, admission),
        "continuation": _continuation(record, events),
        "progress": progress_view,
        "blocker": blocker,
        "verification": {"gate": None if gate is None else {
            "id": gate.get("id") if type(gate.get("id")) is str and len(gate["id"]) <= 40 else None,
            "decision": _text(gate.get("decision"), 40), "next_action": _text(gate.get("next_action"), 40)},
            "references": sorted(set(window.get("progress_records", []) + window.get("regression_records", []))),
            "stale_evidence": progress_view["stale_evidence"]},
        "actions": _actions(state, record, runtime, resume, blocker, listed),
        "words": WORDS,
    }
    found = list(dict.fromkeys(issues))
    view["integrity"] = {"status": "error" if any(ISSUES[code][0] == "error" for code in found)
                         else "warning" if found else "ok",
                         "issues": [{"code": code, "level": ISSUES[code][0], "release_blocking": ISSUES[code][1],
                                     "message": ISSUES[code][2]} for code in found]}
    view["revision"] = revision(view)
    return view


def revision(view: Mapping) -> str:
    """A digest of a view without its own revision: equal for equal views, whatever order they were built in."""
    text = json.dumps({key: value for key, value in view.items() if key != "revision"}, sort_keys=True,
                      ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]


def page(state: dict, *, logs: Iterable[Mapping] = (), runtime: Mapping | None = None, offset=0, limit=PAGE) -> dict:
    """One page of a task's attempts, by attempt number. `offset` and `limit` are checked; a bad one raises ValueError."""
    try:
        offset, limit = int(offset), int(limit)
    except (TypeError, ValueError):
        raise ValueError("offset and limit must be whole numbers") from None
    if offset < 0 or not 1 <= limit <= PAGE_LIMIT:
        raise ValueError(f"offset must be 0 or more and limit between 1 and {PAGE_LIMIT}")
    record, _saved, _problem, _schema = _record(state)
    events, _ = _events(state)
    attempts, _ = _attempts(state, record, events, _listed(logs), bool(runtime and runtime.get("active")))
    return {"schema": SCHEMA, "version": VERSION, "total": len(attempts), "offset": offset, "limit": limit,
            "items": attempts[offset:offset + limit]}


def one(state: dict, attempt_id, *, logs: Iterable[Mapping] = (), runtime: Mapping | None = None) -> dict:
    """One attempt of a task by its ID. Anything that is not an attempt ID of this task raises KeyError: nothing is read."""
    ident = _attempt_id(attempt_id)
    if ident is None:
        raise KeyError("Attempt not found")
    record, _saved, _problem, _schema = _record(state)
    events, _ = _events(state)
    attempts, _ = _attempts(state, record, events, _listed(logs), bool(runtime and runtime.get("active")))
    found = next((item for item in attempts if item["id"] == ident), None)
    if found is None:
        raise KeyError("Attempt not found")
    return {"schema": SCHEMA, "version": VERSION, "attempt": found}


# --- report.md -----------------------------------------------------------------------------------------------------

def rows(state: dict) -> list[str]:
    """The Execution section of `report.md`, from the same view. Nothing for a task that was never recorded."""
    view = build(state)
    if view["mode"] == "legacy" and all(issue["code"] == "HISTORY_UNREADABLE" for issue in view["integrity"]["issues"]):
        return []  # a task never recorded keeps the report it had; its unreadable history is said under History
    lines = ["", "## Execution", "", f"- **Mode**: `{view['mode']}`. {WORDS['modes'][view['mode']]}"]
    policy = view["policy"]
    if policy and policy["bound"]:
        lines.append(f"- **Policy**: profile `{policy['profile']}`, adaptive {'on' if policy['adaptive'] else 'off'}, "
                     f"checkpoint resume {'on' if policy['checkpoint_resume'] else 'off'}, native resume "
                     f"`{policy['native_resume']}`, no-progress windows {policy['no_progress_windows']} (bound to the task)")
    elif policy:
        lines.append("- **Policy**: none bound (a record saved before the binding existed)")
    for issue in view["integrity"]["issues"]:
        lines.append(f"- **{issue['level'].capitalize()}** `{issue['code']}`: {issue['message']}")
    budgets = view["budgets"]
    for scope in ("task", "step"):
        block = budgets.get(scope)
        if not block:
            continue
        shown = []
        for line in block["lines"]:
            if line["limit"] is None:
                shown.append(f"{line['unit']} {line['charged']} charged (not limited)")
            else:
                shown.append(f"{line['unit']} {line['charged']} of {line['limit']} charged"
                             + (f", {line['unknown_charges']} unknown" if line["unknown_charges"] else "")
                             + f" ({line['state']})")
        lines.append(f"- **Budget of the {scope}**: {'; '.join(shown)}")
    attempts = view["attempts"]
    if attempts["total"]:
        lines += ["", f"Attempts ({attempts['total']}, the last {attempts['listed']} listed; charges are conservative "
                      "where usage is unknown):", ""]
        for item in attempts["items"]:
            turns = item["usage"]["claude_turns"]
            used = ("turns n/a" if turns["availability"] == "not_applicable" else
                    f"turns {turns['value']}" if turns["availability"] == "observed" else "turns unknown")
            tokens = item["usage"]["tokens"]
            used += f", tokens {tokens['value']}" if tokens["availability"] == "observed" else ", tokens unknown"
            after = f" after {item['continuation']['after']}" if item["continuation"]["after"] else ""
            lines.append(f"- `{item['id']}` · iteration {item['iteration']} · {item['role']} · {item['provider']} · "
                         f"{item['lifecycle']} ({item['outcome'] or 'no outcome'}, process {item['process']}) · "
                         f"{item['continuation']['mode']}{after} · {used}"
                         + (" · from the history" if item["source"] == "history" else ""))
    progress = view["progress"]
    if progress["state"] != "not_applicable":
        streak = "unknown" if progress["streak"] is None else progress["streak"]
        lines += ["", f"- **Progress**: `{progress['state']}`; iterations in a row verified without progress: {streak} "
                      f"of {progress['threshold'] if progress['threshold'] is not None else 'no threshold'}"]
        if progress["latest_window"]:
            item = progress["latest_window"]
            lines.append(f"- **Latest window**: iteration {item['iteration']}, `{item['classification']}`, "
                         f"`{item['cause']}`")
        if progress["last_decision"]:
            item = progress["last_decision"]
            lines.append(f"- **Last adaptive decision**: `{item['course']}` (`{item['reason']}`)")
    return lines
