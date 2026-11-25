"""What is actually attached to a task: its lock and the processes running or waiting for it.

`status` in `state.json` says what the last checkpoint recorded, not whether a
process exists. A `run`/`resume` process records itself in
`<task>/attached/<pid>.json` for as long as it lives, including while it waits
for a quota retry without the lock. `runtime()` combines those markers, the
lock and the persisted state into one answer, and says "unverified" whenever
the host cannot confirm a process.

Markers and this module are for display and for refusing duplicate starts.
They never unlock a task and never authorize a provider call. A process that
cannot be verified is neither shown as alive nor taken as gone: its marker
stays until the process is verified gone or a person deletes the file.

Step 15B.3: a run notes in its marker when it takes and releases the task
lock (`storage._note`), so a run that released the lock and is ending is
shown as such (`exiting`), not as starting; the dashboard starts no run
beside it. `runtime()` holds no process number, start time or job: the
page and the API get states, counts and codes (`processes()` keeps the
numbers for the POSIX Stop, which signals them).
"""
from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import subprocess

from . import control, procinfo, storage
from .storage import now, read_json, save_json

MARKERS = "attached"
# Activities a person has to act on before the task can make progress.
NEEDS_ATTENTION = {"stale_lock", "interrupted", "plan_only", "plan_unverified", "recovery_stopped",
                   "paused", "blocked"}
ACTIVE = {"starting", "running", "running_unverified", "waiting_retry", "exiting"}
# What a run's marker says of the task lock (`storage._note`): absent before it took it, or for an earlier version.
LOCK_STAGES = ("held", "released")


@contextmanager
def attached(task_path: Path, auto_resume: bool, run_id: str | None = None):
    """Record this process as attached to a task. Best effort: a failed write never stops a run.

    `run_id` (Step 15B.2) is the run's stop channel (`control.Watcher`): only
    a marker that names it lets the dashboard ask this run to stop. Without a
    marker nothing can, which fails closed.
    """
    file = task_path / MARKERS / f"{os.getpid()}.json"
    try:
        save_json(file, {"pid": os.getpid(), "start": procinfo.identity(), "since": now(),
                         "auto_resume": bool(auto_resume), **({"run_id": run_id} if run_id else {})})
    except OSError:
        file = None
    try:
        yield
    finally:
        if file is not None:
            try:
                file.unlink(missing_ok=True)
                file.parent.rmdir()  # only succeeds when no other process is attached
            except OSError:
                pass


def _lock(path: Path) -> dict | None:
    """The task lock as the page sees it: when it was taken, the run it names, and whether its holder is shown alive."""
    file = path / ".run.lock"
    if not file.exists():
        return None
    try:
        data = read_json(file)
        pid, token, since, run = data.get("pid"), data.get("start"), data.get("time"), data.get("run")
    except (OSError, ValueError, AttributeError):
        pid = token = since = run = None
    known = type(pid) is int and pid > 0
    return {"since": since if isinstance(since, str) else None,
            "run_id": run if isinstance(run, str) and storage.RUN_ID.fullmatch(run) else None,
            "holder": procinfo.state(pid, token if isinstance(token, str) else None) if known else procinfo.UNKNOWN}


def processes(path: Path, owned: list[subprocess.Popen] | None = None) -> list[dict]:
    """Processes recorded for a task: `owned` children of this dashboard, then attached markers.

    Internal: the entries hold process numbers (the POSIX Stop signals them).
    `runtime()` gives the page the same entries without them. A child of this
    dashboard takes the lock stage its own marker notes.
    """
    found: dict[int, dict] = {}
    for child in owned or []:
        found[child.pid] = {"pid": child.pid, "since": None, "auto_resume": None, "owned": True, "lock": None,
                            "state": procinfo.ALIVE if child.poll() is None else procinfo.DEAD}
    folder = path / MARKERS
    for file in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            data = read_json(file)
            pid = data["pid"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if type(pid) is not int:
            continue
        stage = data.get("lock") if data.get("lock") in LOCK_STAGES else None
        if pid in found:
            found[pid]["lock"] = found[pid]["lock"] or stage
            continue
        token = data.get("start") if isinstance(data.get("start"), str) else None
        state = procinfo.state(pid, token)
        if state == procinfo.DEAD:
            file.unlink(missing_ok=True)  # our own display marker of a process that is gone
            continue
        found[pid] = {"pid": pid, "since": data.get("since"), "owned": False, "state": state, "lock": stage,
                      "auto_resume": data.get("auto_resume") if type(data.get("auto_resume")) is bool else None}
    return [entry for entry in found.values() if entry["state"] != procinfo.DEAD]


def _shown(entry: dict) -> dict:
    """A process entry for the page and the API: what it is doing, never its number."""
    return {key: entry[key] for key in ("since", "owned", "state", "auto_resume", "lock")}


def runtime(path: Path, state: dict, owned: list[subprocess.Popen] | None = None) -> dict:
    """Process truth for one task, next to (not instead of) its persisted status."""
    lock = _lock(path)
    attached_now = processes(path, owned)
    alive = [entry for entry in attached_now if entry["state"] == procinfo.ALIVE]
    unverified = [entry for entry in attached_now if entry["state"] == procinfo.UNKNOWN]
    status = state.get("status")
    plan = state.get("recovery") if isinstance(state.get("recovery"), dict) else None
    plan_status = plan.get("status") if plan else None

    if lock is not None:
        if lock["holder"] == procinfo.ALIVE or alive:
            activity = "running"
        elif lock["holder"] == procinfo.DEAD:
            activity = "stale_lock"
        else:
            activity = "running_unverified"
    elif status == "running":
        activity = "interrupted"  # a checkpoint says running, but nothing holds the lock
    elif status in {"done", "blocked"}:
        activity = status
    elif status == "paused" and plan_status == "scheduled":
        if any(entry["auto_resume"] is not False for entry in alive):
            activity = "waiting_retry"
        elif any(entry["auto_resume"] is not False for entry in unverified):
            activity = "plan_unverified"
        else:
            activity = "plan_only"
    elif alive:
        # A run that took the lock and released it is ending (Step 15B.3); only one that never took it is starting.
        starting = [entry for entry in alive if entry["lock"] is None]
        activity = "starting" if starting else "exiting"
    elif status == "ready":
        activity = "ready"
    elif status == "paused":
        activity = "recovery_stopped" if plan_status == "stopped" else "paused"
    else:
        activity = "unknown"

    startable = lock is None and status in {"ready", "paused", "running"} and activity not in ("starting", "exiting")
    if os.name == "posix":
        # The dashboard interrupts a verified process (SIGINT), as before Step 15B.2.
        stop = {"via": "signal", "available": bool(alive), "why": None if alive else "no_active_run",
                "explanation": None, "run_id": None, "status": None}
    else:
        stop = control.view(path, state)  # a request the run carries out itself, or why there can be none
    if lock is not None and activity == "stale_lock":
        # What --unlock would find (`storage.check_lock`, read only): codes and files inside the task, never a PID.
        found = storage.check_lock(path)
        lock = {**lock, "check": found.public() if found is not None else None}
    return {
        "activity": activity,
        "lock": lock,
        "processes": [_shown(entry) for entry in attached_now],
        "needs_attention": activity in NEEDS_ATTENTION,
        "active": activity in ACTIVE,
        "can_start": startable,
        # A waiting process makes a second automatic run pointless; a manual run stays possible.
        "waiting_process": activity == "waiting_retry",
        # A recorded waiting process that cannot be verified is not shown as waiting, and is not
        # taken as gone either: a second automatic run is refused until a person has settled it.
        "waiting_unverified": activity == "plan_unverified",
        # How many recorded processes may still exist. Nothing that assumes they are gone is allowed.
        "unverified": len(unverified),
        "can_stop": stop["available"],
        "stop": stop,
        # The engine re-checks every recorded PID before it removes a lock; on native Windows it cannot.
        "can_unlock": os.name == "posix" and activity == "stale_lock",
    }
