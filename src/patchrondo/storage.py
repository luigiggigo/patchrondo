"""Private, crash-consistent task persistence."""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import tempfile
import time
from datetime import datetime, timezone

from . import procinfo, runfiles


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def private_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name == "posix":
        path.chmod(0o700)
    return path


# Windows refuses to replace or delete a file while another process has it open, and the
# interface reads state.json and .run.lock of a task while its run saves and releases them.
# A reader holds a file for moments, so the writer waits for it; other systems never wait.
SHARING_RETRY_SECONDS = 2.0 if os.name == "nt" else 0.0


def _unshared(action) -> None:
    """Call `action`, repeating it for a bounded time while access is denied."""
    deadline = time.monotonic() + SHARING_RETRY_SECONDS
    delay = 0.001
    while True:
        try:
            action()
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(delay)
            delay = min(delay * 2, 0.02)


def atomic_text(path: Path, data: str) -> None:
    private_dir(path.parent)
    fd, name = tempfile.mkstemp(prefix=".tmp-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        _unshared(lambda: os.replace(name, path))
        if os.name == "posix":
            path.chmod(0o600)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def save_json(path: Path, obj: dict) -> None:
    atomic_text(path, json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class FileMutex:
    """Brief cross-process exclusion for read-modify-write of a small shared file.

    Holders keep it for milliseconds, so a file older than `stale` seconds was
    left by a writer that died and is replaced. Not used for task runs.
    """

    def __init__(self, target: Path, timeout: float = 10.0, stale: float = 60.0):
        self.path = target.with_name(target.name + ".lock")
        self.timeout, self.stale = timeout, stale

    def __enter__(self):
        private_dir(self.path.parent)
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                os.close(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
                return self
            except (FileExistsError, PermissionError):  # Windows reports a file being deleted as denied
                try:
                    if time.time() - self.path.stat().st_mtime > self.stale:
                        self.path.unlink(missing_ok=True)
                        continue
                except OSError:
                    continue  # released between the two calls
                if time.monotonic() > deadline:
                    raise RuntimeError(f"Could not lock {self.path.name}: another PatchRondo process is writing it")
                time.sleep(0.02)

    def __exit__(self, *_):
        self.path.unlink(missing_ok=True)


class LockBusy(RuntimeError):
    """The task lock exists: a run is active, or it is stale and needs a manual check."""


class UnlockRefused(RuntimeError):
    """`--unlock` found the task lock not provably stale: `check` says why (`LockCheck`), nothing was removed."""

    def __init__(self, check: "LockCheck"):
        super().__init__("\n".join(check.lines()))
        self.check = check


LOCK_NAME = ".run.lock"
MARKERS = "attached"  # `runinfo.MARKERS`, not imported: runinfo imports this module
RUN_ID = re.compile(r"R-[0-9a-f]{16}")  # `control.RUN_ID`, not imported: control imports this module

# What `check_lock` concludes about a task lock (Phase 2.5, Step 15B.3). Only the three of `REMOVABLE` let
# `--unlock` remove it; every other one keeps it, whatever the platform.
ACTIVE_RUN = "ACTIVE_RUN"                          # the run that took the lock is shown running
VERIFIED_ENDED = "VERIFIED_ENDED"                  # it is shown gone, and nothing it recorded is shown running
ORPHANED_LOCK = "ORPHANED_LOCK"                    # the same, while the task was in the middle of a run or a call
IDENTITY_MISMATCH = "IDENTITY_MISMATCH"            # its PID now belongs to another process instance; nothing recorded runs
PROCESS_TREE_UNCERTAIN = "PROCESS_TREE_UNCERTAIN"  # the runner or a process it recorded may still run, or nobody said
METADATA_UNREADABLE = "METADATA_UNREADABLE"        # the lock, or a process file, cannot be read or trusted
VERDICTS = (ACTIVE_RUN, VERIFIED_ENDED, ORPHANED_LOCK, IDENTITY_MISMATCH, PROCESS_TREE_UNCERTAIN, METADATA_UNREADABLE)
REMOVABLE = frozenset({VERIFIED_ENDED, ORPHANED_LOCK, IDENTITY_MISMATCH})

# What is known of the run that took the lock (`LockCheck.runner`): fixed codes, never a PID.
RUNNER_WORDS = {
    "running": "Task is still active: the run that holds the lock is running (shown by its process number and start time)",
    "this_process": "Task is still active: this process holds the lock",
    "ended": "the run that took the lock is gone: the system has no process with its number",
    "pid_reused": "the run that took the lock is gone: its process number now belongs to another program",
    "unverified": "the system did not say whether the run that took the lock is still running",
    "no_identity": "the lock records no start time of its run, and on native Windows a process number alone may "
                   "already be another program's",
    "unreadable": "the lock cannot be read: it names no run",
    "other_task": "the lock names another task",
}
VERDICT_WORDS = {
    ACTIVE_RUN: "the run that holds the lock is running",
    VERIFIED_ENDED: "the run that took the lock has ended, and nothing it recorded is still running",
    ORPHANED_LOCK: "the run that took the lock has ended, and nothing it recorded is still running; the task was in the "
                   "middle of a run, so the next run checks its last agent call before it calls any agent",
    IDENTITY_MISMATCH: "the run that took the lock has ended (its process number now belongs to another program), and "
                       "nothing it recorded is still running",
    PROCESS_TREE_UNCERTAIN: "the run that took the lock, or a process it recorded, may still be running, or the system "
                            "did not say",
    METADATA_UNREADABLE: "what identifies the run that took the lock, or a process it recorded, cannot be read or trusted",
}
ACTION_WORDS = {
    ACTIVE_RUN: "Do not unlock the task: wait for the run to pause, or stop it (Stop in the dashboard, Ctrl+C in its "
                "terminal).",
    VERIFIED_ENDED: "The lock can be released: --unlock removes it.",
    ORPHANED_LOCK: "The lock can be released: --unlock removes it, and the run then reconciles the interrupted call "
                   "before any agent is called (it pauses when that cannot be shown).",
    IDENTITY_MISMATCH: "The lock can be released: --unlock removes it.",
    PROCESS_TREE_UNCERTAIN: "Do not unlock the task yet: wait for the processes listed to end, or stop them, then run "
                            "--unlock again. PatchRondo removes the lock only once it can show them gone.",
    METADATA_UNREADABLE: "PatchRondo cannot verify this lock and never removes it. Check that no PatchRondo run of this "
                         "task and no claude, codex or test process started for it is still running (the lock file and "
                         "any process file named above hold the process numbers to look for); only then may you delete "
                         "the lock file yourself. That is your statement, not a check.",
}
# What a process file recorded in the task's runs shows (`ProcessCheck.code`): `procinfo.tree_state` codes, and these.
PROCESS_GONE = "process_gone"          # a file without identity whose process number the system no longer has (POSIX)
PROCESS_UNREADABLE = "unreadable"


@dataclass(frozen=True)
class ProcessCheck:
    file: str             # relative to the task folder: the operator finds the process there, the page never a PID
    code: str
    running: bool | None  # True: shown running; False: shown gone; None: not known


@dataclass(frozen=True)
class LockCheck:
    """What `check_lock` found: read only, reported in codes and sentences without a process number."""
    verdict: str
    runner: str
    run_id: str | None
    taken_at: str | None
    processes: tuple[ProcessCheck, ...]
    in_progress: bool
    raw: bytes = field(default=b"", repr=False, compare=False)  # the lock as read: only that lock is ever removed

    @property
    def removable(self) -> bool:
        return self.verdict in REMOVABLE

    def public(self) -> dict:
        """For the dashboard and the CLI: codes, the run ID and files inside the task folder; never a PID or an identity."""
        return {"verdict": self.verdict, "removable": self.removable, "runner": self.runner, "run_id": self.run_id,
                "taken_at": self.taken_at, "in_progress": self.in_progress,
                "processes": [{"file": item.file, "code": item.code, "running": item.running} for item in self.processes]}

    def lines(self) -> list[str]:
        """The diagnosis, for people: which run, what is shown, what is not, and what to do."""
        run = f"run {self.run_id}" if self.run_id else "a run without a run ID"
        out = [f"Task lock ({run}{f', taken {self.taken_at}' if self.taken_at else ''}): {self.verdict}: "
               f"{VERDICT_WORDS[self.verdict]}.",
               f"Runner: {RUNNER_WORDS.get(self.runner, self.runner)}."]
        if self.processes:
            out.append("Processes recorded in its runs:")
            for item in self.processes:
                said = ("Unreadable process file" if item.code == PROCESS_UNREADABLE
                        else "an agent or test process is still active or may be" if item.running is not False
                        else "shown gone")
                out.append(f"- {item.file}: {said} ({item.code.replace('_', ' ')})")
        else:
            out.append("Processes recorded in its runs: none.")
        out.append(f"Next: {ACTION_WORDS[self.verdict]}")
        return out


def _process_check(task_dir: Path, entry: Path) -> ProcessCheck:
    relative = entry.relative_to(task_dir).as_posix()
    try:
        recorded = read_json(entry)
        pid = recorded["pid"]
        if type(pid) is not int or pid <= 0:
            raise ValueError("no process number")
    except (ValueError, KeyError, TypeError, OSError):
        return ProcessCheck(relative, PROCESS_UNREADABLE, None)
    token = recorded.get("start")
    if not (isinstance(token, str) and token):
        why = may_run(recorded, pid)  # the rule of earlier versions: its number (always alive on native Windows)
        if why is None:
            return ProcessCheck(relative, PROCESS_GONE, False)
        return ProcessCheck(relative, why, True if why in ("process_running", "group_running") else None)
    found, code = procinfo.tree_state({**recorded, "pid": pid})
    return ProcessCheck(relative, code, {procinfo.ALIVE: True, procinfo.DEAD: False}.get(found))


def _runner(held, raw_ok: bool, task_dir: Path) -> str:
    """What is known of the run that took the lock: a key of `RUNNER_WORDS`."""
    if not raw_ok or not isinstance(held, dict) or type(held.get("pid")) is not int or held["pid"] <= 0:
        return "unreadable"
    if "task" in held and held["task"] != task_dir.name:
        return "other_task"
    pid, token = held["pid"], held.get("start")
    token = token if isinstance(token, str) and token else None
    if pid == os.getpid():
        return "this_process"
    if os.name == "posix":
        # The rule of earlier versions: a number the system no longer has is gone; one alive is the runner unless the
        # lock names its start time and the process with that number now has another one.
        if not _alive(pid):
            return "ended"
        return "pid_reused" if _recycled(pid, held) else "running"
    if token is None:
        return "no_identity"
    found = procinfo.state(pid, token)
    if found == procinfo.ALIVE:
        return "running"
    if found != procinfo.DEAD:
        return "unverified"
    return "pid_reused" if procinfo.identity(pid) is not None else "ended"


def _in_progress(task_dir: Path) -> bool:
    """Whether the task's state says a run or an agent call was going on: an unreadable state counts."""
    try:
        state = read_json(task_dir / "state.json")
    except (OSError, ValueError):
        return True
    if not isinstance(state, dict):
        return True
    if state.get("status") == "running":
        return True
    from . import execution  # lazily: only a check that found the runner gone reads the record
    try:
        record = execution.load(state)
    except execution.InvalidRecord:
        return True
    return record is not None and record.step is not None and record.step.uncertain is not None


def check_lock(task_dir: Path) -> LockCheck | None:
    """Whether the task lock is provably stale, read only (Phase 2.5, Step 15B.3); None when there is no lock.

    The one rule of `--unlock` (`TaskLock(force=True)`) and of the
    dashboard's diagnosis. It never removes, signals or opens anything for
    writing. In this order:

    1. Every process file of the task's runs (`runfiles.process_files`), by
       its identity and what holds it (`procinfo.tree_state`; without an
       identity the earlier rule, `may_run`, which on native Windows never
       shows a process gone). An unreadable one is METADATA_UNREADABLE.
    2. The run that took the lock, from what the lock names: unreadable, of
       another task or, on native Windows, without its start time, it is
       METADATA_UNREADABLE (never removed because a number is missing). On
       native Windows the run is gone only when the system has no process
       with its number or the process with that number has another start
       time (`procinfo.state`); access refused is not an answer. POSIX keeps
       the rule of earlier versions (`_alive`, `_recycled`).
    3. Removable only when the runner is shown gone and every recorded
       process is shown gone: VERIFIED_ENDED, IDENTITY_MISMATCH (its number
       is another program's now) or ORPHANED_LOCK (the state says a run or a
       call was going on: the next run reconciles it before any call).
    """
    file = task_dir / LOCK_NAME
    try:
        raw = file.read_bytes()
    except FileNotFoundError:
        return None
    except OSError:
        raw, held, raw_ok = b"", None, False  # a folder, or a file refused to this user: nothing it names is known
    else:
        try:
            held, raw_ok = json.loads(raw.decode("utf-8")), True
        except (UnicodeDecodeError, json.JSONDecodeError):
            held, raw_ok = None, False
    processes = tuple(_process_check(task_dir, entry) for entry in runfiles.process_files(task_dir / runfiles.RUNS))
    runner = _runner(held, raw_ok, task_dir)
    named = held if isinstance(held, dict) else {}
    run_id = named.get("run") if isinstance(named.get("run"), str) and RUN_ID.fullmatch(named["run"]) else None
    taken = named.get("time") if isinstance(named.get("time"), str) and len(named["time"]) <= 40 else None
    if runner in ("running", "this_process"):
        verdict = ACTIVE_RUN
    elif runner in ("unreadable", "other_task", "no_identity") \
            or any(item.code == PROCESS_UNREADABLE for item in processes):
        verdict = METADATA_UNREADABLE
    elif runner == "unverified" or any(item.running is not False for item in processes):
        verdict = PROCESS_TREE_UNCERTAIN
    elif _in_progress(task_dir):
        verdict = ORPHANED_LOCK
    else:
        verdict = IDENTITY_MISMATCH if runner == "pid_reused" else VERIFIED_ENDED
    return LockCheck(verdict, runner, run_id, taken, processes, verdict == ORPHANED_LOCK, raw)


def _note(task_dir: Path, held: bool) -> None:
    """Say in this process's attached marker, if it has one, whether it holds the task lock. Best effort, never fails.

    The dashboard tells from it a run that has released the lock and is
    ending from one that has not taken it yet (`runinfo.runtime`): before
    Step 15B.3 both were shown "Starting". It is display only.
    """
    marker = task_dir / MARKERS / f"{os.getpid()}.json"
    try:
        if not marker.is_file():
            return
        data = read_json(marker)
        if not isinstance(data, dict) or data.get("pid") != os.getpid():
            return
        save_json(marker, {**data, "lock": "held" if held else "released", "lock_at": now()})
    except (OSError, ValueError):
        pass


LOCK_BUSY = "Task is already running or the lock is stale. Check the process before using --unlock"


class TaskLock:
    """Single host lock; manual recovery after power loss with --unlock.

    The lock is created whole (Step 15B.3): written to a temporary file and
    then linked (POSIX) or renamed (native Windows, which refuses an
    existing name) into place, so that no reader ever sees it empty or half
    written. A filesystem without links falls back to the earlier exclusive
    create. `force` (`--unlock`) removes an existing lock only when
    `check_lock` shows it provably stale, under a mutex shared by every
    `--unlock` of the task, and only the very lock it checked; otherwise
    `UnlockRefused` says why and nothing is removed. Nothing removes a lock
    automatically.
    """

    def __init__(self, task_dir: Path, force: bool = False):
        self.path = task_dir / LOCK_NAME
        self.force = force
        self.owner = False
        self.recovered: LockCheck | None = None  # what `--unlock` found before it removed the lock

    def __enter__(self):
        if self.force and os.path.lexists(self.path):
            # Two --unlock at once would otherwise both remove "the stale lock", the second one the lock the
            # first had just taken: they take turns, and each checks the lock that is there when its turn comes.
            with FileMutex(self.path):
                check = check_lock(self.path.parent)
                if check is not None:
                    if not check.removable:
                        raise UnlockRefused(check)
                    try:
                        current = self.path.read_bytes()
                    except FileNotFoundError:
                        current = None  # its owner removed it meanwhile: nothing to remove
                    if current is not None and current != check.raw:
                        raise LockBusy("The task lock changed while it was checked: check it again")
                    if current is not None:
                        try:
                            _unshared(lambda: os.remove(self.path))  # only the very lock that was checked
                        except FileNotFoundError:
                            pass
                    self.recovered = check
                return self._take()
        return self._take()

    def _take(self):
        from . import process  # lazily: process imports this module lazily too
        run = process.run_id()
        # `start` identifies this process instance, so a recycled PID is not taken for the runner; `task` and `run`
        # name what the lock is of, for the diagnosis of `--unlock`.
        data = json.dumps({"pid": os.getpid(), "time": now(), "start": procinfo.identity(),
                           "task": self.path.parent.name, **({"run": run} if run else {})})
        fd, name = tempfile.mkstemp(prefix=".tmp-lock-", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            try:
                if os.name == "nt":
                    os.rename(name, self.path)  # refuses an existing name
                else:
                    os.link(name, self.path)    # refuses an existing name
            except FileExistsError as exc:
                raise LockBusy(LOCK_BUSY) from exc
            except OSError:
                if os.name == "nt":
                    raise
                self._exclusive(data)  # no links on this filesystem: the earlier exclusive create
                return self
        finally:
            if os.path.exists(name):
                os.unlink(name)
        self.owner = True
        _note(self.path.parent, True)
        return self

    def _exclusive(self, data: str) -> None:
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError as exc:
            raise LockBusy(LOCK_BUSY) from exc
        self.owner = True
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(data)
        _note(self.path.parent, True)

    def __exit__(self, *_):
        if self.owner:
            _unshared(lambda: self.path.unlink(missing_ok=True))
            self.owner = False
            _note(self.path.parent, False)


def may_run(recorded, pid: int, *, leader_only: bool = False) -> str | None:
    """Why the process a process file names, or what it started, may still run (fixed words); None once shown gone.

    A file without the identity of its process (every file before Phase 2.5
    Step 09, and every call that is not supervised) keeps the rule of earlier
    versions: its PID alone (`_alive`, always alive on native Windows), and
    on POSIX its process group too. A file with one is read by
    `procinfo.tree_state`. `leader_only` (the release of an attempt, which
    is the user's statement about the rest) asks only whether the process
    itself is shown gone and nothing of it is shown running.
    """
    recorded = recorded if isinstance(recorded, dict) else {}
    token = recorded.get("start")
    if not (isinstance(token, str) and token):
        if _alive(pid):
            return "process_running"
        if os.name == "posix" and not leader_only:
            group = procinfo.group_state(pid)
            if group != procinfo.DEAD:
                return "group_running" if group == procinfo.ALIVE else "group_unknown"
        return None
    found, why = procinfo.tree_state({**recorded, "pid": pid})
    if found == procinfo.DEAD or (leader_only and found == procinfo.UNKNOWN and why not in procinfo.LEADER_UNKNOWN):
        return None
    return why


def _recycled(pid: int, held: dict) -> bool:
    """POSIX: whether the lock's PID now belongs to another process than the runner that took the lock.

    Only when the lock names the runner's identity (`start`, since 0.2.0) and
    the process with that PID now has another one. Never on native Windows,
    where a stale lock still needs a person (Step 09 keeps that).
    """
    token = held.get("start") if isinstance(held, dict) else None
    return os.name == "posix" and pid != os.getpid() and isinstance(token, str) and bool(token) \
        and procinfo.state(pid, token) == procinfo.DEAD


def _alive(pid: int) -> bool:
    if pid == os.getpid():
        return True
    if os.name != "posix":
        # Cannot reliably determine liveness without optional dependencies on Windows.
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True
