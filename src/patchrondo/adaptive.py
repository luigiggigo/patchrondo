"""Adaptive decision policy (Phase 2.5, Step 12): what the progress signals of a task allow, and when it pauses.

Progress signals (`progress.py`) say what a window established. This module
turns them into a course of the workflow, at two points only:

    a developer's call   after a recorded developer call that reached Claude's turn limit, whether one more
                         call of the same step may follow (`of_call`). The decision itself is
                         `execution.next_call`, which keeps every earlier rule first: the call must be one
                         that may be continued, the task must have opted in, nothing may be uncertain,
                         released or reconciled, and the budgets must admit it. Only then are the step's
                         calls read: files that a call changed are activity and let the step go on; calls
                         that left the files unchanged `execution.IDLE_CALLS` times in a row stop it, and so
                         does, once a continuation was made, a call whose effect on the files is unknown.
    an iteration's end   after a review that did not approve the code, before the next iteration starts, what
                         the iteration established on the files as they are (`summarize`) and whether the
                         task pauses (`decide`).

A window is one iteration: from its start, before its developer is called
(a `progress.Baseline`, kept in the task's state because a window outlives
the run that began it), to the end of its review. Windows of different
iterations are never compared with each other (`progress.assess` refuses
them): each is assessed on its own, and the windows of a task are counted
in order. Only a window that is eligible counts towards stagnation:

    eligible      its start is known and its ledger continues the one the start read; the files were
                  fingerprinted; every source could be read; no call's effects are unknown; no records
                  disagree; no check was inconclusive; a verification ran in it, and what it verified
                  applies to the files as they are at its end
    not counted   anything else, with the first reason (`Cause`): neither progress nor stagnation, and the
                  count stays as it was. A restart of the process or of the dashboard changes nothing
    progress      verified progress (`progress.Signal.VERIFIED_PROGRESS`, from records that count) starts the
                  count again, whatever else the window holds

A regression (`progress.Signal.REGRESSION`: a check or criterion that records
showed met on the files at the start, failed by a record on the files at the
end) pauses the task (`regression`). `no_progress_windows` eligible windows in
a row without verified progress pause it too (`no_progress`). Both pauses
happen once, between two iterations, with the next iteration saved in the
same write: a Resume starts it, and the count is kept. Nothing here is a
verdict, an approval, a failure of a criterion or a completion: the review,
the tests and the acceptance gate decide those, and nothing here reads or
changes them.

Pure: nothing here reads a file, starts anything or writes anything. The
record (`AdaptiveRecord`, under `state["adaptive"]`) is versioned and read
strictly: a record this version cannot read raises `InvalidRecord`, and the
caller keeps it as it was. A task without the key never had one, unless its
other saved records show that tracking had begun (`integrity`, Step 15A):
then the count is unknown, never zero, and the run pauses before any call.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum
import re

from . import acceptance, evidence, execution, findings as reviews, history, progress
from .continuation import Trust
from .progress import Change, Signal

VERSION = 1
KEY = "adaptive"
LIST_LIMIT = 10_000                           # entries of a list of IDs; more than the ledger holds (`evidence.MAX_RECORDS`)
WINDOW_LIMIT = execution.ITERATION_LIMIT      # one window per iteration
REFERENCE = re.compile(rf"(?:{evidence.RECORD_ID.pattern})|(?:{reviews.FINDING_ID.pattern})|"
                       rf"(?:{execution.ATTEMPT_ID.pattern})|(?:{acceptance.CRITERION_ID.pattern})")
HEAD = re.compile(r"[0-9a-f]{64}")            # the hash of a ledger record (`evidence.digest`)
WORD = re.compile(r"[a-z][a-z_]{0,31}")       # a phase, an owner


class InvalidRecord(ValueError):
    """An adaptive record this version cannot use. `newer` when a later schema wrote it. The saved value stays."""

    def __init__(self, message: str, *, newer: bool = False):
        super().__init__(message)
        self.newer = newer


class Course(StrEnum):
    """What the policy lets the workflow do. Distinct from `gate.Action`, which is the gate's alone."""
    CONTINUE_ALLOWED = "CONTINUE_ALLOWED"      # the work may go on, under every existing limit
    PAUSE_STAGNATION = "PAUSE_STAGNATION"      # enough lack of advancement, verified or observed (`Ruling.basis`)
    PAUSE_REGRESSION = "PAUSE_REGRESSION"      # records show a deterioration
    DEFER_UNVERIFIED = "DEFER_UNVERIFIED"      # progress cannot be established yet: the work goes on, nothing counted
    PAUSE_UNCERTAIN = "PAUSE_UNCERTAIN"        # what a further call needs to be judged is not known
    NO_ADAPTIVE_ACTION = "NO_ADAPTIVE_ACTION"  # the policy does not apply: the workflow decides as before


PAUSES = frozenset({Course.PAUSE_STAGNATION, Course.PAUSE_REGRESSION, Course.PAUSE_UNCERTAIN})


class Cause(StrEnum):
    """Why a window counted towards stagnation or not. Fixed codes; the first that applies is given."""
    VERIFIED_WINDOW = "verified_window"                    # eligible
    BASELINE_UNAVAILABLE = "baseline_unavailable"          # its start was not kept, or cannot be restored
    OBSERVATION_UNAVAILABLE = "observation_unavailable"    # its end could not be observed
    SNAPSHOT_UNKNOWN = "snapshot_unknown"                  # the files could not be fingerprinted
    LEDGER_DISCONTINUOUS = "ledger_discontinuous"          # the ledger is not the one the start read
    SOURCE_UNREADABLE = "source_unreadable"                # a source on record could not be used
    EFFECTS_UNKNOWN = "effects_unknown"                    # a call that may still run, was released or reconciled
    EVIDENCE_CONTRADICTED = "evidence_contradicted"        # records that count disagree on the same files
    NOT_CONCLUSIVE = "not_conclusive"                      # a check proved nothing either way
    VERIFICATION_NOT_RUN = "verification_not_run"          # no check, review or user's check in the window
    VERIFICATION_NOT_APPLICABLE = "verification_not_applicable"  # what was verified is not about the files now


# The unknown facts of an assessment that keep a window from counting, in the order their cause is given.
NOT_COUNTED = ((Change.SNAPSHOT_UNKNOWN, Cause.SNAPSHOT_UNKNOWN), (Change.LEDGER_DISCONTINUOUS, Cause.LEDGER_DISCONTINUOUS),
               (Change.SOURCE_UNREADABLE, Cause.SOURCE_UNREADABLE), (Change.ATTEMPT_EFFECTS_UNKNOWN, Cause.EFFECTS_UNKNOWN),
               (Change.ATTEMPTS_NOT_ON_RECORD, Cause.EFFECTS_UNKNOWN),
               (Change.CHECK_CONTRADICTED, Cause.EVIDENCE_CONTRADICTED),
               (Change.CHECK_NOT_CONCLUSIVE, Cause.NOT_CONCLUSIVE))
# Facts that only a record of the window applying to the files at its end gives (`progress._checks`, `_criteria`,
# `_findings`): with one of them, what the window verified is about the files as they are.
APPLIED = frozenset({Change.CRITERION_VERIFIED, Change.CHECK_FIXED, Change.CHECK_ESTABLISHED, Change.FINDING_RESOLVED,
                     Change.CHECK_REGRESSED, Change.CRITERION_REGRESSED, Change.CHECK_REPEATED,
                     Change.CHECK_REVERIFIED, Change.CHECK_FAILING})


class Reason(StrEnum):
    """Why a ruling has its course. Fixed codes."""
    NOT_ADAPTIVE = "not_adaptive"                    # the task did not opt in, or the call is not one the policy reads
    HARD_LIMIT = "hard_limit"                        # an earlier rule refused the call (`execution.Declined`)
    VERIFIED_PROGRESS = "verified_progress"
    BELOW_THRESHOLD = "below_threshold"              # an eligible window without progress, fewer than the threshold
    NO_PROGRESS_WINDOWS = "no_progress_windows"      # the threshold of eligible windows without progress was reached
    REGRESSION = "regression"
    WINDOW_NOT_COUNTED = "window_not_counted"        # the window is not eligible (`Cause`)
    FILES_CHANGED = "files_changed"                  # the developer's last call changed the files: activity
    FILES_UNCHANGED = "files_unchanged"              # it did not, fewer than `execution.IDLE_CALLS` times in a row
    FIRST_CALL_NOT_MEASURED = "first_call_not_measured"  # its effect is unknown; the first continuation is kept
    IDLE_CALLS = "idle_calls"                        # `execution.IDLE_CALLS` calls in a row, files unchanged
    FILES_NOT_MEASURED = "files_not_measured"        # after a continuation, a call whose effect is unknown


RECOMMENDATIONS = {
    Reason.NOT_ADAPTIVE: "The adaptive policy does not apply here; the workflow decides as before.",
    Reason.HARD_LIMIT: "An earlier rule refused the call; the adaptive policy was not asked.",
    Reason.VERIFIED_PROGRESS: "Records of the evidence ledger show progress on the files as they are; the workflow goes "
                              "on. This is not completion: only the acceptance gate completes a task.",
    Reason.BELOW_THRESHOLD: "This iteration was verified without verified progress; the workflow goes on.",
    Reason.NO_PROGRESS_WINDOWS: "No further iteration is started automatically: read the feedback and the findings, "
                                "then resume to start the next iteration, or change the task. This is no verdict on "
                                "the code and no result of a criterion.",
    Reason.REGRESSION: "Something records showed met on the files at the start of the iteration fails on the files "
                       "now, so no further iteration is started automatically: the records named show what failed. "
                       "Resume to start the next iteration, or change the task.",
    Reason.WINDOW_NOT_COUNTED: "What this iteration established could not be judged; it counts neither as progress nor "
                               "as stagnation, and the workflow goes on.",
    Reason.FILES_CHANGED: "The previous call changed the files: activity, not verified progress. Another call is "
                          "allowed within the step's budgets.",
    Reason.FILES_UNCHANGED: "The previous call left the files unchanged; another call is allowed, but calls that keep "
                            "leaving them unchanged stop the step.",
    Reason.FIRST_CALL_NOT_MEASURED: "The effect of the previous call on the files is not known; one continuation is "
                                    "allowed, and none after it without a measurement.",
    Reason.IDLE_CALLS: "Calls in a row reached the turn limit and left the files unchanged. No verification runs during "
                       "a step, so this is observed, not a verified lack of progress; no further call is started "
                       "automatically.",
    Reason.FILES_NOT_MEASURED: "The effect of the last call on the files could not be measured; no further call is "
                               "started automatically.",
}


# --- a window ------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Edge:
    """One end of a window: the files, the ledger and the attempts as they stood. IDs and digests only."""
    fingerprint: str | None
    ledger_records: int
    ledger_head: str
    attempts_made: int | None

    FIELDS = ("fingerprint", "ledger_records", "ledger_head", "attempts_made")

    @classmethod
    def of(cls, boundary: progress.Boundary) -> "Edge":
        return cls(boundary.fingerprint, boundary.ledger_records, boundary.ledger_head, boundary.attempts_made)

    def to_dict(self) -> dict:
        return {name: getattr(self, name) for name in self.FIELDS}

    @classmethod
    def from_dict(cls, raw, name: str) -> "Edge":
        raw = _fields(raw, name, cls.FIELDS)
        return cls(_pattern(raw["fingerprint"], execution.FINGERPRINT, f"{name} fingerprint", optional=True),
                   _count(raw["ledger_records"], f"{name} ledger records"),
                   _head(raw["ledger_head"], f"{name} ledger head"),
                   _count(raw["attempts_made"], f"{name} attempts", optional=True))


@dataclass(frozen=True)
class Window:
    """What one iteration established, as kept in the task's state: codes, IDs and counts, no agent text."""
    iteration: int
    start: Edge | None                 # None when no start of this iteration was kept
    end: Edge | None                   # None when the end could not be observed
    classification: str | None         # `progress.Signal`; None when the window could not be assessed
    progressed: bool                   # verified progress: the count starts again
    regressed: bool                    # a regression that records show
    cause: Cause                       # why it counted (`VERIFIED_WINDOW`) or not
    verification_ran: bool | None
    files_changed: bool | None
    progress: tuple[str, ...]          # what the verified progress rests on
    regression: tuple[str, ...]        # what the regression rests on
    findings_new: tuple[str, ...]
    findings_repeated: tuple[str, ...]
    unknown: tuple[str, ...]           # the unknown facts (`progress.Change`) of the window
    streak: int                        # eligible windows in a row without verified progress, this one included

    FIELDS = ("iteration", "start", "end", "classification", "progressed", "regressed", "cause", "verification_ran",
              "files_changed", "progress", "regression", "findings_new", "findings_repeated", "unknown", "streak")

    @property
    def eligible(self) -> bool:
        return self.cause is Cause.VERIFIED_WINDOW

    def to_dict(self) -> dict:
        raw = {name: getattr(self, name) for name in self.FIELDS}
        raw.update(start=None if self.start is None else self.start.to_dict(),
                   end=None if self.end is None else self.end.to_dict(), cause=str(self.cause),
                   **{name: list(getattr(self, name)) for name in ("progress", "regression", "findings_new",
                                                                   "findings_repeated", "unknown")})
        return raw

    @classmethod
    def from_dict(cls, raw, name: str = "window") -> "Window":
        raw = _fields(raw, name, cls.FIELDS)
        classification = raw["classification"]
        if classification is not None and (type(classification) is not str or classification not in set(Signal)):
            raise InvalidRecord(f"{name} has an unknown classification")
        window = cls(_iteration(raw["iteration"], f"{name} iteration"),
                     None if raw["start"] is None else Edge.from_dict(raw["start"], f"{name} start"),
                     None if raw["end"] is None else Edge.from_dict(raw["end"], f"{name} end"),
                     classification, _flag(raw["progressed"], f"{name} progressed"),
                     _flag(raw["regressed"], f"{name} regressed"), _enum(Cause, raw["cause"], f"{name} cause"),
                     _flag(raw["verification_ran"], f"{name} verification", optional=True),
                     _flag(raw["files_changed"], f"{name} files changed", optional=True),
                     _ids(raw["progress"], f"{name} progress"), _ids(raw["regression"], f"{name} regression"),
                     _ids(raw["findings_new"], f"{name} new findings", reviews.FINDING_ID),
                     _ids(raw["findings_repeated"], f"{name} repeated findings", reviews.FINDING_ID),
                     _codes(raw["unknown"], f"{name} unknown facts"), _count(raw["streak"], f"{name} streak"))
        assessed = classification is not None
        if assessed and (window.start is None or window.end is None):
            raise InvalidRecord(f"{name} was assessed without both of its ends")
        if not assessed and (window.progressed or window.regressed or window.cause not in (
                Cause.BASELINE_UNAVAILABLE, Cause.OBSERVATION_UNAVAILABLE)):
            raise InvalidRecord(f"{name} counts what was never assessed")
        if window.progressed != bool(window.progress) or window.regressed != bool(window.regression):
            raise InvalidRecord(f"{name} names no record for what it found, or records for what it did not find")
        return window

    def event(self) -> dict:
        """What the history says of the window: codes, counts, IDs and shortened fingerprints."""
        def edge(item: Edge | None) -> dict | None:
            if item is None:
                return None
            return {"fingerprint": item.fingerprint[:progress.SHORT] if item.fingerprint else None,
                    "ledger_records": item.ledger_records, "attempts_made": item.attempts_made}
        return {"window": {"start": edge(self.start), "end": edge(self.end), "classification": self.classification,
                           "cause": str(self.cause), "verified_progress": self.progressed,
                           "progress_records": list(self.progress), "regression": self.regressed,
                           "regression_records": list(self.regression), "verification_ran": self.verification_ran,
                           "files_changed": self.files_changed, "findings_new": list(self.findings_new),
                           "findings_repeated": list(self.findings_repeated), "unknown": list(self.unknown)}}


def _eligibility(found: progress.Assessment) -> Cause:
    unknown = {item.change for item in found.facts if item.trust is Trust.UNKNOWN or item.signal is Signal.UNKNOWN}
    for change, cause in NOT_COUNTED:
        if change in unknown:
            return cause
    if not found.verification_ran:
        return Cause.VERIFICATION_NOT_RUN
    applicable = set(found.applicable)
    if not any(item.change in APPLIED for item in found.facts) and not any(
            name in applicable for item in found.of(Change.REVIEW_RECORDED) for name in item.references):
        return Cause.VERIFICATION_NOT_APPLICABLE
    return Cause.VERIFIED_WINDOW


def _after(streak: int, progressed: bool, cause: Cause) -> int:
    """The count after a window: verified progress starts it again; an eligible window adds one; others keep it."""
    if progressed:
        return 0
    return streak + 1 if cause is Cause.VERIFIED_WINDOW else streak


def summarize(baseline: progress.Baseline | None, end: progress.Observation | None, iteration: int,
              streak: int = 0, calls: tuple[progress.AttemptFact, ...] = ()) -> Window:
    """What iteration `iteration` established, from the start that was kept and an observation of its end. Pure.

    `streak` is the count before this window; `calls` the calls of its
    developer's step, kept when they left the execution record. A start of
    another iteration is not this window's start; a start whose records the
    end no longer holds cannot be restored. Either way the window is not
    counted: no earlier progress is invented, and no lack of it either.
    """
    start = baseline if baseline is not None and baseline.boundary.iteration == iteration else None
    edge = None if start is None else Edge.of(start.boundary)

    def unassessed(cause: Cause) -> Window:
        return Window(iteration, edge, None if end is None else Edge.of(end.boundary), None, False, False, cause,
                      None, None, (), (), (), (), (), streak)

    if end is None:
        return unassessed(Cause.OBSERVATION_UNAVAILABLE)
    if end.boundary.iteration != iteration:
        raise ValueError("the end of a window is an observation of its own iteration")
    end = end.with_calls(calls)
    restored = None if start is None else start.restore(end)
    if restored is None:
        return unassessed(Cause.BASELINE_UNAVAILABLE)
    try:
        found = progress.assess(restored, end)
    except progress.WindowMismatch:
        return unassessed(Cause.BASELINE_UNAVAILABLE)
    progressed, regressed = found.has(Signal.VERIFIED_PROGRESS), found.has(Signal.REGRESSION)
    cause = _eligibility(found)

    def references(signal: Signal) -> tuple[str, ...]:
        found_signal = found.indication(signal)
        names = found_signal.references if found_signal else ()
        return tuple(names) if all(REFERENCE.fullmatch(name) for name in names) else ()

    def subjects(change: Change) -> tuple[str, ...]:
        return tuple(sorted({item.subject for item in found.of(change) if reviews.FINDING_ID.fullmatch(item.subject)}))

    shown = references(Signal.VERIFIED_PROGRESS) if progressed else ()
    hurt = references(Signal.REGRESSION) if regressed else ()
    if progressed != bool(shown) or regressed != bool(hurt):
        # Every fact of these two signals names the ledger records it rests on (`progress.SIGNAL_OF`). One that does
        # not is never used to decide: the window is not counted, and the count stays as it was.
        progressed = regressed = False
        shown, hurt, cause = (), (), Cause.SOURCE_UNREADABLE
    return Window(iteration, edge, Edge.of(end.boundary), str(found.classification), progressed, regressed, cause,
                  found.verification_ran, found.files_changed, shown, hurt,
                  subjects(Change.FINDING_NEW), subjects(Change.FINDING_REPEATED),
                  tuple(dict.fromkeys(str(item.change) for item in found.unknown)),
                  _after(streak, progressed, cause))


# --- the record ----------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class AdaptiveRecord:
    """The adaptive state of a task: the start of its current window, every window it recorded, in order, and the
    calls of the window's developer step, kept when they left the execution record (`kept`)."""
    task_id: str
    baseline: progress.Baseline | None
    windows: tuple[Window, ...] = ()
    calls: tuple[progress.AttemptFact, ...] = ()

    FIELDS = ("task_id", "baseline", "windows", "calls")

    def __post_init__(self):
        _pattern(self.task_id, execution.TASK_ID, "task ID")
        windows = tuple(self.windows)
        object.__setattr__(self, "windows", windows)
        if len(windows) > WINDOW_LIMIT or not all(isinstance(item, Window) for item in windows):
            raise InvalidRecord("an adaptive record holds windows")
        numbers = [item.iteration for item in windows]
        if numbers != sorted(set(numbers)):
            raise InvalidRecord("a task's windows are of different iterations, in order")
        streak = 0
        for item in windows:
            streak = _after(streak, item.progressed, item.cause)
            if item.streak != streak:
                raise InvalidRecord(f"the window of iteration {item.iteration} does not count as its windows do")
        if self.baseline is not None:
            if not isinstance(self.baseline, progress.Baseline) or self.baseline.boundary.task_id != self.task_id:
                raise InvalidRecord("the start of a window belongs to its own task")
            if numbers and self.baseline.boundary.iteration <= numbers[-1]:
                raise InvalidRecord("the current window starts after the windows recorded")
        calls = tuple(self.calls)
        object.__setattr__(self, "calls", calls)
        if calls and self.baseline is None:
            raise InvalidRecord("calls are kept for a window under way only")
        if not all(isinstance(item, progress.AttemptFact) for item in calls):
            raise InvalidRecord("an adaptive record keeps attempts as facts")
        numbers = [item.number for item in calls]
        if numbers != sorted(set(numbers)) or (calls and self.baseline.boundary.attempts_made is not None
                                               and numbers[0] <= self.baseline.boundary.attempts_made):
            raise InvalidRecord("the calls kept are calls of the window, in order")

    @classmethod
    def open(cls, task_id: str) -> "AdaptiveRecord":
        return cls(task_id, None)

    @property
    def streak(self) -> int:
        return self.windows[-1].streak if self.windows else 0

    def window(self, iteration: int) -> Window | None:
        return next((item for item in self.windows if item.iteration == iteration), None)

    def closing(self, end: progress.Observation | None, iteration: int) -> Window:
        """The window of `iteration` from what this record kept and an observation of its end (`summarize`)."""
        return summarize(self.baseline, end, iteration, self.streak, self.calls)

    def started(self, baseline: progress.Baseline) -> "AdaptiveRecord":
        """The record with the start of a window of a later iteration."""
        return replace(self, baseline=baseline, calls=())

    def kept(self, step: execution.StepExecution) -> "AdaptiveRecord":
        """The record with the calls of `step`, the developer's step of the window under way, before they leave the
        execution record with it. Unchanged when no window of that iteration is under way."""
        if self.baseline is None or self.baseline.boundary.iteration != step.iteration \
                or step.phase is not execution.Phase.DEVELOP:
            return self
        made = self.baseline.boundary.attempts_made
        facts = tuple(item for item in progress.attempt_facts(step) if made is None or item.number > made)
        return replace(self, calls=facts)

    def recorded(self, window: Window) -> "AdaptiveRecord":
        """The record with the window of an iteration not recorded yet; its start and its calls are used up."""
        if self.window(window.iteration) is not None:
            raise InvalidRecord(f"the window of iteration {window.iteration} was already recorded")
        if window.streak != _after(self.streak, window.progressed, window.cause):
            raise InvalidRecord("a window is counted from the windows before it")
        return replace(self, baseline=None, windows=self.windows + (window,), calls=())

    def to_dict(self) -> dict:
        return {"version": VERSION, "task_id": self.task_id,
                "baseline": None if self.baseline is None else _baseline_dict(self.baseline),
                "windows": [item.to_dict() for item in self.windows],
                "calls": [{"id": item.id, "number": item.number, "phase": item.phase, "outcome": item.outcome,
                           "failure_kind": item.failure_kind, "termination": item.termination, "ended": item.ended,
                           "uncertain": item.uncertain, "draft": item.draft, "workspace_before": item.workspace_before,
                           "workspace_after": item.workspace_after} for item in self.calls]}

    @classmethod
    def from_dict(cls, raw, name: str = "adaptive record") -> "AdaptiveRecord":
        if isinstance(raw, dict) and type(raw.get("version")) is int and raw["version"] > VERSION:
            raise InvalidRecord(f"{name} was written by a newer version (schema {raw['version']}); this version reads "
                                f"{VERSION}", newer=True)
        raw = _fields(raw, name, ("version",) + cls.FIELDS)
        if type(raw["version"]) is not int or raw["version"] != VERSION:
            raise InvalidRecord(f"{name} is not of schema version {VERSION}")
        windows = _list(raw["windows"], f"{name} windows", WINDOW_LIMIT)
        calls = tuple(_call(item, f"{name} call") for item in _list(raw["calls"], f"{name} calls",
                                                                     execution.ORDINAL_LIMIT))
        return cls(raw["task_id"], None if raw["baseline"] is None else _baseline(raw["baseline"], f"{name} baseline"),
                   tuple(Window.from_dict(item, f"{name} window") for item in windows), calls)


def load(state) -> AdaptiveRecord | None:
    """The adaptive record of a task's state; None for a task without one. Raises InvalidRecord, changing nothing.

    Only a state without the key has none. A record of another task, of
    another schema, or of a shape this version does not save is refused.
    """
    if not isinstance(state, dict):
        raise InvalidRecord("a task state is a JSON object")
    if KEY not in state:
        return None
    record = AdaptiveRecord.from_dict(state[KEY])
    if record.task_id != state.get("id"):
        raise InvalidRecord("the adaptive record belongs to another task")
    return record


def threshold_of(record: execution.ExecutionRecord | None) -> int | None:
    """`no_progress_windows` of a task bound to an adaptive policy; None when the policy does not apply to it.

    Only a policy the task is bound to (schema 2) is read, as it was bound,
    whatever the project says now. A task without a record, or bound to a
    policy without `adaptive`, decides as before.
    """
    if record is None or record.policy is None:
        return None
    settings = execution.ExecutionSettings.parse(record.policy)  # valid: `bound_policy` checked it
    return settings.no_progress_windows if settings.adaptive else None


# --- integrity against the task's other records (Phase 2.5, Step 15A) ----------------------------------------------
#
# The adaptive record is the one authority on the count. Losing it, or an older copy of it, must never start the count
# again from zero, nor let a task bound to an adaptive policy escape it. The task's other saved records cannot rebuild
# a count (they hold no complete window), but they can show that one existed: those written in the same checkpoint as
# the record. They are read only to refuse, never to count or to allow anything:
#
#     progress_window       saved with each window the record holds (`core._end_window`): same iteration, same count,
#                           cause, progress, regression and classification
#     development_started   since Step 15A, says whether the window's start was taken there (`WINDOW_MARK`); saved
#                           with the record that holds that start (`core._start_window`)
#     the pause             `no_progress` and `regression` pauses come only from windows (`last_error`, `task_paused`)
#     the execution record  the policy the task is bound to: an adaptive record exists only under an adaptive policy
#
# The absence of a record is legitimate before tracking began: a task bound to an adaptive policy has none until its
# first window starts (or, bound at a review step, until that review's window ends). The absence of history events is
# never taken for proof that none were written: a history that cannot be read leaves a bound task without its record
# in doubt. What cannot be detected from these records: the whole `state.json` put back as an older copy of itself, all
# its records together, and a history cut back together with the record it describes.

WINDOW_MARK = "adaptive_window"   # the detail of `development_started` that says what became of the window's start


class Start(StrEnum):
    """What became of the start of an iteration's window when its developer step began (`WINDOW_MARK`)."""
    STARTED = "started"           # taken now and kept in the record
    KEPT = "kept"                 # taken by an earlier run of this iteration and kept; a Resume never moves it
    UNAVAILABLE = "unavailable"   # could not be observed: the record was kept without it, and the window is not counted


KEPT_STARTS = frozenset({Start.STARTED, Start.KEPT})
HALTS = frozenset({"no_progress", "regression"})  # pauses only a recorded window gives (`core.ProgressHalted`)


class Problem(StrEnum):
    """Why a task's adaptive record cannot be relied on. Fixed codes; the execution report shows them as they are."""
    RECORD_UNREADABLE = "ADAPTIVE_RECORD_UNREADABLE"        # this version cannot read it (`InvalidRecord`)
    STATE_MISSING = "ADAPTIVE_STATE_MISSING"                # none, while the task's records show tracking had begun
    POLICY_MISMATCH = "ADAPTIVE_POLICY_MISMATCH"            # one, while the task is not bound to an adaptive policy
    ITERATION_MISMATCH = "ADAPTIVE_ITERATION_MISMATCH"      # a window of an iteration not ended, a start of another one
    WINDOW_DUPLICATED = "ADAPTIVE_WINDOW_DUPLICATED"        # the history records one iteration's window twice
    WINDOWS_MISSING = "ADAPTIVE_WINDOWS_MISSING"            # windows the history recorded are not in it
    WINDOWS_CONTRADICTED = "ADAPTIVE_WINDOWS_CONTRADICTED"  # windows that differ from the history, or it never recorded
    START_INCONSISTENT = "ADAPTIVE_START_INCONSISTENT"      # the history says a start was kept; it is not, or not this one


UNREADABLE = "adaptive_unreadable"     # the pauses (`last_error.kind`) of each problem
MISSING = "adaptive_state_missing"
INCONSISTENT = "adaptive_inconsistent"
PAUSE_OF = {problem: UNREADABLE if problem is Problem.RECORD_UNREADABLE else MISSING
            if problem is Problem.STATE_MISSING else INCONSISTENT for problem in Problem}
PAUSE_KINDS = frozenset(PAUSE_OF.values())

# What each problem is, in words for people; the engine and the report add what follows from it.
PROBLEM_WORDS = {
    Problem.RECORD_UNREADABLE: "The saved adaptive record cannot be read by this version; it is kept as it is and no count "
                               "of iterations without progress can be shown.",
    Problem.STATE_MISSING: "The task's adaptive record is missing, while its records show that progress tracking had "
                           "begun (or, its history being unreadable, cannot show that it had not): the count of "
                           "iterations without verified progress is unknown, not zero, and it is never started again "
                           "from zero.",
    Problem.POLICY_MISMATCH: "The task has an adaptive record, but its execution record is missing or not bound to an "
                             "adaptive policy, which never happens to records PatchRondo saved.",
    Problem.ITERATION_MISMATCH: "The adaptive record holds a window of an iteration the task has not ended, or the start of "
                                "another iteration than the task's current one.",
    Problem.WINDOW_DUPLICATED: "The history records the progress window of one iteration more than once, while a window is "
                               "recorded once.",
    Problem.WINDOWS_MISSING: "The history records progress windows that the adaptive record does not hold: the record may "
                             "have been replaced by an older copy, so its count is not trusted.",
    Problem.WINDOWS_CONTRADICTED: "The adaptive record holds windows that differ from what the history recorded for them, "
                                  "or that the history never recorded, so its count is not trusted.",
    Problem.START_INCONSISTENT: "The history says the start of the current iteration's window was kept, but the adaptive "
                                "record does not hold it, or holds one that names an event the history does not have.",
}

# What showed the problem: fixed codes, kept with the pause (`Integrity.brief`).
EVIDENCE = frozenset({"progress_window_events", "window_start_events", "adaptive_pause", "history_unreadable",
                      "execution_record_missing", "policy_not_adaptive", "window_after_current", "start_of_another",
                      "window_not_in_history", "window_differs", "start_missing", "start_reference_missing"})


@dataclass(frozen=True)
class Integrity:
    """A problem of a task's adaptive record against its other records. Codes, iterations and fixed words only."""
    problem: Problem
    iterations: tuple[int, ...] = ()
    evidence: tuple[str, ...] = ()
    reason: str | None = None          # what the strict reading said, for a record that cannot be read

    @property
    def kind(self) -> str:
        return PAUSE_OF[self.problem]

    @property
    def words(self) -> str:
        return PROBLEM_WORDS[self.problem]

    def brief(self) -> dict:
        """What a pause and its event keep: the code, the iterations concerned and what showed it."""
        return {"code": str(self.problem), "iterations": list(self.iterations[:LIST_ITERATIONS]),
                "evidence": list(self.evidence)}


LIST_ITERATIONS = 100


def _same(saved, value) -> bool:
    return type(saved) is type(value) and saved == value


def _agrees(item: Window, entry: dict) -> bool:
    """Whether a recorded window says what its `progress_window` event said of it; a field the event lacks is not compared."""
    said = entry.get("window") if isinstance(entry.get("window"), dict) else {}
    pairs = ((entry, "streak", item.streak), (said, "cause", str(item.cause)), (said, "verified_progress", item.progressed),
             (said, "regression", item.regressed), (said, "classification", item.classification))
    return all(name not in source or _same(source[name], value) for source, name, value in pairs)


def integrity(state, record: execution.ExecutionRecord | None, *, policy_known: bool = True) -> Integrity | None:
    """What keeps the adaptive record of a task from being relied on, if anything. Pure; reads `state` only.

    `record` is the task's execution record (None without one);
    `policy_known` False when it could not be read, so that the policy is not
    judged (the run pauses for that record first). None when the record can
    be relied on, or when the task has none and nothing shows it had one.
    Never a count: whatever is found, the caller keeps every record as it is.
    """
    try:
        kept = load(state)
    except InvalidRecord as exc:
        return Integrity(Problem.RECORD_UNREADABLE, reason=str(exc))
    task = state.get("id")
    current = state["iteration"] if type(state.get("iteration")) is int else None
    history = state.get("history")
    readable = isinstance(history, list)
    events = [entry for entry in history if isinstance(entry, dict) and entry.get("task_id") in (None, task)] \
        if readable else []
    windows_told = [entry for entry in events if entry.get("event") == "progress_window"]
    told = [entry["iteration"] for entry in windows_told if type(entry.get("iteration")) is int]
    starts: dict[int, set[str]] = {}
    for entry in events:
        if entry.get("event") == "development_started" and type(entry.get("iteration")) is int \
                and type(entry.get(WINDOW_MARK)) is str and entry[WINDOW_MARK] in set(Start):
            starts.setdefault(entry["iteration"], set()).add(entry[WINDOW_MARK])
    error = state.get("last_error") if isinstance(state.get("last_error"), dict) else {}
    halted = error.get("kind") in HALTS or any(entry.get("event") == "task_paused" and entry.get("reason") in HALTS
                                               for entry in events)

    if kept is None:
        bound = policy_known and threshold_of(record) is not None
        shown = tuple(name for name, found in (("progress_window_events", bool(windows_told)),
                                               ("window_start_events", bool(starts)), ("adaptive_pause", halted),
                                               ("history_unreadable", not readable and bound)) if found)
        if not shown:
            return None  # before tracking began, or never adaptive: nothing to conceal
        return Integrity(Problem.STATE_MISSING, tuple(sorted(set(told) | set(starts))), shown)

    if policy_known and threshold_of(record) is None:
        return Integrity(Problem.POLICY_MISMATCH,
                         evidence=("execution_record_missing" if record is None else "policy_not_adaptive",))
    recorded = [item.iteration for item in kept.windows]
    start = kept.baseline.boundary.iteration if kept.baseline is not None else None
    if current is not None:
        # A window is recorded in the write that starts the next iteration; a start is kept for the current one only.
        ahead = sorted(number for number in recorded if number >= current)
        other = start is not None and start != current
        if ahead or other:
            return Integrity(Problem.ITERATION_MISMATCH, tuple(sorted(set(ahead) | ({start} if other else set()))),
                             tuple(name for name, found in (("window_after_current", bool(ahead)),
                                                            ("start_of_another", other)) if found))
    if not readable:
        return None  # nothing to compare with; the record, read strictly, stays the authority
    twice = sorted({number for number in told if told.count(number) > 1})
    if twice:
        return Integrity(Problem.WINDOW_DUPLICATED, tuple(twice), ("progress_window_events",))
    # Every iteration whose start was taken and that ended has its window: it was recorded with the next iteration.
    expected = set(told) | {number for number in starts if current is None or number < current}
    missing = sorted(expected - set(recorded))
    if missing:
        return Integrity(Problem.WINDOWS_MISSING, tuple(missing),
                         tuple(name for name, found in (("progress_window_events", bool(set(missing) & set(told))),
                                                        ("window_start_events", bool(set(missing) - set(told)))) if found))
    unrecorded = sorted(set(recorded) - set(told))
    said = {entry["iteration"]: entry for entry in windows_told if type(entry.get("iteration")) is int}
    differing = [number for number in recorded if number in said and not _agrees(kept.window(number), said[number])]
    if unrecorded or differing:
        return Integrity(Problem.WINDOWS_CONTRADICTED, tuple(sorted(set(unrecorded) | set(differing))),
                         tuple(name for name, found in (("window_not_in_history", bool(unrecorded)),
                                                        ("window_differs", bool(differing))) if found))
    if current is not None and starts.get(current, set()) & KEPT_STARTS and start is None:
        return Integrity(Problem.START_INCONSISTENT, (current,), ("start_missing",))
    if kept.baseline is not None and kept.baseline.last_event is not None \
            and kept.baseline.last_event not in {entry.get("id") for entry in history if isinstance(entry, dict)}:
        return Integrity(Problem.START_INCONSISTENT, (start,), ("start_reference_missing",))
    return None


# --- rulings -------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Ruling:
    """A decision of the policy, with what it rests on. Plain data; it changes nothing by itself."""
    course: Course
    reason: Reason
    task_id: str
    iteration: int
    progress: Signal                       # the state of progress it rests on
    basis: Trust                           # how far that can be trusted
    threshold: int | None = None           # `no_progress_windows`, or `execution.IDLE_CALLS` for calls
    streak: int | None = None              # eligible windows in a row without verified progress
    idle: int | None = None                # calls in a row that left the files unchanged
    cause: Cause | None = None             # of the window it rests on
    windows: tuple[int, ...] = ()          # the iterations of the count
    references: tuple[str, ...] = ()       # records, findings, attempts
    repeated_findings: tuple[str, ...] = ()  # reported in every window of the count, and again in a later one
    limits: tuple[dict, ...] = ()          # what each limited budget line has left

    @property
    def pauses(self) -> bool:
        return self.course in PAUSES

    @property
    def recommendation(self) -> str:
        return RECOMMENDATIONS[self.reason]

    def brief(self, *, limits: bool = True) -> dict:
        """Codes, counts and IDs: what the history and a pause keep. No fingerprint, path, session or agent text.

        `limits` False leaves out what the budgets have left, for an event
        that already says it (`remaining` of the continuation events).
        """
        found = {"course": str(self.course), "reason": str(self.reason), "progress": str(self.progress),
                 "basis": str(self.basis)}
        for name in ("threshold", "streak", "idle"):
            if getattr(self, name) is not None:
                found[name] = getattr(self, name)
        if self.cause is not None:
            found["cause"] = str(self.cause)
        for name in ("windows", "references", "repeated_findings") + (("limits",) if limits else ()):
            if getattr(self, name):
                found[name] = list(getattr(self, name))
        return found


def _limits(record: execution.ExecutionRecord | None) -> tuple[dict, ...]:
    if record is None:
        return ()
    return tuple({"scope": "task", "unit": str(line.unit), "limit": line.limit, "used": line.used,
                  "unknown": line.unknown, "remaining": line.remaining}
                 for line in record.budget.lines if line.limit is not None)


def decide(record: AdaptiveRecord, threshold: int, iteration: int, *,
           execution_record: execution.ExecutionRecord | None = None) -> Ruling:
    """The course after the window of `iteration`, the last one `record` holds. Pure and deterministic.

    In this order: a regression pauses (`PAUSE_REGRESSION`); verified
    progress lets the workflow go on (`CONTINUE_ALLOWED`); a window that is
    not eligible changes nothing (`DEFER_UNVERIFIED`); `threshold` eligible
    windows in a row without verified progress pause (`PAUSE_STAGNATION`);
    fewer let it go on (`CONTINUE_ALLOWED`).
    """
    window = record.window(iteration)
    if window is None or record.windows[-1] is not window:
        raise ValueError("a decision follows the window just recorded")
    count = []
    for item in reversed(record.windows):
        if item.progressed:
            break
        if item.eligible:
            count.append(item)
    count.reverse()
    # Findings reported in every window of the count, new in its first one or reported again: the same problems.
    sets = [set(item.findings_new) | set(item.findings_repeated) for item in count]
    repeated = tuple(sorted(set.intersection(*sets) & {name for item in count for name in item.findings_repeated})) \
        if len(sets) > 1 else ()
    common = dict(task_id=record.task_id, iteration=iteration, threshold=threshold, streak=window.streak,
                  cause=window.cause, windows=tuple(item.iteration for item in count), limits=_limits(execution_record))
    if window.regressed:
        return Ruling(Course.PAUSE_REGRESSION, Reason.REGRESSION, progress=Signal.REGRESSION, basis=Trust.VERIFIED,
                      references=window.regression, **common)
    if window.progressed:
        return Ruling(Course.CONTINUE_ALLOWED, Reason.VERIFIED_PROGRESS, progress=Signal.VERIFIED_PROGRESS,
                      basis=Trust.VERIFIED, references=window.progress, **common)
    if not window.eligible:
        return Ruling(Course.DEFER_UNVERIFIED, Reason.WINDOW_NOT_COUNTED, progress=Signal.UNKNOWN, basis=Trust.UNKNOWN,
                      **common)
    if window.streak >= threshold:
        return Ruling(Course.PAUSE_STAGNATION, Reason.NO_PROGRESS_WINDOWS, progress=Signal.NO_VERIFIED_PROGRESS,
                      basis=Trust.VERIFIED, repeated_findings=repeated, **common)
    return Ruling(Course.CONTINUE_ALLOWED, Reason.BELOW_THRESHOLD, progress=Signal.NO_VERIFIED_PROGRESS,
                  basis=Trust.VERIFIED, repeated_findings=repeated, **common)


# What `execution.next_call` declined for the adaptive rule of a developer's calls; every other reason is a hard limit.
ADAPTIVE_DECLINED = {execution.Declined.IDLE_CALLS: (Course.PAUSE_STAGNATION, Reason.IDLE_CALLS),
                     execution.Declined.FILES_NOT_MEASURED: (Course.PAUSE_UNCERTAIN, Reason.FILES_NOT_MEASURED)}


def of_call(decided: execution.NextCall, record: execution.ExecutionRecord, task_id: str,
            iteration: int) -> Ruling | None:
    """The ruling behind `execution.next_call`'s decision on a developer's call; None where the policy is not asked.

    Pure. A reviewer's call, a call that is not one a continuation may
    follow and a task that did not opt in get None, so that nothing changes
    in what they record. A call refused by an earlier rule (a budget, a
    released call, …) is `NO_ADAPTIVE_ACTION` with `HARD_LIMIT`.
    """
    step = record.step
    if step is None or step.phase is not execution.Phase.DEVELOP or not decided.considered:
        return None
    activity = execution.call_activity(step)
    idle = execution.idle_calls(step)
    last = activity[-1] if activity else execution.Activity.NOT_MEASURED
    references = (decided.trigger,) if decided.trigger else ()
    common = dict(task_id=task_id, iteration=iteration, threshold=execution.IDLE_CALLS, idle=idle,
                  references=references, limits=tuple(decided.remaining(record)))
    if decided.declined in ADAPTIVE_DECLINED:
        course, reason = ADAPTIVE_DECLINED[decided.declined]
        unknown = reason is Reason.FILES_NOT_MEASURED
        return Ruling(course, reason, progress=Signal.UNKNOWN if unknown else Signal.NO_VERIFIED_PROGRESS,
                      basis=Trust.UNKNOWN if unknown else Trust.OBSERVED, **common)
    if not decided.allowed:
        return Ruling(Course.NO_ADAPTIVE_ACTION, Reason.HARD_LIMIT, progress=Signal.UNKNOWN, basis=Trust.UNKNOWN,
                      **common)
    if last is execution.Activity.CHANGED:
        return Ruling(Course.CONTINUE_ALLOWED, Reason.FILES_CHANGED, progress=Signal.OBSERVED_ACTIVITY,
                      basis=Trust.OBSERVED, **common)
    if last is execution.Activity.UNCHANGED:
        return Ruling(Course.CONTINUE_ALLOWED, Reason.FILES_UNCHANGED, progress=Signal.NO_VERIFIED_PROGRESS,
                      basis=Trust.OBSERVED, **common)
    return Ruling(Course.DEFER_UNVERIFIED, Reason.FIRST_CALL_NOT_MEASURED, progress=Signal.UNKNOWN,
                  basis=Trust.UNKNOWN, **common)


# --- strict reading ------------------------------------------------------------------------------------------------

def _fields(raw, name: str, fields: tuple[str, ...]) -> dict:
    if not isinstance(raw, dict):
        raise InvalidRecord(f"{name} is not a record")
    missing, unexpected = sorted(set(fields) - set(raw)), sorted(map(str, set(raw) - set(fields)))
    if missing or unexpected:
        raise InvalidRecord(f"{name} does not have the fields of schema {VERSION} "
                            f"(missing: {', '.join(missing) or 'none'}; unexpected: {', '.join(unexpected)[:200] or 'none'})")
    return raw


def _list(value, name: str, limit: int = LIST_LIMIT) -> list:
    if not isinstance(value, list) or len(value) > limit:
        raise InvalidRecord(f"{name} must be a list of at most {limit} entries")
    return value


def _flag(value, name: str, optional: bool = False) -> bool | None:
    if value is None and optional:
        return None
    if type(value) is not bool:
        raise InvalidRecord(f"{name} must be true or false")
    return value


def _count(value, name: str, optional: bool = False) -> int | None:
    if value is None and optional:
        return None
    if type(value) is not int or not 0 <= value <= execution.COUNT_LIMIT:
        raise InvalidRecord(f"{name} must be a whole number from 0")
    return value


def _iteration(value, name: str) -> int:
    if type(value) is not int or not 1 <= value <= execution.ITERATION_LIMIT:
        raise InvalidRecord(f"{name} must be an iteration from 1 to {execution.ITERATION_LIMIT}")
    return value


def _pattern(value, pattern: re.Pattern, name: str, optional: bool = False) -> str | None:
    if value is None and optional:
        return None
    if type(value) is not str or not pattern.fullmatch(value):
        raise InvalidRecord(f"{name} is not of the expected form")
    return value


def _head(value, name: str) -> str:
    if value == "":
        return value
    return _pattern(value, HEAD, name)


def _enum(kind, value, name: str):
    if type(value) is not str or value not in set(kind):
        raise InvalidRecord(f"{name} is unknown")
    return kind(value)


def _ids(value, name: str, pattern: re.Pattern = REFERENCE) -> tuple[str, ...]:
    items = tuple(_pattern(item, pattern, f"an entry of {name}") for item in _list(value, name))
    if len(set(items)) != len(items):
        raise InvalidRecord(f"{name} names an entry twice")
    return items


def _codes(value, name: str) -> tuple[str, ...]:
    return tuple(str(_enum(Change, item, f"an entry of {name}")) for item in _list(value, name))


BASELINE_FIELDS = ("task_id", "iteration", "phase", "fingerprint", "attempts_made", "last_attempt", "ledger_records",
                   "ledger_head", "sources", "trusted", "applied", "criteria", "findings", "settled", "last_event")


CALL_FIELDS = ("id", "number", "phase", "outcome", "failure_kind", "termination", "ended", "uncertain", "draft",
               "workspace_before", "workspace_after")


def _call(raw, name: str) -> progress.AttemptFact:
    raw = _fields(raw, name, CALL_FIELDS)
    identifier = _pattern(raw["id"], execution.ATTEMPT_ID, f"{name} ID")
    if raw["number"] != execution.attempt_number(identifier):
        raise InvalidRecord(f"{name} is numbered as another attempt")
    phase = str(_enum(execution.Phase, raw["phase"], f"{name} phase"))
    ended = _flag(raw["ended"], f"{name} ended")
    outcome = None if raw["outcome"] is None else str(_enum(execution.AttemptOutcome, raw["outcome"], f"{name} outcome"))
    termination = None if raw["termination"] is None else str(_enum(execution.Termination, raw["termination"],
                                                                     f"{name} termination"))
    if ended != (outcome is not None):
        raise InvalidRecord(f"{name} has an outcome exactly when it ended")
    return progress.AttemptFact(identifier, raw["number"], phase, outcome,
                                _pattern(raw["failure_kind"], execution.FAILURE_KIND, f"{name} failure kind", optional=True),
                                termination, ended, _flag(raw["uncertain"], f"{name} uncertain"),
                                _flag(raw["draft"], f"{name} draft"),
                                _pattern(raw["workspace_before"], execution.FINGERPRINT, f"{name} files before", optional=True),
                                _pattern(raw["workspace_after"], execution.FINGERPRINT, f"{name} files after", optional=True))


def _baseline_dict(item: progress.Baseline) -> dict:
    boundary = item.boundary
    return {"task_id": boundary.task_id, "iteration": boundary.iteration, "phase": boundary.phase,
            "fingerprint": boundary.fingerprint, "attempts_made": boundary.attempts_made,
            "last_attempt": boundary.last_attempt, "ledger_records": boundary.ledger_records,
            "ledger_head": boundary.ledger_head,
            "sources": {str(state.source): str(state.presence) for state in item.sources},
            "trusted": item.trusted, "applied": list(item.applied),
            "criteria": None if item.criteria is None else [
                {"id": entry.id, "required": entry.required, "status": entry.status, "evidence": list(entry.evidence)}
                for entry in item.criteria],
            "findings": None if item.findings is None else [
                {"id": entry.id, "status": entry.status, "owner": entry.owner, "blocking": entry.blocking,
                 "reported_in": list(entry.reported_in), "resting_on": list(entry.resting_on)}
                for entry in item.findings],
            "settled": None if item.settled is None else list(item.settled), "last_event": item.last_event}


def _baseline(raw, name: str) -> progress.Baseline:
    raw = _fields(raw, name, BASELINE_FIELDS)
    sources = raw["sources"]
    if not isinstance(sources, dict) or not set(sources) <= set(progress.Source):
        raise InvalidRecord(f"{name} names an unknown source")
    states = tuple(progress.SourceState(source, _enum(progress.Presence, sources[str(source)], f"{name} source"))
                   for source in progress.Source if str(source) in sources)
    phase = raw["phase"]
    if type(phase) is not str or not WORD.fullmatch(phase):
        raise InvalidRecord(f"{name} phase is not of the expected form")
    boundary = progress.Boundary(
        _pattern(raw["task_id"], execution.TASK_ID, f"{name} task ID"), _iteration(raw["iteration"], f"{name} iteration"),
        phase, _pattern(raw["fingerprint"], execution.FINGERPRINT, f"{name} fingerprint", optional=True),
        _count(raw["attempts_made"], f"{name} attempts", optional=True),
        _pattern(raw["last_attempt"], execution.ATTEMPT_ID, f"{name} last attempt", optional=True),
        _count(raw["ledger_records"], f"{name} ledger records"), _head(raw["ledger_head"], f"{name} ledger head"))
    trusted = _count(raw["trusted"], f"{name} trusted records")
    if trusted > boundary.ledger_records:
        raise InvalidRecord(f"{name} trusts more records than it read")
    criteria = None
    if raw["criteria"] is not None:
        criteria = []
        for entry in _list(raw["criteria"], f"{name} criteria", 1000):
            entry = _fields(entry, f"{name} criterion", ("id", "required", "status", "evidence"))
            criteria.append(progress.CriterionFact(
                _pattern(entry["id"], acceptance.CRITERION_ID, f"{name} criterion ID"),
                _flag(entry["required"], f"{name} criterion required"),
                str(_enum(acceptance.Status, entry["status"], f"{name} criterion status")),
                _ids(entry["evidence"], f"{name} criterion evidence", evidence.RECORD_ID)))
        criteria = tuple(criteria)
    found = None
    if raw["findings"] is not None:
        found = []
        for entry in _list(raw["findings"], f"{name} findings", LIST_LIMIT):
            entry = _fields(entry, f"{name} finding", ("id", "status", "owner", "blocking", "reported_in", "resting_on"))
            owner = entry["owner"]
            if type(owner) is not str or not WORD.fullmatch(owner):
                raise InvalidRecord(f"{name} finding owner is not of the expected form")
            found.append(progress.FindingFact(
                _pattern(entry["id"], reviews.FINDING_ID, f"{name} finding ID"),
                str(_enum(reviews.Status, entry["status"], f"{name} finding status")), owner,
                _flag(entry["blocking"], f"{name} finding blocking"),
                _ids(entry["reported_in"], f"{name} finding reports", evidence.RECORD_ID),
                _ids(entry["resting_on"], f"{name} finding records", evidence.RECORD_ID)))
        found = tuple(found)
    settled = None if raw["settled"] is None else _ids(raw["settled"], f"{name} settled attempts", execution.ATTEMPT_ID)
    return progress.Baseline(boundary, states, trusted, _ids(raw["applied"], f"{name} applied records", evidence.RECORD_ID),
                             criteria, found, settled,
                             _pattern(raw["last_event"], history.EVENT_ID, f"{name} last event", optional=True))
