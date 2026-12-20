"""The runs of a task, read back from its workflow history: who was called, with what, how it ended and what it used.

Added December 20, 2026 (Phase 3, Steps 03-04). The history already holds
every event (`history.py`); this module puts them back into runs, steps and
calls, so that a run can be explained, compared and measured without reading
the events one by one.

It is a view. It reads the state it is given and nothing else: no file, no
ledger, no clock. The engine never imports it, nothing here verifies a
criterion, and no number here limits or admits a call: budgets are the
execution record's (`execution.py`) and proof is the evidence ledger's.

What is not known stays unknown. A measure has a `value` (the sum of what was
reported, None when nothing was), how many calls reported it (`known`) and how
many did not (`unknown`): a sum with unknown calls in it is a lower bound, and
an unreported cost is never a cost of zero. Turns are a limit of Claude's CLI:
a Codex call has none, which is `not_applicable` and not unknown. `cost_usd`
is the estimate a CLI computes for a call (`providers.COST_BASIS`), never a
bill.

A call is recorded before its process exists, so that a crash cannot hide it.
It counts among the `calls` made once something says that its process ran: its
end, or a later run that found it gone. Until then it is `uncertain`, counted
apart, and every sum beside it is a lower bound too.

Events since December 20, 2026 name their run (`run_id`). Older ones are put
in runs by their place, from one `run_started` to the next, and such a run is
not `identified`. What the user did between two runs belongs to none.

What does not hold together is reported in `problems`, never repaired: an
entry that is not an event, an event of another task or of a newer version,
an ID given twice (the second one is not counted, so nothing is added up
twice), IDs out of order, a call whose end names no start, a run without an
end. `view` never raises for what a history contains.
"""
from __future__ import annotations

from datetime import datetime

from . import history
from .history import COUNT_LIMIT

VERSION = 1
PROBLEMS = 100  # problems described one by one; `problem_count` is their whole number

STARTS = {"development_started": "developer", "review_started": "reviewer", "test_draft_started": "test_author"}
COMPLETED = {"development_completed": "developer", "review_completed": "reviewer", "test_draft_completed": "test_author"}
OPENS = ("run_started", "test_draft_started")  # what a run starts with
ENDS = ("task_completed", "task_blocked", "task_paused", "test_draft_completed", "test_draft_failed")
# What a request of the user records between runs: it belongs to none, whatever comes before it.
REQUESTS = ("evidence_recorded", "authorization_decided", "attempt_released", "agent_settings_refreshed")
MEASURES = ("turns", "tokens", "cost_usd", "elapsed_seconds")


def _text(value) -> str | None:
    return value if isinstance(value, str) and value else None


def _count(value) -> int | None:
    return value if type(value) is int and 0 <= value <= COUNT_LIMIT else None


def _names(value) -> list[str]:
    return [name for name in value if isinstance(name, str)] if isinstance(value, list) else []


def _amount(name: str, value):
    """A measure as an event reports it; None for anything that is not one.

    A cost or a token count of zero is not a report: it is what a CLI writes
    when it has none (`providers._claude_usage`, `streams.CodexStream`).
    """
    if name == "cost_usd":  # compared before it is converted: a float cannot hold every whole number
        return float(value) if type(value) in (int, float) and 0 < value <= COUNT_LIMIT else None
    return None if name == "tokens" and value == 0 else _count(value)


def _seconds(start, end) -> int | None:
    try:
        passed = (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()
    except (TypeError, ValueError):
        return None
    return int(passed) if passed >= 0 else None


def _call(told: dict, provider: str | None, attempt: str | None = None) -> dict:
    """One call of an agent: what `told`, an event's details, says of it.

    `started` is True when a process ran, False when none did and None while
    nothing says: only the end of a recorded call tells (`termination`).
    """
    usage = told.get("usage") if isinstance(told.get("usage"), dict) else {}
    kinds = {key: value for key, value in usage.items() if _count(value) is not None}
    termination = _text(told.get("termination"))
    return {"attempt": attempt, "provider": provider, "outcome": _text(told.get("outcome")), "failure_kind": _text(told.get("failure_kind")),
            "started": None if termination is None else termination != "not_started", "ended": False,
            "effective_model": _text(told.get("effective_model")),
            "usage": kinds if any(kinds.values()) else None,
            **{name: _amount(name, told.get(name)) for name in MEASURES}}


def _step(event: dict, role: str, again: bool) -> dict:
    retrieved = event.get("retrieved")
    return {"role": role, "iteration": _count(event.get("iteration")), "provider": _text(event.get("provider")),
            "model": _text(event.get("model")), "effort": _text(event.get("effort")),
            "cli_version": _text(event.get("cli_version")),
            # The excerpts of the project the agent was given; None when the event does not say.
            "retrieved": len(retrieved) if isinstance(retrieved, list) else None,
            "again": again,          # the step had already been started: by a Resume, or by a retry
            "started_at": _text(event.get("at")), "ended_at": None,
            "outcome": None,         # "completed", "paused" or "failed"; None while nothing says
            "reason": None, "verdict": None, "evidence": None, "findings": [], "new_findings": [],
            "calls": []}


def _run(run_id: str | None, kind: str, event: dict) -> dict:
    return {"run_id": run_id, "identified": run_id is not None, "kind": kind, "events": 0,
            "first_event": _text(event.get("id")), "last_event": None,
            "started_at": _text(event.get("at")), "ended_at": None, "iterations": [], "retries": 0,
            "end": None,             # {"event", "reason"}; None when no event ends the run
            "steps": [], "checks": [], "waits": []}


class _Reader:
    """Goes through the events once, in order."""

    def __init__(self, state: dict):
        self.task = _text(state.get("id"))
        self.runs: list[dict] = []
        self.by_id: dict[str, dict] = {}
        self.placed: dict | None = None      # the run older events are in, by their place
        self.open: dict[int, dict] = {}      # the step under way in each run (by `id` of the run; `runs` keeps it alive)
        self.retrying = False                # an older `recovery_retry_started`: the next run is the retry it tells of
        self.calls: dict[str, dict] = {}     # recorded attempts by ID, whatever run ends them
        self.started: set[tuple] = set()     # (role, iteration) of every step started
        self.seen: set[str] = set()
        self.highest = 0
        self.outside = 0
        self.problems: list[dict] = []
        self.problem_count = 0

    def problem(self, code: str, event=None, **detail) -> None:
        self.problem_count += 1
        if len(self.problems) < PROBLEMS:
            self.problems.append({"code": code, "event": _text(event.get("id")) if isinstance(event, dict) else None, **detail})

    def admitted(self, event, place: int) -> bool:
        """Whether the entry is an event of this task that this version reads and that was not read already."""
        if not isinstance(event, dict) or _text(event.get("event")) is None:
            self.problem("NOT_AN_EVENT", event, place=place)
            return False
        if event.get("task_id") is not None and event["task_id"] != self.task:
            self.problem("ANOTHER_TASK", event, place=place)
            return False
        if "version" in event and (type(event["version"]) is not int or event["version"] > history.VERSION):
            self.problem("NEWER_VERSION", event, place=place)
            return False
        ident = _text(event.get("id"))
        if ident is not None:
            if ident in self.seen:
                self.problem("DUPLICATE_ID", event, place=place)
                return False
            self.seen.add(ident)
            match = history.EVENT_ID.fullmatch(ident)
            if match and int(match.group(1)) < self.highest:
                self.problem("OUT_OF_ORDER", event, place=place)
            self.highest = max(self.highest, int(match.group(1)) if match else 0)
        return True

    def run_of(self, event: dict) -> dict | None:
        name, run_id = event["event"], _text(event.get("run_id"))
        kind = "test_draft" if name == "test_draft_started" else "run"
        if run_id is not None:
            self.placed = None  # a version that names runs is at work: no later event is placed in an older one
            if run_id not in self.by_id:
                self.by_id[run_id] = _run(run_id, kind, event)
                self.runs.append(self.by_id[run_id])
            if name in OPENS:
                self.by_id[run_id]["kind"] = kind  # what it recorded before its start does not say which it is
            return self.by_id[run_id]
        if name in OPENS:
            self.placed = _run(None, kind, event)
            self.runs.append(self.placed)
        return None if name in REQUESTS else self.placed

    def read(self, event: dict) -> None:
        run = self.run_of(event)
        retry = event["event"] == "recovery_retry_started"
        if retry and _text(event.get("run_id")) is None:
            self.retrying = True  # said before the run it leads to, which older events do not name
        if run is None:
            self.outside += 1
            return
        name, at = event["event"], _text(event.get("at"))
        run["events"] += 1
        run["last_event"] = _text(event.get("id")) or run["last_event"]
        number = _count(event.get("iteration"))
        if number is not None and number not in run["iterations"]:
            run["iterations"].append(number)
        key = id(run)
        if name == "run_started":
            # A supervised run starts again for each retry it waited for: one run, whose last end is its end.
            run["end"] = run["ended_at"] = None
            if not run["identified"]:
                run["retries"] += self.retrying
            self.retrying = False
        elif name == "recovery_wait_started":
            run["waits"].append({"from": at, "until": None, "seconds": None})
        elif retry:
            # The retry itself, never how often the run started: the first start of a supervisor may be a retry already.
            if run["identified"]:
                run["retries"] += 1
            if run["waits"] and run["waits"][-1]["until"] is None:
                wait = run["waits"][-1]
                wait.update(until=at, seconds=_seconds(wait["from"], at))
        if name in STARTS:
            role = STARTS[name]
            step = _step(event, role, (role, number) in self.started)
            self.started.add((role, number))
            run["steps"].append(step)
            self.open[key] = step
        elif name == "tests_completed":
            statuses = _names(event.get("statuses"))
            cut = event.get("truncated") if isinstance(event.get("truncated"), dict) else {}
            run["checks"].append({"iteration": number, "complete": "statuses" not in cut,
                                  "statuses": {status: statuses.count(status) for status in sorted(set(statuses))}})
        elif name == "attempt_started":
            self.attempt_started(event, self.open.get(key))
        elif name in ("attempt_ended", "attempt_reconciled"):
            self.attempt_ended(event)
        if name in COMPLETED or name in ("task_paused", "task_blocked", "test_draft_failed"):
            self.step_ended(event, self.open.pop(key, None))
        if name in ENDS:
            run["end"] = {"event": name, "reason": _text(event.get("reason")) or _text(event.get("kind"))}
            run["ended_at"] = at

    def attempt_started(self, event: dict, step: dict | None) -> None:
        attempt = _text(event.get("attempt"))
        call = _call({}, step["provider"] if step is not None else None, attempt)
        if attempt is not None:
            self.calls[attempt] = call
        if step is None:
            self.problem("CALL_WITHOUT_STEP", event)
        else:
            step["calls"].append(call)

    def attempt_ended(self, event: dict) -> None:
        call = self.calls.get(_text(event.get("attempt")) or "")
        if call is None:
            self.problem("END_WITHOUT_START", event)
        elif event["event"] == "attempt_reconciled":
            # Its processes were found gone, so there were some. What the call used stays what its own end said, if any.
            call.update(started=True, ended=True, outcome=_text(event.get("outcome")) or call["outcome"])
        else:
            call.update({**_call(event, call["provider"], call["attempt"]), "ended": True})

    def step_ended(self, event: dict, step: dict | None) -> None:
        told = event.get("call")
        if step is None:
            if isinstance(told, dict):
                self.problem("CALL_WITHOUT_STEP", event)
            return
        name = event["event"]
        step["ended_at"] = _text(event.get("at"))
        step["outcome"] = "completed" if name in COMPLETED else "failed" if name == "test_draft_failed" else "paused"
        step["reason"] = None if name in COMPLETED else _text(event.get("reason")) or _text(event.get("kind"))
        step["cli_version"] = step["cli_version"] or _text(event.get("cli_version"))  # a request for tests says it last
        if step["retrieved"] is None and isinstance(event.get("retrieved"), list):
            step["retrieved"] = len(event["retrieved"])
        if name == "review_completed":
            step.update(verdict=_text(event.get("verdict")), evidence=_text(event.get("evidence")),
                        findings=_names(event.get("finding_ids")), new_findings=_names(event.get("new_findings")))
        if isinstance(told, dict):
            # A task without an execution record: the event of the step says what its one call used.
            step["calls"].append({**_call(told, step["provider"]), "started": True, "ended": True, "outcome": step["outcome"],
                                  "failure_kind": step["reason"]})
        elif not step["calls"] and step["outcome"] == "completed":
            step["calls"].append({**_call({}, step["provider"]), "started": True, "ended": True, "outcome": "completed"})  # nothing reported


def _total(calls: list[dict]) -> dict:
    """What the calls that were made used together.

    One whose process never ran used nothing and is not among them. One that
    nothing confirms is `uncertain`: it is not counted as made, and what it may
    have used is in no sum.
    """
    made = [call for call in calls if call["started"]]
    measured = {}
    for name in MEASURES:
        apply = [call for call in made if name != "turns" or call["provider"] != "codex"]
        known = [call[name] for call in apply if call[name] is not None]
        value = sum(known) if known else None
        measured[name] = {"value": round(value, 6) if isinstance(value, float) else value, "known": len(known),
                          "unknown": len(apply) - len(known), "not_applicable": len(made) - len(apply)}
    return {"calls": len(made), "uncertain": sum(call["started"] is None for call in calls), **measured}


def view(state: dict) -> dict:
    """The task's runs, oldest first, what they used and what does not hold together. Pure; never raises."""
    state = state if isinstance(state, dict) else {}
    saved, reader = state.get("history"), _Reader(state)
    if not isinstance(saved, list):
        reader.problem("HISTORY_UNREADABLE")
    for place, event in enumerate(saved if isinstance(saved, list) else []):
        if reader.admitted(event, place):
            reader.read(event)
    for number, run in enumerate(reader.runs, 1):
        run["number"] = number
        calls = [call for step in run["steps"] for call in step["calls"]]
        # Steps that ended without saying whether their agent was called: one may have been, and what it used is unknown.
        run["unsettled_steps"] = sum(not step["calls"] for step in run["steps"])
        run["totals"] = _total(calls)
        if run["end"] is None and not (number == len(reader.runs) and state.get("status") == "running"):
            reader.problem("RUN_WITHOUT_END", run=number)
    return {"version": VERSION, "task_id": reader.task, "runs": reader.runs, "outside": reader.outside,
            "unsettled_steps": sum(run["unsettled_steps"] for run in reader.runs),
            "totals": _total([call for run in reader.runs for step in run["steps"] for call in step["calls"]]),
            "problems": reader.problems, "problem_count": reader.problem_count}


# --- the Runs section of the report ----------------------------------------------------------

SAID = {"HISTORY_UNREADABLE": "the history is not a list", "NOT_AN_EVENT": "an entry is not an event",
        "ANOTHER_TASK": "an event names another task", "NEWER_VERSION": "an event was written by a newer version",
        "DUPLICATE_ID": "an event ID is given twice; the second was not counted", "OUT_OF_ORDER": "event IDs are out of order",
        "CALL_WITHOUT_STEP": "a call belongs to no step", "END_WITHOUT_START": "the end of a call names no start",
        "RUN_WITHOUT_END": "a run has no recorded end"}
ROLES = {"developer": "developer", "reviewer": "reviewer", "test_author": "tests written on request"}


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def _used(total: dict) -> str:
    """The turns, tokens and estimated cost of some calls, in words. No duration: two equal runs read the same."""
    parts = []
    for name, shown in (("turns", lambda value: f"turns {value}"), ("tokens", lambda value: f"tokens {value}"),
                        ("cost_usd", lambda value: f"about ${value:.4f} as the CLI estimates")):
        found = total[name]
        if not found["known"] and not found["unknown"]:
            continue  # no call of these has any: a Codex call has no turns
        if found["value"] is None:
            parts.append(f"{'cost' if name == 'cost_usd' else name} unknown")
        else:
            parts.append(shown(found["value"]) + (f" (at least; unknown for {_plural(found['unknown'], 'call')})"
                                                  if found["unknown"] else " (at least)" if total["uncertain"] else ""))
    return ", ".join(parts)


def _made(total: dict) -> str:
    """The calls that were made and what they used, then those nothing confirms; empty when there is neither."""
    parts = [f"{_plural(total['calls'], 'call')}, {_used(total)}"] if total["calls"] else []
    if total["uncertain"]:
        parts.append(f"{_plural(total['uncertain'], 'more call' if total['calls'] else 'call')} may have been made: no end is recorded")
    return "; ".join(parts)


def rows(state: dict) -> list[str]:
    """The Runs section of the report (Markdown lines); nothing for a task that never ran."""
    told = view(state)
    if not told["runs"]:
        return []
    out = ["", "## Runs", "", "Read back from the history below. It explains what was done and proves nothing.", ""]
    for run in told["runs"]:
        end = run["end"]
        ended = "no recorded end" if end is None else end["event"] + (f", {end['reason']}" if end["reason"] else "")
        notes = [f"iterations {', '.join(map(str, run['iterations']))}" if run["iterations"] else None,
                 f"automatic retries: {run['retries']}" if run["retries"] else None,
                 None if run["identified"] else "placed by order: its events name no run"]
        out.append(f"- Run {run['number']} ({'; '.join(note for note in notes if note)}): {ended}")
        for step in run["steps"]:
            who = " ".join(part for part in (step["provider"], f"CLI {step['cli_version']}" if step["cli_version"] else None,
                                             f"model {step['model']}" if step["model"] else None,
                                             f"effort {step['effort']}" if step["effort"] else None) if part)
            models = sorted({call["effective_model"] for call in step["calls"] if call["effective_model"]})
            total = _total(step["calls"])
            outcome = step["verdict"] or step["outcome"] or "no recorded end"
            out.append("  - " + "; ".join(part for part in (
                f"iteration {'unknown' if step['iteration'] is None else step['iteration']}, {ROLES[step['role']]}"
                + (f", {who}" if who else "") + (", started again" if step["again"] else ""),
                f"ran on {', '.join(models)}" if models else None,
                f"given {_plural(step['retrieved'], 'excerpt')} of the project" if step["retrieved"] is not None else None,
                _made(total) or ("no call was started" if step["calls"] else "whether it was called is not recorded"),
                f"{outcome}{': ' + step['reason'] if step['reason'] else ''}",
                f"findings {', '.join(step['findings'])}" if step["findings"] else None) if part))
    total = told["totals"]
    if _made(total):
        out += ["", f"All runs: {_made(total)}."
                + (f" {_plural(told['unsettled_steps'], 'step')} ended without saying whether an agent was called."
                   if told["unsettled_steps"] else "")]
    if told["problem_count"]:
        codes = {}
        for problem in told["problems"]:
            codes[problem["code"]] = codes.get(problem["code"], 0) + 1
        more = told["problem_count"] - len(told["problems"])
        out += ["", "Problems found in the history, which was left as it is: "
                + "; ".join(f"{SAID[code]} ({count})" for code, count in codes.items())
                + (f"; {more} more not listed" if more else "") + "."]
    return out
