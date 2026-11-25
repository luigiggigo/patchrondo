"""Run-scoped stop requests: how the dashboard asks the run that holds a task to stop (Phase 2.5, Step 15B.2).

On POSIX the dashboard interrupts a verified run with SIGINT (`App.stop_run`),
as Ctrl+C in its terminal would. On native Windows a detached process cannot
be interrupted that way, and the job object of each supervised agent call
(Step 09) is owned by the run, another process than the dashboard: only the
run can terminate it. So a stop is a request that the run carries out itself.

1. The run advertises a random run ID in its attached marker
   (`runinfo.attached(run_id=)`) and a thread of the run (`Watcher`) watches
   `<task>/control/stop-<run ID>.json`.
2. The dashboard (`request_stop`) writes that file only for the run the page
   named, once it verified it: the marker's process alive with the identity it
   recorded (`procinfo.state`, so a recycled PID is never it), holding the task
   lock with that same identity (or waiting for a planned retry), a recorded
   task whose agent calls are supervised, and no process file of the task held
   otherwise (`availability`).
3. The watcher checks that the request names this task, this run and this
   process instance, then calls `process.request_stop`: refused while a process
   that no job object holds is running; otherwise the run's stop is set and
   each job object it holds is asked to terminate. From then on the run starts
   no process, the running call ends as an interruption whose end counts only
   once its job is seen empty, and the run pauses `interrupted` at its last
   checkpoint, as after Ctrl+C. No automatic continuation, retry, resume or
   request for tests follows: each starts a process, and none is started.
4. The watcher is the only writer of `stop-<run ID>.answer.json`: accepted or
   refused, then, when the run ends, how it ended (`OUTCOME`).

Nothing here signals a process named by a request, enumerates processes or
terminates anything the run does not hold, and nothing is elevated.

Trust boundary (Step 15B.3 review): the request is a file in the task's
private folder, written and read by processes of the same user. It protects
against a stale page, another run of the task and a recycled process number;
it is not a protection against another program of that same user, which can
already change every file of the task. The dashboard writes only into a
plain `control` folder of the task (no link, junction or other reparse
point, `_folder`), only to a name made from a validated run ID, and never
replaces a request the run has not refused; nothing removes a request. The files
hold the run's PID and identity only to be compared; the API and the page get
statuses, codes and the run ID, never a PID, a job or a launch record.
`PATCHRONDO_DASHBOARD_STOP=0` restores the behavior before this step.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import secrets
import tempfile
import threading
import time

from . import execution, procinfo, process, runfiles
from .storage import now, private_dir, read_json, save_json

FOLDER = "control"
VERSION = 1
SWITCH = "PATCHRONDO_DASHBOARD_STOP"
RUN_ID = re.compile(r"R-[0-9a-f]{16}")
REQUEST_ID = re.compile(r"SR-[0-9a-f]{12}")
POLL_SECONDS = 0.1   # how often the run looks for a request
ACK_SECONDS = 3.0    # how long the dashboard waits for the run's answer before it reports the request as not yet read
MARKERS = "attached"  # `runinfo.MARKERS`, not imported: runinfo imports this module
AGENT_PROCESS_FILES = frozenset({"developer.active-process.json", "reviewer.active-process.json"})

# The conceptual states of a stop, as the API and the page show them.
REQUESTED, STOPPED, UNCONFIRMED, REFUSED, ALREADY = (
    "STOP_REQUESTED", "STOPPED", "STOP_UNCONFIRMED", "STOP_REFUSED", "ALREADY_STOPPED")
STATUSES = (REQUESTED, STOPPED, UNCONFIRMED, REFUSED, ALREADY)

# Why a stop is not offered, or was refused: fixed codes and the backend's own sentences (the page has shorter words).
WHY = {
    "switched_off": "Stopping a run from the dashboard is switched off here (PATCHRONDO_DASHBOARD_STOP=0)",
    "no_active_run": "No run of this task is active",
    "no_control_channel": "The run that holds this task has no stop channel (an earlier version, or the switch off): "
                          "press Ctrl+C in its terminal, or let it reach its next pause",
    "runner_unverified": "The process that holds this task could not be verified as the run that offered the stop",
    "run_starting": "The run is starting: it can be stopped once it holds the task",
    "run_ending": "The run has finished its work and is ending: there is nothing left to stop",
    "control_folder_unsafe": "The task's control folder is not a plain folder (a link or a junction): nothing is "
                             "written there",
    "not_supervised": "This task's agent calls are not held by a job object (its execution is not recorded), so "
                      "nothing could show that what they started has stopped: press Ctrl+C in the run's terminal, or "
                      "let it reach its next pause",
    "call_not_held": "A process of this run is held by no job object, so nothing could show that what it started has "
                     "stopped: wait for its call to end, or press Ctrl+C in the run's terminal",
    "owner_mismatch": "A process of this task is held by another process than the run",
    "process_file_unreadable": "A process file of this task cannot be read",
    "stop_requested": "A stop of this run was already requested",
    "run_not_named": "The request names no run: reload the page",
    "stale_run": "The page was showing another run of this task: reload it before stopping",
    "request_mismatch": "The run refused the request: it did not name this task, this run and this process",
}
# How a requested stop went, from the run's answer: fixed codes and sentences.
OUTCOME = {
    "no_answer": "Stop requested: the run has not read the request yet",
    "accepted": "Stop requested: the run is ending its current call; the task pauses once its processes are shown ended",
    "terminate_failed": "The system refused to terminate the call's job object: the call goes on until it ends or "
                        "reaches its time limit, and no other call starts",
    "stopped": "Stopped: the run's processes were shown ended and the task paused at its last checkpoint",
    "tree_unconfirmed": "Stopped, but nothing showed that every process the call started has ended: no other call "
                        "starts until that is shown or you release the call",
    "runner_lost": "The run ended without saying how its stop ended: what it started may still run",
    "state_running": "The run ended while the task still says it is running: what it started may still run",
    "state_unreadable": "The run ended and the task's state could not be read: what it started may still run",
    "finished": "The run had already reached its end when the stop arrived: nothing was stopped",
    "unanswered": "The run ended without reading the stop request: nothing was stopped by it",
    "run_ended": "The run had already ended",
}
STATUS_OF = {"stopped": STOPPED, "finished": ALREADY, "unanswered": ALREADY, "run_ended": ALREADY}


class Refused(Exception):
    """A stop the dashboard does not request: `code` is a key of `WHY` (or the run's refusal)."""

    def __init__(self, code: str):
        super().__init__(WHY.get(code, code))
        self.code = code


def enabled() -> bool:
    """Whether runs advertise a stop channel and the dashboard uses it: native Windows, unless switched off."""
    return os.name == "nt" and os.environ.get(SWITCH, "1") != "0"


def new_run_id() -> str:
    return f"R-{secrets.token_hex(8)}"


def _file(path: Path, run: str, answer: bool = False) -> Path:
    return path / FOLDER / f"stop-{run}{'.answer' if answer else ''}.json"


def _read(file: Path) -> dict | None:
    try:
        data = read_json(file)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


# --- the dashboard's side -------------------------------------------------------------------------------------------

def _markers(path: Path) -> list[dict]:
    """The attached markers of processes shown alive with the identity they recorded (never a PID alone)."""
    folder = path / MARKERS
    found = []
    for file in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        data = _read(file)
        if data is None or type(data.get("pid")) is not int or data["pid"] <= 0:
            continue
        start = data.get("start") if isinstance(data.get("start"), str) and data.get("start") else None
        if start is None or procinfo.state(data["pid"], start) != procinfo.ALIVE:
            continue
        run = data.get("run_id") if isinstance(data.get("run_id"), str) and RUN_ID.fullmatch(data["run_id"]) else None
        found.append({"pid": data["pid"], "start": start, "run": run, "auto_resume": data.get("auto_resume") is True,
                      "released": data.get("lock") in ("held", "released")})  # took the lock once (`storage._note`)
    return found


def _lock(path: Path) -> dict | None:
    file = path / ".run.lock"
    if not file.exists():
        return None
    data = _read(file) or {}
    pid, start = data.get("pid"), data.get("start")
    return {"pid": pid if type(pid) is int and pid > 0 else None,
            "start": start if isinstance(start, str) and start else None}


def _runner(path: Path, state: dict) -> tuple[dict | None, str | None]:
    """The verified run that offers a stop channel for this task, or the code of why there is none."""
    lock = _lock(path)
    alive = _markers(path)
    if lock is not None:
        if lock["pid"] is None or lock["start"] is None or procinfo.state(lock["pid"], lock["start"]) != procinfo.ALIVE:
            return None, "runner_unverified"
        holder = next((entry for entry in alive if (entry["pid"], entry["start"]) == (lock["pid"], lock["start"])), None)
        if holder is None:
            return None, "runner_unverified"
        return (holder, None) if holder["run"] else (None, "no_control_channel")
    plan = state.get("recovery") if isinstance(state.get("recovery"), dict) else {}
    waiting = state.get("status") == "paused" and plan.get("status") == "scheduled"
    if waiting:
        holder = next((entry for entry in alive if entry["run"] and entry["auto_resume"]), None)
        if holder is not None:
            return holder, None
    if not alive:
        return None, "no_active_run"
    if all(entry["released"] for entry in alive):
        return None, "run_ending"  # it held the task and let it go: it is ending, not starting (Step 15B.3)
    return None, "run_starting" if any(entry["run"] for entry in alive) else "no_control_channel"


def _held(path: Path, runner: dict) -> str | None:
    """Why a process file of the task keeps the run from being stopped from here; None when none does."""
    for file in runfiles.process_files(path / "runs"):
        data = _read(file)
        if data is None:
            return "process_file_unreadable"
        if "tree" not in data:
            # A test command (the run holds it in a job object of its own and refuses otherwise); an agent call
            # without its tree on record is one no job object was asked to hold.
            if file.name in AGENT_PROCESS_FILES:
                return "call_not_held"
            continue
        if data.get("tree") != process.JOB or data.get("kill_on_close") is not True:
            return "call_not_held"
        if (data.get("owner_pid"), data.get("owner_start")) != (runner["pid"], runner["start"]):
            return "owner_mismatch"
    return None


def availability(path: Path, state: dict) -> tuple[dict | None, str | None]:
    """(the verified run, None) when this task's run can be asked to stop; (the run or None, the code) otherwise."""
    if not enabled():
        return None, "switched_off"
    runner, why = _runner(path, state)
    if runner is None:
        return None, why
    if _lock(path) is not None and not isinstance(state.get(execution.KEY), dict):
        # While the run works, its agent calls must be held by job objects. A run that waits for a planned retry
        # without the lock runs no call: stopping it only ends the wait, recorded task or not.
        return runner, "not_supervised"
    why = _held(path, runner)
    if why is not None:
        return runner, why
    request = _read(_file(path, runner["run"]))
    if request is not None:
        answer = _read(_file(path, runner["run"], answer=True))
        if not (answer and answer.get("request") == request.get("request") and answer.get("status") == "refused"):
            return runner, "stop_requested"
    return runner, None


def _last_run(state: dict) -> str | None:
    """The run ID named by the latest event that started a run of the task (None when that run had no channel)."""
    history = state.get("history")
    for entry in reversed(history if isinstance(history, list) else []):
        if isinstance(entry, dict) and entry.get("event") in ("run_started", "test_draft_started"):
            run = entry.get("run")
            return run if isinstance(run, str) and RUN_ID.fullmatch(run) else None
    return None


def _uncertain(state: dict) -> bool:
    """Whether the task's record holds an attempt whose processes are not known to have stopped (unreadable counts)."""
    try:
        record = execution.load(state)
    except execution.InvalidRecord:
        return True
    return record is not None and record.step is not None and record.step.uncertain is not None


def _shown(status: str, code: str, run: str | None, acknowledged: bool | None = None) -> dict:
    return {"status": status, "code": code, "message": OUTCOME.get(code) or WHY.get(code, code), "run_id": run,
            "acknowledged": acknowledged}


def status(path: Path, state: dict, runner: dict | None = None, run: str | None = None) -> dict | None:
    """Where the stop of the task's current or last run stands, from the request, the run's answer and the state.

    None when that run was never asked to stop. Unknown never reads as
    stopped: a run gone without its final answer, or a stop whose call the
    record still holds as uncertain, is `STOP_UNCONFIRMED`.
    """
    run = run or (runner["run"] if runner is not None else _last_run(state))
    if run is None:
        return None
    request = _read(_file(path, run))
    if request is None or not (isinstance(request.get("request"), str) and REQUEST_ID.fullmatch(request["request"])):
        return None
    answer = _read(_file(path, run, answer=True))
    if answer is not None and answer.get("request") != request["request"]:
        answer = None
    alive = runner is not None
    if answer is None:
        return _shown(REQUESTED, "no_answer", run, False) if alive else _shown(ALREADY, "unanswered", run)
    said, code = answer.get("status"), answer.get("code")
    if said == "refused":
        return _shown(REFUSED, code if code in WHY else "request_mismatch", run, True)
    if said == "accepted":
        if not alive:
            return _shown(UNCONFIRMED, "runner_lost", run, True)
        if code == process.TERMINATE_FAILED:
            return _shown(UNCONFIRMED, "terminate_failed", run, True)
        return _shown(REQUESTED, "accepted", run, True)
    if said == "ended":
        outcome = answer.get("outcome") if answer.get("outcome") in OUTCOME else "runner_lost"
        if outcome == "stopped" and _uncertain(state):
            outcome = "tree_unconfirmed"
        return _shown(STATUS_OF.get(outcome, UNCONFIRMED), outcome, run, True)
    return _shown(UNCONFIRMED, "runner_lost", run, True)


def _live(path: Path, run: str | None) -> dict | None:
    """The marker of run `run` while its process is alive with its recorded identity (it may hold no lock any more)."""
    return next((entry for entry in _markers(path) if entry["run"] == run), None) if run else None


def view(path: Path, state: dict) -> dict:
    """What the page needs about stopping this task's run (`runtime["stop"]`): never a PID or an identity.

    The status follows the run that holds the task, or the latest run while
    its process still lives (between the lock's release and its own end).
    """
    runner, why = availability(path, state)
    shown = runner or _live(path, _last_run(state))
    return {"via": "control" if enabled() else None, "available": runner is not None and why is None,
            "why": why, "explanation": WHY.get(why) if why else None,
            "run_id": runner["run"] if runner is not None else None, "status": status(path, state, shown)}


def _folder(path: Path) -> Path:
    """The task's `control` folder, made if missing; `Refused` when it is not a plain folder (Step 15B.3).

    A link or a junction there would send the request somewhere else. The
    task folder itself is PatchRondo's private state, checked by the paths
    that resolve it (`App.task_path`).
    """
    folder = path / FOLDER
    if not os.path.lexists(folder):
        private_dir(folder)
    if not runfiles.plain_folder(folder):
        raise Refused("control_folder_unsafe")
    return folder


def _create(file: Path, data: dict) -> bool:
    """Write `file` atomically, only if it does not exist yet: False when it already did."""
    _folder(file.parent.parent)
    fd, name = tempfile.mkstemp(prefix=".tmp-", dir=file.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        try:
            if os.name == "nt":
                os.rename(name, file)  # refuses an existing file
            else:
                os.link(name, file)    # refuses an existing file; the temporary name is removed below
        except FileExistsError:
            return False
        return True
    finally:
        if os.path.exists(name):
            os.unlink(name)


def request_stop(path: Path, state: dict, task_id: str, run_id, *, wait: float = ACK_SECONDS) -> dict:
    """Ask the verified run the page named to stop; the status once the run answered, or after `wait` seconds.

    Raises `Refused` (nothing written) when the run cannot be asked; returns
    `ALREADY_STOPPED` when the run the page named has ended, and the current
    status when that run was already asked (nothing written twice). A
    request the run refused may be asked again.
    """
    if not enabled():
        raise Refused("switched_off")
    if not (isinstance(run_id, str) and RUN_ID.fullmatch(run_id)):
        raise Refused("run_not_named")
    runner, why = availability(path, state)
    if runner is None and _file(path, run_id).exists():
        # Already asked: where that stop stands, also while the run ends (lock released, its process not gone yet).
        return status(path, state, _live(path, run_id), run_id) or _shown(ALREADY, "run_ended", run_id)
    if runner is None:
        if why == "run_ending" and _live(path, run_id) is not None:
            return _shown(ALREADY, "finished", run_id)  # the run the page named has done its work and is ending
        if why in ("runner_unverified", "run_starting", "run_ending"):
            raise Refused(why if why != "run_ending" else "stale_run")
        if why == "no_control_channel":
            raise Refused("stale_run")  # another run, without a channel, holds the task now
        if run_id == _last_run(state):
            return _shown(ALREADY, "run_ended", run_id)  # never asked, and it has ended
        raise Refused("stale_run")
    if runner["run"] != run_id:
        raise Refused("stale_run")  # another run holds the task now
    if why == "stop_requested":
        return status(path, state, runner)
    if why is not None:
        raise Refused(why)
    request = {"version": VERSION, "kind": "stop", "task": task_id, "run": run_id,
               "request": f"SR-{secrets.token_hex(6)}", "pid": runner["pid"], "start": runner["start"],
               "reason": "user_requested", "requested_at": now()}
    file = _file(path, run_id)
    _folder(path)
    if file.exists():
        if not runfiles.plain_file(file):
            raise Refused("control_folder_unsafe")
        save_json(file, request)  # replaces a request the run refused (`availability` checked it)
    elif not _create(file, request):
        return status(path, state, runner)  # another request was written meanwhile
    deadline = time.monotonic() + max(0.0, wait)
    while True:
        found = status(path, state, runner)
        if found is not None and found["code"] != "no_answer" or time.monotonic() >= deadline:
            return found or _shown(REQUESTED, "no_answer", run_id, False)
        time.sleep(0.05)


# --- the run's side -------------------------------------------------------------------------------------------------

class Watcher:
    """A thread of the run that reads the stop requests for its own run ID and carries them out (`process.request_stop`).

    Watching never fails the run: an error is contained and the request is
    read again at the next poll. With `run_id` None it does nothing.
    """

    def __init__(self, path: Path, task_id: str, run_id: str | None, *, poll: float = POLL_SECONDS):
        self.path, self.task_id, self.run, self.poll = path, task_id, run_id, poll
        self.pid, self.start = os.getpid(), procinfo.identity()
        self.done = threading.Event()
        self.thread: threading.Thread | None = None
        self.handled: set[str] = set()
        self.accepted: str | None = None
        self.lock = threading.Lock()

    def __enter__(self) -> "Watcher":
        if self.run is not None:
            process.set_run(self.run)
            self.thread = threading.Thread(target=self._loop, daemon=True, name="patchrondo-stop-watcher")
            self.thread.start()
        return self

    def _loop(self) -> None:
        while not self.done.wait(self.poll):
            try:
                self.check()
            except Exception:  # noqa: BLE001 - watching for a stop never fails the run
                pass

    def _mismatch(self, request: dict) -> str | None:
        expected = {"version": VERSION, "kind": "stop", "task": self.task_id, "run": self.run, "pid": self.pid,
                    "start": self.start}
        if self.start is None or any(request.get(key) != value for key, value in expected.items()):
            return "request_mismatch"
        return None

    def check(self) -> None:
        """Read the request for this run, once per request ID, and answer it."""
        if self.run is None:
            return
        with self.lock:
            request = _read(_file(self.path, self.run))
            rid = request.get("request") if request is not None else None
            if not (isinstance(rid, str) and REQUEST_ID.fullmatch(rid)) or rid in self.handled:
                return
            self.handled.add(rid)
            refused = self._mismatch(request)
            if refused is None:
                done = process.request_stop({"run": self.run, "request": rid})
                if done == process.CALL_NOT_HELD:
                    refused = "call_not_held"
                else:
                    self.accepted = self.accepted or rid
                    self._answer(rid, "accepted", process.TERMINATE_FAILED if done == process.TERMINATE_FAILED else None)
                    return
            self._answer(rid, "refused", refused)

    def _answer(self, rid: str, said: str, code: str | None = None, **extra) -> None:
        if not runfiles.plain_folder(self.path / FOLDER):
            return  # never written through a link or a junction; the dashboard then shows the stop as not answered
        try:
            save_json(_file(self.path, self.run, answer=True),
                      {"version": VERSION, "run": self.run, "request": rid, "status": said, "code": code, "at": now(),
                       **extra})
        except OSError:
            pass  # the dashboard then shows the request as not read, or the stop as unconfirmed: never as done

    def outcome(self) -> str:
        """How the accepted stop ended, from what the run's processes showed and the state the run left (`OUTCOME`)."""
        found = process.stop_outcome()
        if found["unconfirmed"]:
            return "tree_unconfirmed"
        state = _read(self.path / "state.json")
        if state is None:
            return "state_unreadable"
        if state.get("status") in ("done", "blocked"):
            return "finished"
        if state.get("status") == "running":
            return "state_running"
        return "tree_unconfirmed" if _uncertain(state) else "stopped"

    def __exit__(self, *_exc) -> None:
        if self.run is None:
            return
        self.done.set()
        if self.thread is not None:
            self.thread.join(5)
        try:
            self.check()  # a request that arrived as the run ended: accepted, and the run already finished its work
        except Exception:  # noqa: BLE001
            pass
        if self.accepted is not None:
            self._answer(self.accepted, "ended", outcome=self.outcome())
        process.set_run(None)
