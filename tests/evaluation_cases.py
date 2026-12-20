"""The first evaluation cases (Phase 3, Steps 03-04): small tasks whose whole course is known in advance.

They are the observations of docs/phase3/audit.md, section 5, written down so
that a later version can be compared with this one. Each case is data: the
configuration, what the scripted developer and reviewer do in each run, and
what the task must come to. `test_trajectory.py` runs them with the emulated
CLI of `test_adaptive.py` and reads the result back from the history alone.

They measure the orchestration, not a model: the answers are scripted, so a
case says what PatchRondo does with them and nothing about how often a real
agent would give them.
"""
from __future__ import annotations

from dataclasses import dataclass, field

ADAPTIVE = {"enabled": True, "profile": "standard", "adaptive": True}
COST = 0.02  # what each developer's call reports; no reviewer's call reports one


def wrong(number: int) -> dict:
    """A developer's call that writes another wrong value."""
    return {"content": f"bad-{number}", "usage": (100, 10, 1000, 50), "cost": COST}


def right() -> dict:
    return {"content": "good", "usage": (100, 10, 1000, 50), "cost": COST}


def refuses(words: str) -> dict:
    """A review that asks for changes in words of its own and names no earlier finding."""
    return {"verdict": "CHANGES_REQUESTED", "issues": [
        {"severity": "high", "path": "feature.txt", "description": words, "kind": "CODE_CHANGES_REQUIRED",
         "finding_id": "", "criterion_id": ""}]}


APPROVES: dict = {}


@dataclass(frozen=True)
class EvaluationCase:
    name: str
    runs: tuple                  # for each run of the task, the plan of each call it makes
    status: str                  # how the task ends
    reason: str | None           # the kind of its pause, or why it was blocked
    iterations: int              # iterations that were reviewed
    developer_calls: int
    reviewer_calls: int
    findings: int                # findings recorded, whether or not they are the same problem
    streak: int | None = None    # iterations in a row without verified progress; None when nothing counts them
    execution: dict | None = field(default_factory=lambda: dict(ADAPTIVE))
    max_iterations: int = 5


CASES = (
    EvaluationCase("solved at the first attempt", ((right(), APPROVES),), "done", None, 1, 1, 1, 0),
    EvaluationCase("solved after one review", ((wrong(1), refuses("The value is wrong."), right(), APPROVES),),
                   "done", None, 2, 2, 2, 1, streak=1),
    # The same defect told in new words, without its finding: two findings, and still one stagnation.
    EvaluationCase("the same defect in new words", (
        (wrong(1), refuses("The value written is wrong."), wrong(2), refuses("feature.txt holds another content than asked.")),),
        "paused", "no_progress", 2, 2, 2, 2, streak=2),
    EvaluationCase("resumed and still without progress", (
        (wrong(1), refuses("The value written is wrong."), wrong(2), refuses("feature.txt holds another content than asked.")),
        (wrong(3), refuses("What the file says is not what the task wants."))),
        "paused", "no_progress", 3, 3, 3, 3, streak=3),
    # Without the execution section nothing stops the loop before its iteration limit.
    EvaluationCase("no execution section", (
        tuple(plan for number in range(1, 6) for plan in (wrong(number), refuses(f"Wrong, for reason {number}."))),),
        "blocked", "max_iterations_reached", 5, 5, 5, 5, execution=None),
)
