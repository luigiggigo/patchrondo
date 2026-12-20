"""Application layer of the local interface: every operation the HTTP API exposes.

No HTTP here and no orchestration logic either: tasks are created by
`core.create_task`, runs are separate `patchrondo run` processes, and the
configuration is validated by `core.validate_config` before it is written. This
module adds what several projects and a browser need on top of the engine:
summaries, bounded file views, duplicate-start protection and process truth.
"""
from __future__ import annotations

from collections import OrderedDict
from contextlib import contextmanager
import copy
import json
import os
from pathlib import Path
import platform
import re
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from typing import NamedTuple

from . import __version__, acceptance as criteria, activity, agents, bundle, doctor, environment, evidence, provenance, providers, rag
from . import control, execreport, execution, firstcommit, picker, recovery, repair, runfiles, runinfo, sessions, streams, verification
from .commands import join_command, split_command
from .core import (DRAFT_FOLDER, TASK_OVERRIDES, VALID_AGENTS, WORKFLOW_LIMITS, AcceptanceRefused, attach_evidence, config,
                   create_task, decide_authorization, effective_config, gate_currency, preflight, recheck_acceptance,
                   record_environment, refresh_agent_settings, resume_outlook, validate_config, validate_overrides)
from .gitops import fingerprint
from .storage import FileMutex, LockBusy, TaskLock, now, private_dir, read_json, save_json
from .workspace import NotFound, Project, Workspace

TASK_ID = re.compile(r"T-[a-f0-9]{12}")
RUN_LOG = "ui-run.log"
STARTUP_GRACE_SECONDS = 1.5
TEXT_LIMIT = 200_000
CHUNK_LIMIT = 256_000
DIFF_LIMIT = 400_000
UNTRACKED_FILES = 60
UNTRACKED_BYTES = 64_000
# Directory containing the imported package, so child runs work without installation.
PACKAGE_ROOT = str(Path(__file__).resolve().parents[1])
SUMMARY_FIELDS = ("id", "title", "status", "phase", "iteration", "developer", "reviewer",
                  "created_at", "updated_at")
DOCUMENTS = {"task": "task.md", "handoff": "handoff.md", "feedback": "feedback.md", "report": "report.md"}
LOG_SUFFIXES = (".log", ".md", ".txt")
ATTEMPT_LABELS = {"develop": "development", "review": "review"}
CONFIG_SECTIONS = ("workflow", "tests", "rag", "recovery", "agents", "execution")
WORKFLOW_FIELDS = ("max_iterations", "agent_timeout_seconds", "test_timeout_seconds", "claude_max_turns",
                   "allow_no_changes")
RAG_LIMITS = {"max_chunks": (1, 50), "max_chars": (1000, 100000)}
REPO_TTL_SECONDS = 30
PROVIDER_TTL_SECONDS = 300
CAPABILITY_TTL_SECONDS = 3600  # what a CLI offers is asked again after this long, or when the user refreshes
VERIFY_TIMEOUT_SECONDS = 180
QUICK_TITLE = 80
ENVIRONMENT_FIELDS = ("status", "stage", "error_kind", "cause", "message", "provider", "repair", "repair_available",
                      "repair_applied", "requires_user_action", "checked_at")
CONFIRMABLE_REPAIRS = {"git_trust", "acl_write"}  # repairs that are a decision of the user and never run unattended
EVIDENCE_PAGE = 50          # records of one page of the evidence explorer
EVIDENCE_PAGE_LIMIT = 200
EXPORTS_AT_ONCE = 2         # evidence bundles built at the same time; each is held in memory, within `bundle`'s limits
SEARCH_LIMIT = 80
# Why a saved gate does not, or may not, describe the task as it is now (`App._freshness`), for people.
FRESHNESS = {
    "LEDGER_CHANGED": "Evidence was recorded or invalidated after this evaluation was saved",
    "WORKSPACE_CHANGED": "The task's files changed after this evaluation was saved",
    "CONFIGURATION_CHANGED": "The configured checks, the inputs they declare or a protection switch changed after this "
                             "evaluation was saved",
    "EVIDENCE_OUTDATED": "A file that evidence refers to, or an input a check declares, changed after this evaluation was saved",
    "FILES_NOT_COMPARED": "This evaluation was made without the task's files, so it says nothing about them",
    "FINGERPRINT_UNAVAILABLE": "The task's files could not be read to compare them with this evaluation",
    "WORKTREE_MISSING": "The task's worktree was not found",
    "CONFIGURATION_UNREADABLE": "The project's configuration cannot be read, so the checks cannot be compared",
}


class RunsAtExit(NamedTuple):
    active: list[subprocess.Popen]
    pending: int  # run starts still in progress when the wait timed out

    @property
    def any(self) -> bool:
        return bool(self.active or self.pending)


class Conflict(Exception):
    """The requested action does not fit the current state."""


class StopRefused(Conflict):
    """A stop that was not requested, or that the run refused (Step 15B.2): `reason` is a code of `control.WHY`."""

    def __init__(self, reason: str):
        super().__init__(control.WHY.get(reason, "The stop was refused"))
        self.reason = reason


def _unverified(path: Path, runtime: dict) -> str:
    """What a person has to check before an unverifiable process stops counting as attached (no process number here:
    each marker file in the folder named holds its own)."""
    count = runtime["unverified"]
    return (f"{count} recorded process{'es' if count != 1 else ''}: stop it if it is a PatchRondo run; if it is not, "
            f"or it is gone, delete its marker file in {path / runinfo.MARKERS}")


# Details of saved events that name a process number (before Step 15B.3): kept in `state.json`, never sent to the page.
PRIVATE_EVENT_DETAILS = frozenset({"supervisor_pid"})


def _public_event(entry):
    """An event as the page gets it: without the process numbers older versions saved in some."""
    if not isinstance(entry, dict) or not PRIVATE_EVENT_DETAILS & entry.keys():
        return entry
    return {key: value for key, value in entry.items() if key not in PRIVATE_EVENT_DETAILS}


def _public_state(state: dict) -> dict:
    """A copy of a task's state for the page, its events through `_public_event`; `state.json` keeps what it saved."""
    history = state.get("history")
    if not isinstance(history, list) or all(_public_event(entry) is entry for entry in history):
        return state
    return {**state, "history": [_public_event(entry) for entry in history]}


def _text(path: Path, tail: bool = False) -> str | None:
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
    return text[-TEXT_LIMIT:] if tail else text[:TEXT_LIMIT]


RACY_NANOSECONDS = 2_000_000_000


def _signature(path: Path) -> tuple[int, int, int] | None:
    try:
        info = path.stat()
    except OSError:
        return None
    return info.st_mtime_ns, info.st_size, info.st_ino


def _settled(signature: tuple[int, int, int]) -> bool:
    """Whether a cached read of this file can be trusted while its signature stays the same.

    A file written twice within the timestamp granularity of its filesystem can
    keep its time and size, so a file modified in the last two seconds is read
    again instead.
    """
    return signature[0] < time.time_ns() - RACY_NANOSECONDS


def _git(root: Path, *args: str, limit: int = 0, timeout: int = 20) -> tuple[str, bool]:
    """Read-only Git output for display: (text, truncated).

    Never takes optional locks and never starts a file-system monitor program
    named by the repository's configuration.
    """
    command = ["git", "--no-optional-locks", "-c", "core.quotepath=false", "-c", "core.fsmonitor=false",
               "-C", str(root), *args]
    if not limit:
        try:
            done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout, check=False)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("Git did not answer in time") from exc
        if done.returncode:
            message = done.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"Git: {message or 'command failed'}")
        return done.stdout.decode("utf-8", errors="replace").rstrip("\r\n"), False
    # A diff can be arbitrarily large: read what is shown, then stop the command.
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as process:
        timer = threading.Timer(timeout, process.kill)
        timer.start()
        try:
            data = process.stdout.read(limit + 1)
        finally:
            timer.cancel()
            process.kill()
    return data[:limit].decode("utf-8", errors="replace").rstrip("\r\n"), len(data) > limit


def repository_state(root: Path) -> dict:
    """Branch, head and cleanliness of a repository, for display and for the new-task check."""
    info = {"branch": None, "head": None, "dirty": None, "error": None}
    try:
        info["branch"] = _git(root, "rev-parse", "--abbrev-ref", "HEAD")[0] or None
        info["head"] = _git(root, "rev-parse", "--short", "HEAD")[0] or None
        info["dirty"] = bool(_git(root, "status", "--porcelain")[0])
    except (OSError, RuntimeError) as exc:
        info["error"] = str(exc)[:300]
    return info


def inspect_repository(workspace: Workspace, raw) -> dict:
    """Validate a path chosen in the interface before it is registered. Runs Git read-only."""
    result = {"path": None, "root": None, "is_root": False, "name": None, "branch": None, "head": None,
              "dirty": None, "registered": None, "ok": False, "problems": [], "warnings": [], "first_commit": None}
    if not isinstance(raw, str) or not raw.strip():
        result["problems"].append("Enter the path of a local Git repository")
        return result
    path = Path(raw.strip()).expanduser()
    if not path.is_absolute():
        result["problems"].append("Use an absolute path")
        return result
    try:
        path = path.resolve()
    except OSError as exc:
        result["problems"].append(f"That path cannot be read: {exc}")
        return result
    result["path"] = str(path)
    if not path.is_dir():
        result["problems"].append("That folder does not exist")
        return result
    try:
        root = Path(_git(path, "rev-parse", "--show-toplevel")[0]).resolve()
    except (OSError, RuntimeError):
        result["problems"].append("That folder is not inside a Git repository. Run git init and make a first "
                                  "commit, or choose another folder")
        result["first_commit"] = firstcommit.offer(str(path), workspace.root)
        return result
    result.update(root=str(root), is_root=root == path, name=root.name or "Project")
    if root != path:
        result["problems"].append("That folder is inside a repository. Use the repository root instead")
        return result
    state = repository_state(root)
    result.update(branch=state["branch"], head=state["head"], dirty=state["dirty"])
    if state["head"] is None:
        result["problems"].append("The repository has no commits yet. Make a first commit: tasks start from it")
        result["first_commit"] = firstcommit.offer(str(path), workspace.root)
    if workspace.root == root or workspace.root.is_relative_to(root):
        result["problems"].append("PatchRondo keeps its private state inside this repository; choose another "
                                  "repository or start PatchRondo with another --home")
    for project in workspace.projects():
        repo = project.repository
        if repo and Path(repo).resolve() == root:
            result["registered"] = project.name
            result["problems"].append(f'This repository is already registered as "{project.name}"')
    if state["dirty"]:
        result["warnings"].append("There are uncommitted changes. Commit or stash them before creating a task")
    result["ok"] = not result["problems"]
    return result


def first_commit_plan(workspace: Workspace, payload: dict) -> dict:
    """The files a first commit of this folder would hold, for the user to review. Writes nothing."""
    return firstcommit.plan(payload.get("path"), workspace.root)


def first_commit(workspace: Workspace, payload: dict) -> dict:
    """Make the repository and the first commit the user reviewed; the answer is the folder inspected again."""
    try:
        path = firstcommit.make(payload.get("path"), workspace.root, payload.get("digest"),
                                payload.get("name"), payload.get("email"))
    except firstcommit.Changed as exc:
        raise Conflict(str(exc)) from exc
    return inspect_repository(workspace, str(path))


def pick_folder(folders: picker.Picker, payload: dict) -> dict:
    """Open the system's folder dialog (`path`: where it starts), or ask the one open for its answer (`id`).

    The answer is `picked` with an absolute folder, `cancelled`, `unavailable`
    (the page then lists folders itself), `failed`, or `open` with the ID to
    ask again: no request waits longer than `picker.WAIT_SECONDS`.
    """
    if set(payload) - {"path", "id"} or ("path" in payload and "id" in payload):
        raise ValueError("Send either path (to open the dialog) or id (to ask for its answer)")
    if "id" in payload:
        try:
            return folders.wait(payload["id"])
        except LookupError as exc:
            raise NotFound(str(exc)) from exc
    return folders.open(payload.get("path"))


def browse(raw) -> dict:
    """List the sub-folders of one local folder for the folder picker. Names only, never file contents."""
    if raw is None or raw == "":
        base = Path.home()
    elif isinstance(raw, str):
        base = Path(raw).expanduser()
    else:
        raise ValueError("path must be text")
    if not base.is_absolute():
        raise ValueError("Use an absolute path")
    base = base.resolve()
    if not base.is_dir():
        raise FileNotFoundError("That folder does not exist")
    entries, truncated = [], False
    try:
        with os.scandir(base) as scan:
            for entry in sorted(scan, key=lambda item: item.name.casefold()):
                try:
                    if entry.name.startswith(".") or not entry.is_dir():
                        continue
                except OSError:
                    continue
                if len(entries) >= 500:
                    truncated = True
                    break
                entries.append({"name": entry.name, "path": str(base / entry.name),
                                "repo": os.path.exists(os.path.join(entry.path, ".git"))})
    except PermissionError as exc:
        raise ValueError("That folder cannot be read") from exc
    roots = [str(Path.home())]
    if os.name == "nt":
        roots += [f"{letter}:\\" for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.exists(f"{letter}:\\")]
    else:
        roots.append("/")
    return {"path": str(base), "parent": str(base.parent) if base.parent != base else None,
            "repo": (base / ".git").exists(), "entries": entries, "truncated": truncated, "roots": roots}


class Providers:
    """Cached CLI status. Checks run in a background thread and never call a model."""

    def __init__(self, cwd: Path, on_change=None):
        self.cwd, self.on_change = cwd, on_change
        self.lock = threading.Lock()
        self.data: dict | None = None
        self.system: dict | None = None
        self.checked_at: str | None = None
        self.checked_monotonic = 0.0
        self.checking = False
        # What each CLI says it offers (`doctor.discover`): kept here for the agent settings, not sent with the status.
        self.capabilities: dict[str, dict | None] = {}
        self._asked: dict[str, tuple] = {}
        self.force = False

    def view(self, refresh: bool = False) -> dict:
        with self.lock:
            stale = self.data is None or time.monotonic() - self.checked_monotonic > PROVIDER_TTL_SECONDS
            if (refresh or stale) and not self.checking:
                self.checking = True
                self.force = self.force or refresh
                threading.Thread(target=self._check, name="patchrondo-providers", daemon=True).start()
            return {"checking": self.checking, "checked_at": self.checked_at, "providers": self.data,
                    "system": self.system}

    def _discover(self, name: str, status: dict, cwd: Path, force: bool) -> dict | None:
        key = (status.get("path"), status.get("version"))
        known = self._asked.get(name)
        if known and known[0] == key and not force and time.monotonic() - known[1] < CAPABILITY_TTL_SECONDS:
            return known[2]
        try:
            found = doctor.discover(status, cwd)
        except Exception:  # noqa: BLE001 - not knowing what a CLI offers never breaks its status
            found = None
        self._asked[name] = (key, time.monotonic(), found)
        return found

    def _check(self) -> None:
        cwd = self.cwd if self.cwd.is_dir() else Path.home()
        with self.lock:
            force, self.force = self.force, False
        try:
            data = {name: dict(status) for name, status in doctor.check_all(cwd).items()}
        except Exception as exc:  # noqa: BLE001 - shown in the interface instead of killing the thread
            data = {name: {"name": name, "label": spec["label"], "installed": None, "path": None, "version": None,
                           "authenticated": None, "auth_method": None, "warning": f"Check failed: {exc}",
                           "hint": spec["install"], "login_command": spec["login"], "docs": spec["docs"]}
                    for name, spec in doctor.PROVIDERS.items()}
        capabilities = {}
        for name, status in data.items():
            given = status.pop("capabilities", None)  # a scripted status may say what its CLI offers
            capabilities[name] = given if isinstance(given, dict) else self._discover(name, status, cwd, force)
        try:
            system = environment.system()
        except Exception:  # noqa: BLE001 - the indicator shows "unknown" instead of killing the thread
            system = None
        with self.lock:
            self.data, self.system, self.capabilities = data, system, capabilities
            self.checked_at, self.checked_monotonic = now(), time.monotonic()
            self.checking = False
        if self.on_change:
            self.on_change()


class App:
    def __init__(self, root: Path, run_command=None):
        self.ws = Workspace(root)
        self.run_command = run_command or self._run_command
        self.children: dict[tuple[str, str], list[subprocess.Popen]] = {}
        self.closing = False
        self.starting = 0
        self.starting_tasks: set[tuple[str, str]] = set()
        self.runs = threading.Condition()  # guards children, closing, starting and starting_tasks
        self.changed = threading.Event()  # set by writes here so the live stream scans at once
        self.providers = Providers(self.ws.root, on_change=self.changed.set)
        self.environment = environment.Manager()  # checks and repairs asked for from the interface
        self.picker = picker.Picker()  # the system's folder dialog of the Add project form
        self._cache_lock = threading.Lock()
        self._states: dict[Path, tuple] = {}
        self._judged: dict[Path, tuple] = {}  # task folder: (signatures of state.json and the ledger, counts, settled)
        self._indexed: dict[Path, tuple] = {}  # task folder: (signatures, ledger as read, ledger as proof, validity rows, settled)
        self._exports = threading.BoundedSemaphore(EXPORTS_AT_ONCE)
        self._prints: dict[Path, dict] = {}  # worktree: the last fingerprint taken for a view, and the requests it may answer
        self._print_ticket = 0
        self._configs: dict[str, tuple] = {}
        self._repos: dict[str, tuple[float, dict]] = {}
        self._index_jobs: dict[str, dict] = {}
        self._requests: OrderedDict[str, dict] = OrderedDict()
        self._request_lock = threading.Lock()

    # --- helpers --------------------------------------------------------------------

    def once(self, request_id, action):
        """Run `action` once per client-supplied request ID, so a repeated request cannot create twice."""
        if not isinstance(request_id, str) or not 8 <= len(request_id) <= 64:
            return action()
        with self._request_lock:
            entry = self._requests.get(request_id)
            if entry is None:
                entry = self._requests[request_id] = {"lock": threading.Lock()}
                while len(self._requests) > 256:
                    self._requests.popitem(last=False)
        with entry["lock"]:
            if "result" not in entry:
                entry["result"] = action()  # a failure stores nothing, so the request can be retried
            return entry["result"]

    def platform(self) -> dict:
        release = platform.release().lower()
        return {"system": platform.system(), "posix": os.name == "posix",
                "wsl": "microsoft" in release or "wsl" in release,
                "stop_supported": os.name == "posix" or control.enabled(), "unlock_supported": os.name == "posix",
                "python": platform.python_version()}

    def _state(self, file: Path) -> dict | None:
        signature = _signature(file)
        if signature is None:
            return None
        with self._cache_lock:
            cached = self._states.get(file)
        if cached and cached[0] == signature and cached[2]:
            return cached[1]
        try:
            state = read_json(file)
        except (OSError, ValueError):
            return None  # being replaced atomically: the next scan reads it
        if not isinstance(state, dict):
            return None
        with self._cache_lock:
            self._states[file] = (signature, state, _settled(signature))
        return state

    def _owned(self, key: tuple[str, str]) -> list[subprocess.Popen]:
        with self.runs:
            return list(self.children.get(key, ()))

    def task_path(self, project: Project, task_id) -> Path:
        if not isinstance(task_id, str) or not TASK_ID.fullmatch(task_id):
            raise FileNotFoundError("Task not found")
        path = project.home / "tasks" / task_id
        if not (path / "state.json").is_file():
            raise FileNotFoundError("Task not found")
        return path

    # --- configuration --------------------------------------------------------------

    def _config(self, project: Project) -> tuple[dict | None, str | None]:
        """Validated project configuration, cached until the file changes."""
        signature = _signature(project.home / "config.json")
        with self._cache_lock:
            cached = self._configs.get(project.id)
        if cached and cached[0] == signature and cached[3]:
            return cached[1], cached[2]
        try:
            cfg, error = config(project.home), None
        except (OSError, ValueError, RuntimeError, KeyError) as exc:
            cfg, error = None, str(exc)
        with self._cache_lock:
            self._configs[project.id] = (signature, cfg, error, signature is not None and _settled(signature))
        return cfg, error

    @staticmethod
    def _compact(cfg: dict) -> dict:
        tests, workflow = cfg["tests"], cfg["workflow"]
        return {"tests_enabled": tests["enabled"], "trust_acknowledged": tests["trust_acknowledged"],
                "test_commands": len(verification.checks(cfg)),
                "max_iterations": workflow["max_iterations"],
                "agent_timeout_seconds": workflow["agent_timeout_seconds"],
                "test_timeout_seconds": workflow["test_timeout_seconds"],
                "rag_enabled": cfg["rag"]["enabled"], "recovery_enabled": cfg["recovery"]["enabled"],
                "agents": dict(cfg.get("agents") or {})}

    def config_view(self, project: Project) -> dict:
        """Everything the settings pages edit, with the limits the engine enforces."""
        cfg = config(project.home)
        tests = cfg["tests"]
        commands = [cmd for cmd in tests.get("commands") or []
                    if isinstance(cmd, list) and all(isinstance(part, str) for part in cmd)]
        return {
            "repository": cfg["repository"],
            "workflow": {field: cfg["workflow"][field] for field in WORKFLOW_FIELDS},
            "tests": {"enabled": tests["enabled"], "trust_acknowledged": tests["trust_acknowledged"],
                      "commands": commands, "command_lines": [join_command(cmd) for cmd in commands]},
            "rag": dict(cfg["rag"]),
            "recovery": dict(cfg["recovery"]),
            "agents": dict(cfg.get("agents") or {}),
            "limits": {"workflow": {key: list(value) for key, value in WORKFLOW_LIMITS.items()},
                       "rag": {key: list(value) for key, value in RAG_LIMITS.items()},
                       "recovery": {key: list(value) for key, value in recovery.LIMITS.items()}},
            "quoting": "windows" if os.name == "nt" else "posix",
            "execution": self._execution_settings(cfg),
        }

    @staticmethod
    def _execution_settings(cfg: dict) -> dict:
        """The project's `execution` section for Settings (Phase 2.5, Step 14): as saved, as validated, and the limits
        of every named profile to compare. Read only; `validate_config` (`execution.settings_of`) accepted the section,
        and judges every save of it again. A task keeps the policy it was bound to: nothing here reaches one."""
        raw = cfg.get(execution.KEY)
        settings = execution.settings_of(cfg) or execution.ExecutionSettings.parse({"enabled": False})  # its defaults
        return {
            "present": execution.KEY in cfg, "section": copy.deepcopy(raw) if isinstance(raw, dict) else None,
            "enabled": settings.enabled, "profile": None if settings.profile is None else str(settings.profile),
            "adaptive": settings.adaptive, "checkpoint_resume": settings.checkpoint_resume,
            "native_resume": settings.native_resume, "no_progress_windows": settings.no_progress_windows,
            "limits": None if settings.limits is None else settings.limits.to_dict(),
            "explicit": sorted(f"{scale}.{role + '.' if role else ''}{unit}" for scale, role, unit in settings.explicit),
            "profiles": {str(name): execution.ExecutionLimits.of(table).to_dict() for name, table in execution.PROFILES.items()},
            "bounds": {"no_progress_windows": list(execution.NO_PROGRESS_WINDOWS),
                       "limits": {f"{scale}.{unit}": [1, high] for (scale, unit), high in execution.HARD_LIMITS.items()}},
            # Native session resume is never used for a real CLI before the validation with real providers: Settings
            # offers no control for it while no provider is validated, and keeps what config.json says.
            "native_resume_available": bool(sessions.VALIDATED_PROVIDERS),
        }

    def update_config(self, project: Project, patch: dict) -> dict:
        """Apply edited sections to a project's config.json: validate the candidate, then write it atomically."""
        unknown = sorted(set(patch) - set(CONFIG_SECTIONS))
        if unknown:
            raise ValueError(f"Unknown configuration section: {', '.join(unknown)}")
        file = project.home / "config.json"
        with FileMutex(file):
            raw = read_json(file)
            if not isinstance(raw, dict):
                raise ValueError("The saved configuration is not a JSON object")
            current = validate_config(copy.deepcopy(raw), project.home)
            candidate = copy.deepcopy(raw)
            for section in ("workflow", "rag", "recovery"):
                values = patch.get(section)
                if values is None:
                    continue
                if not isinstance(values, dict):
                    raise ValueError(f"{section} must be a JSON object")
                allowed = set(WORKFLOW_FIELDS) if section == "workflow" else set(current[section])
                extra = sorted(set(values) - allowed)
                if extra:
                    raise ValueError(f"Unknown {section} setting: {', '.join(extra)}")
                # Start from the values in effect, so a section missing in an older file is written whole.
                candidate[section] = {**current[section], **values}
            if patch.get("tests") is not None:
                candidate["tests"] = self._tests_section(patch["tests"])
            if "agents" in patch:
                agents = patch["agents"]
                if agents is None or agents == {}:
                    candidate.pop("agents", None)  # inherit the global defaults again
                elif not isinstance(agents, dict):
                    raise ValueError("agents must be a JSON object")
                else:
                    candidate["agents"] = {key: value for key, value in agents.items() if value is not None}
            if "execution" in patch:
                # The whole section, as Settings sends it: what it does not name is not kept from an earlier save.
                # Judged by `execution.settings_of` through `validate_config` below, never here; a task already
                # bound to a policy keeps it, so this applies to tasks recorded afterwards only.
                section = patch["execution"]
                if not isinstance(section, dict):
                    raise ValueError("execution must be a JSON object: the whole section")
                candidate["execution"] = copy.deepcopy(section)
            validate_config(copy.deepcopy(candidate), project.home)  # nothing invalid reaches the disk
            save_json(file, candidate)
        self.changed.set()
        return self.config_view(project)

    @staticmethod
    def _tests_section(values) -> dict:
        """Test settings always arrive whole: consent is never inherited from a previous save."""
        if not isinstance(values, dict) or set(values) != {"enabled", "trust_acknowledged", "commands"}:
            raise ValueError("tests must contain exactly enabled, trust_acknowledged and commands")
        enabled, trust, lines = values["enabled"], values["trust_acknowledged"], values["commands"]
        if type(enabled) is not bool or type(trust) is not bool:
            raise ValueError("enabled and trust_acknowledged must be booleans")
        if not isinstance(lines, list) or not all(isinstance(line, str) for line in lines):
            raise ValueError("commands must be a list of strings")
        return {"enabled": enabled, "trust_acknowledged": trust,
                "commands": [split_command(line) for line in lines if line.strip()]}

    # --- projects -------------------------------------------------------------------

    def _repo(self, project: Project, repository: str | None, refresh: bool = False) -> dict:
        if not repository:
            return {"branch": None, "head": None, "dirty": None, "error": "No repository configured"}
        with self._cache_lock:
            cached = self._repos.get(project.id)
        if cached and not refresh and time.monotonic() - cached[0] < REPO_TTL_SECONDS:
            return cached[1]
        root = Path(repository)
        info = repository_state(root) if root.is_dir() else {
            "branch": None, "head": None, "dirty": None, "error": "The repository folder was not found"}
        with self._cache_lock:
            self._repos[project.id] = (time.monotonic(), info)
        return info

    def project_info(self, project: Project, refresh: bool = False) -> dict:
        cfg, error = self._config(project)
        repository = cfg["repository"] if cfg else project.repository
        return {"id": project.id, "name": project.name, "home": str(project.home), "origin": project.origin,
                "added_at": project.added_at, "repository": repository,
                "config": self._compact(cfg) if cfg else None, "config_error": error,
                "repo": self._repo(project, repository, refresh), "index": self.index_status(project, light=True)}

    def project_detail(self, project: Project) -> dict:
        info = self.project_info(project, refresh=True)
        try:
            info["settings"] = self.config_view(project)
        except (OSError, ValueError, RuntimeError, KeyError):
            info["settings"] = None
        info["index"] = self.index_status(project)
        return info

    def add_project(self, payload: dict) -> dict:
        path, name = payload.get("path"), payload.get("name")
        if not isinstance(path, str) or not path.strip():
            raise ValueError("path must be the absolute path of a Git repository")
        if not Path(path.strip()).expanduser().is_absolute():
            raise ValueError("Use an absolute path")

        def create() -> dict:
            project = self.ws.add(Path(path.strip()), name if name else None)
            self.changed.set()
            return self.project_info(project, refresh=True)

        return self.once(payload.get("request_id"), create)

    def import_project(self, payload: dict) -> dict:
        home, name = payload.get("home"), payload.get("name")
        if not isinstance(home, str) or not home.strip() or not Path(home.strip()).expanduser().is_absolute():
            raise ValueError("home must be the absolute path of an existing PatchRondo state directory")
        project = self.ws.import_home(Path(home.strip()), name if name else None)
        self.changed.set()
        info = self.project_info(project, refresh=True)
        info["tasks"] = len(list(project.home.glob("tasks/T-*/state.json")))
        return info

    def rename_project(self, project: Project, payload: dict) -> dict:
        if set(payload) - {"name"}:
            raise ValueError("Only the display name of a project can be changed here")
        renamed = self.ws.rename(project.id, payload.get("name"))
        self.changed.set()
        return self.project_info(renamed)

    def remove_project(self, project: Project) -> dict:
        """Forget a project. Refused while one of its tasks has a lock or an attached process.

        A recorded process that cannot be verified counts as attached: the
        project would disappear from the interface while it may still retry.
        """
        for file in project.home.glob("tasks/T-*/state.json"):
            state = self._state(file) or {}
            task_id = file.parent.name
            runtime = runinfo.runtime(file.parent, state, self._owned((project.id, task_id)))
            if runtime["active"]:
                raise Conflict(f"Task {task_id} is running or waiting; stop it or let it finish first")
            if runtime["unverified"]:
                raise Conflict(f"Task {task_id} has a recorded process that this computer cannot verify "
                               f"({_unverified(file.parent, runtime)}); the project stays until that is settled")
        try:
            self.ws.remove(project.id)
        except RuntimeError as exc:
            raise Conflict(str(exc)) from exc
        self.changed.set()
        return {"removed": project.id, "kept": {"repository": project.repository, "state": str(project.home)}}

    # --- settings -------------------------------------------------------------------

    def update_settings(self, patch: dict) -> dict:
        settings = self.ws.update_settings(patch)
        self.changed.set()
        return settings

    # --- agent settings -------------------------------------------------------------

    def _agent_scope(self, project_id, task_id):
        """What a request about agent settings is about: (level, project, task path, configuration, state)."""
        if task_id and not project_id:
            raise ValueError("A task is named together with its project")
        project = self.ws.get(project_id) if project_id else None
        path = self.task_path(project, task_id) if task_id else None
        cfg = config(project.home) if project else None
        state = read_json(path / "state.json") if path else None
        return ("task" if path else "project" if project else "global"), project, path, cfg, state

    @staticmethod
    def _agent_layers(level: str, store: dict, cfg: dict | None, state: dict | None) -> tuple[list, list[str]]:
        """The levels up to `level`, and what is wrong with those that cannot be read (they count as empty)."""
        found, problems = [("global", store["settings"])], []
        for name, holder in (("project", cfg), ("task", state)):
            if holder is None:
                break
            try:
                found.append((name, agents.clean_layer(holder.get("agent_settings"))))
            except ValueError as exc:
                found.append((name, {}))
                problems.append(f"The agent settings saved with the {name} cannot be used: {exc}")
        return found[:agents.LEVELS.index(level) + 1], problems

    @staticmethod
    def _command_preview(provider: str, role: str, values: dict, cfg: dict | None, state: dict | None) -> dict:
        """The command a step would be started with, for reading only: placeholders stand for what a run fills in."""
        try:
            argv = agents.command(provider, role, values, live=streams.enabled() and values.get("live_activity") is not False,
                                  workspace=state["worktree"] if state else "<task copy>",
                                  turns=cfg["workflow"]["claude_max_turns"] if cfg else 12,
                                  schema="<review schema>", last_message=f"<run>/{role}.last-message.txt")
        except agents.CapabilityRefused as exc:
            return {"argv": [], "line": str(exc)}
        return agents.preview(argv)

    def _known(self) -> tuple[dict, dict]:
        with self.providers.lock:
            return dict(self.providers.data or {}), dict(self.providers.capabilities)

    def agents_view(self, project_id=None, task_id=None) -> dict:
        """Everything the Agents page shows for one level: both roles, both providers, values and where they come from."""
        level, project, path, cfg, state = self._agent_scope(project_id, task_id)
        store = agents.read_store(self.ws.root)
        layers, problems = self._agent_layers(level, store, cfg, state)
        available = agents.presets(store)
        statuses, capabilities = self._known()
        defaults = self.ws.settings()["defaults"]
        roles = {}
        for role in agents.ROLES:
            chosen = (cfg or {}).get("agents") or {}
            if state is not None:
                provider, source = state.get(role), "task"
            elif chosen.get(role):
                provider, source = chosen[role], "project"
            else:
                provider, source = defaults[role], "global"
            blocks = {}
            for name in agents.PROVIDERS:
                resolved, outer = agents.resolve(name, role, layers), agents.resolve(name, role, layers[:-1])
                blocks[name] = {"own": ((layers[-1][1].get(role) or {}).get(name)) or {}, "values": resolved["values"],
                                # What this level would have without its own block: the values a reset goes back to.
                                "inherited": {"values": outer["values"], "sources": outer["sources"]},
                                "sources": resolved["sources"], "preset": agents.preset_of(name, resolved["values"], available),
                                "risks": agents.risks(name, role, resolved["values"]),
                                "preview": self._command_preview(name, role, resolved["values"], cfg, state)}
            roles[role] = {"provider": provider, "provider_source": source, "blocks": blocks,
                           "provider_own": chosen.get(role) if level == "project" else provider if level == "global" else None}
        described = {}
        for name in agents.PROVIDERS:
            offered = capabilities.get(name) or {}
            described[name] = {"status": statuses.get(name), "catalog": agents.catalog(name, offered, store),
                               "profiles": offered.get("profiles") or [], "discovered": bool(offered.get("flags")),
                               "notes": offered.get("notes") or [],
                               "schema": {role: agents.schema(name, role, offered) for role in agents.ROLES}}
        running = None
        if path is not None:
            running = runinfo.runtime(path, state, self._owned((project.id, task_id)))["lock"] is not None
        return {"level": level, "project": project.id if project else None, "task": task_id,
                "task_title": state.get("title") if state else None, "task_status": state.get("status") if state else None,
                "locked": bool(running) or (state or {}).get("status") in {"done", "blocked"},
                "categories": [list(pair) for pair in agents.CATEGORIES], "providers": described, "presets": available,
                "roles": roles, "problems": problems, "checking": self.providers.checking,
                "checked_at": self.providers.checked_at}

    def agents_save(self, payload: dict) -> dict:
        """Replace the settings one level keeps for a role, and optionally who plays the role at that level.

        `blocks` maps a provider to its whole block at this level: a key left
        out inherits, `null` asks for the default. Everything is validated
        before anything is written; an option that widens what the developer
        can touch needs `risk_acknowledged: true` in the same block.
        """
        unknown = sorted(set(payload) - {"project", "task", "role", "provider", "blocks"})
        if unknown:
            raise ValueError(f"Unknown field: {', '.join(unknown)}")
        role, blocks = payload.get("role"), payload.get("blocks", {})
        if role not in agents.ROLES:
            raise ValueError("role must be developer or reviewer")
        if not isinstance(blocks, dict) or set(blocks) - set(agents.PROVIDERS):
            raise ValueError("blocks may only contain claude and codex")
        level, project, path, cfg, _ = self._agent_scope(payload.get("project"), payload.get("task"))
        clean = {name: agents.clean_block(name, role, block) for name, block in blocks.items()}
        for name, block in clean.items():
            agents.check_folders(name, role, block, private=(self.ws.root, *([project.home] if project else [])),
                                 repository=Path(cfg["repository"]) if cfg else None)
        provider = payload.get("provider")
        if "provider" in payload and (level == "task" or not (provider in VALID_AGENTS or (provider is None and level == "project"))):
            raise ValueError("The agents of a task are chosen when it is created" if level == "task"
                             else "provider must be claude or codex" + (", or null to use the global default" if level == "project" else ""))

        def merged(layer) -> dict:
            layer = copy.deepcopy(layer) if isinstance(layer, dict) else {}
            for name, block in clean.items():
                layer.setdefault(role, {})[name] = block
            return agents.clean_layer(layer)

        if level == "global":
            agents.update_store(self.ws.root, lambda store: store.__setitem__("settings", merged(store["settings"])))
            if "provider" in payload:
                self.ws.update_settings({"defaults": {role: provider}})
        elif level == "project":
            file = project.home / "config.json"
            with FileMutex(file):
                candidate = read_json(file)
                if not isinstance(candidate, dict):
                    raise ValueError("The saved configuration is not a JSON object")
                layer = merged(candidate.get("agent_settings"))
                candidate.pop("agent_settings", None)
                if layer:
                    candidate["agent_settings"] = layer
                if "provider" in payload:
                    chosen = {key: value for key, value in (candidate.get("agents") or {}).items() if key != role}
                    if provider:
                        chosen[role] = provider
                    candidate.pop("agents", None)
                    if chosen:
                        candidate["agents"] = chosen
                validate_config(copy.deepcopy(candidate), project.home)  # nothing invalid reaches the disk
                save_json(file, candidate)
        else:
            with self.run_slot((project.id, payload["task"])):  # no run of this task starts while its settings change
                held = TaskLock(path)  # and none is running: a step never sees its task's settings change under it
                try:
                    with held:
                        state = read_json(path / "state.json")
                        if state.get("status") in {"done", "blocked"}:
                            raise Conflict(f"Task is {state['status']}: its settings are no longer used")
                        layer = merged(state.get("agent_settings"))
                        state.pop("agent_settings", None)
                        if layer:
                            state["agent_settings"] = layer
                        state["updated_at"] = now()
                        save_json(path / "state.json", state)
                except LockBusy as exc:
                    raise Conflict("The task is running or its lock is present: change its settings when it has stopped") from exc
        self.changed.set()
        return self.agents_view(payload.get("project"), payload.get("task"))

    def agents_test(self, payload: dict) -> dict:
        """Test configuration: check one role's settings without starting anything.

        `values`, when given, is the block being edited at this level and not
        saved yet. The checks use the last answers of the CLIs; a model the
        account may not have is a warning here, and `agents_verify` settles it.
        """
        unknown = sorted(set(payload) - {"project", "task", "role", "provider", "values"})
        if unknown:
            raise ValueError(f"Unknown field: {', '.join(unknown)}")
        role, provider = payload.get("role"), payload.get("provider")
        if role not in agents.ROLES or provider not in agents.PROVIDERS:
            raise ValueError("role must be developer or reviewer, and provider claude or codex")
        level, project, _, cfg, state = self._agent_scope(payload.get("project"), payload.get("task"))
        store = agents.read_store(self.ws.root)
        layers, problems = self._agent_layers(level, store, cfg, state)
        if "values" in payload:
            block = agents.clean_block(provider, role, payload["values"])
            agents.check_folders(provider, role, block, private=(self.ws.root, *([project.home] if project else [])),
                                 repository=Path(cfg["repository"]) if cfg else None)
            layer = copy.deepcopy(layers[-1][1])
            layer.setdefault(role, {})[provider] = block
            layers[-1] = (level, layer)
        values = agents.resolve(provider, role, layers)["values"]
        statuses, capabilities = self._known()
        folders = {}
        if cfg:
            folders["project repository"] = cfg["repository"]
        if state:
            folders["task's copy of the project"] = state.get("worktree")
        checks = agents.diagnose(provider, role, values, status=statuses.get(provider), capabilities=capabilities.get(provider),
                                 models=agents.catalog(provider, capabilities.get(provider), store), folders=folders)
        checks += [{"id": "saved", "label": "Saved settings can be read", "status": "failed", "detail": text, "fix": ""}
                   for text in problems]
        preview = self._command_preview(provider, role, values, cfg, state)
        if not preview["argv"]:
            checks.append({"id": "capabilities", "label": "External capability isolation", "status": "failed",
                           "detail": preview["line"], "fix": "Remove the unsupported settings."})
        return {"ok": not any(check["status"] == "failed" for check in checks), "checks": checks, "role": role,
                "provider": provider, "model": values.get("model"), "effort": values.get("effort"),
                "preview": preview, "tested_at": now(),
                "cli_checked_at": self.providers.checked_at}

    def agents_verify(self, payload: dict) -> dict:
        """Ask a model for one word with the real CLI, to learn whether this login can use it.

        The only action of the agent settings that calls a model. It uses a
        little of the plan, so it needs `confirm: true`, and its answer is
        remembered with its date so that it is not asked again without need.
        """
        if set(payload) - {"provider", "model", "effort", "confirm"}:
            raise ValueError("Unknown field")
        provider = payload.get("provider")
        if provider not in agents.PROVIDERS:
            raise ValueError("provider must be claude or codex")
        if payload.get("confirm") is not True:
            raise ValueError("A test call is a real call that uses a little of your plan: confirm must be true")
        block = agents.clean_block(provider, "reviewer", {"model": payload.get("model"), "effort": payload.get("effort")})
        if not block.get("model"):
            raise ValueError("Choose the model to test")
        with self.runs:
            if self.closing:
                raise Conflict("PatchRondo is shutting down")
        result = providers.OfficialCLI(timeout=VERIFY_TIMEOUT_SECONDS).verify(
            provider, block["model"], block.get("effort"), private_dir(self.ws.root / "verify"))
        version = (self._known()[0].get(provider) or {}).get("version")
        mark = {"ok": result["ok"], "kind": result["kind"], "message": None if result["ok"] else result["message"], "at": now(),
                "effort": block.get("effort"), "cli": version}
        agents.update_store(self.ws.root, lambda store: store["models"]["verified"][provider].__setitem__(block["model"], mark))
        self.changed.set()
        return {**mark, "provider": provider, "model": block["model"]}

    def agents_preset(self, payload: dict) -> dict:
        """Save a custom preset; with the `id` of an existing one, replace it."""
        preset = agents.clean_preset(payload)

        def change(store: dict) -> None:
            kept = [item for item in store["presets"] if item["id"] != preset["id"]]
            if any(item["name"].casefold() == preset["name"].casefold() for item in kept):
                raise ValueError(f"A preset named “{preset['name']}” already exists")
            if len(kept) >= agents.MAX_ITEMS:
                raise ValueError(f"At most {agents.MAX_ITEMS} presets can be saved")
            position = next((index for index, item in enumerate(store["presets"]) if item["id"] == preset["id"]), len(kept))
            store["presets"] = kept[:position] + [preset] + kept[position:]

        store = agents.update_store(self.ws.root, change)
        self.changed.set()
        return {"preset": preset, "presets": agents.presets(store)}

    def agents_preset_remove(self, preset_id: str) -> dict:
        def change(store: dict) -> None:
            if not any(item["id"] == preset_id for item in store["presets"]):
                raise FileNotFoundError("Preset not found")
            store["presets"] = [item for item in store["presets"] if item["id"] != preset_id]

        return {"presets": agents.presets(agents.update_store(self.ws.root, change))}

    def agents_model(self, payload: dict) -> dict:
        """Add a model ID to the list of a provider, or remove one that was added. Nothing is checked about it."""
        provider, model = payload.get("provider"), payload.get("id")
        if set(payload) - {"provider", "id", "remove"} or provider not in agents.PROVIDERS or type(payload.get("remove", False)) is not bool:
            raise ValueError("provider must be claude or codex, id a model name, remove true or false")
        model = agents.clean_block(provider, "reviewer", {"model": model}).get("model")
        if not model:
            raise ValueError("Enter a model name")

        def change(store: dict) -> None:
            names = [name for name in store["models"]["custom"][provider] if name != model]
            store["models"]["custom"][provider] = names if payload.get("remove") else names + [model]

        store = agents.update_store(self.ws.root, change)
        return {"catalog": agents.catalog(provider, self._known()[1].get(provider), store)}

    def agents_refresh_step(self, project: Project, task_id) -> dict:
        """Let the step a stopped task is at start again with the settings of now, not those it was frozen with."""
        path = self.task_path(project, task_id)
        with self.run_slot((project.id, task_id)):
            held = TaskLock(path)
            try:
                with held:
                    state = read_json(path / "state.json")
                    if state.get("status") in {"done", "blocked"}:
                        raise Conflict(f"Task is {state['status']}: no step will start again")
                    roles = refresh_agent_settings(state)
                    if roles:
                        state["updated_at"] = now()
                        save_json(path / "state.json", state)
            except LockBusy as exc:
                raise Conflict("The task is running or its lock is present: its step keeps the settings it started with") from exc
            finally:
                self.changed.set()
        return {"refreshed": roles}

    @staticmethod
    def _used(state: dict) -> dict:
        """Provider, model and effort of each role's most recent step, from the records the engine froze."""
        runs = state.get("agent_runs") if isinstance(state.get("agent_runs"), dict) else {}
        used = {}
        for role in agents.ROLES:
            record = next((runs[key] for key in sorted(runs, reverse=True) if key.endswith(f":{role}") and isinstance(runs[key], dict)), None)
            values = record.get("values") if record and isinstance(record.get("values"), dict) else {}
            used[role] = {"provider": state.get(role), "model": values.get("model"), "effort": values.get("effort"),
                          "frozen": record is not None}
        return used

    def _task_agents(self, state: dict, cfg: dict | None) -> dict:
        """For the task page: what the step in progress is frozen with, and what the settings of now would give."""
        runs = state.get("agent_runs") if isinstance(state.get("agent_runs"), dict) else {}
        # At `validate` no agent is called: nothing is pending for either role.
        pending = None if state.get("status") in {"done", "blocked"} or state.get("phase") == "validate" \
            else "developer" if state.get("phase") == "develop" else "reviewer"
        try:
            layers, error = agents.layers(self.ws.root, cfg, state), None
        except (ValueError, OSError) as exc:
            layers, error = None, str(exc)
        result = {"error": error, "pending": pending, "roles": {}}
        for role in agents.ROLES:
            provider = state.get(role)
            frozen = runs.get(agents.step_key(state, role)) if isinstance(state.get("iteration"), int) else None
            frozen = frozen if isinstance(frozen, dict) and frozen.get("provider") == provider else None
            current = agents.freeze(provider, role, layers) if layers is not None and provider in agents.PROVIDERS else None
            result["roles"][role] = {"provider": provider, "frozen": frozen, "current": current,
                                     "differs": bool(frozen and current and role == pending and frozen.get("digest") != current["digest"])}
        return result

    # --- retrieval index ------------------------------------------------------------

    def index_status(self, project: Project, light: bool = False) -> dict:
        with self._cache_lock:
            job = self._index_jobs.get(project.id)
        status = {"running": bool(job and job.get("running")), "last": None}
        try:
            last = read_json(project.home / "index" / "last-index.json")
            status["last"] = last if isinstance(last, dict) else None
        except (OSError, ValueError):
            pass
        if light:
            return status
        database = rag.index_path(project.home)
        status["database"] = {"path": str(database), "exists": database.is_file(), "files": None}
        cfg, _ = self._config(project)
        if database.is_file() and cfg:
            try:
                connection = sqlite3.connect(f"file:{database.as_posix()}?mode=ro", uri=True, timeout=2)
                try:
                    root = str(Path(cfg["repository"]).resolve())
                    status["database"]["files"] = connection.execute(
                        "SELECT COUNT(*) FROM files WHERE root=?", (root,)).fetchone()[0]
                finally:
                    connection.close()
            except sqlite3.Error:
                pass  # an index being rebuilt or from another schema: the count is simply not shown
        return status

    def start_index(self, project: Project) -> dict:
        """Update the retrieval index of the project's repository in the background. No model calls."""
        cfg = config(project.home)
        with self._cache_lock:
            if self._index_jobs.get(project.id, {}).get("running"):
                raise Conflict("The index is already being updated")
            self._index_jobs[project.id] = {"running": True}

        def work() -> None:
            record = {"started_at": now(), "root": cfg["repository"], "status": "ok", "stats": None, "error": None}
            try:
                with rag.Index(rag.index_path(project.home)) as index:
                    record["stats"] = index.update(Path(cfg["repository"]))
            except (sqlite3.Error, OSError, RuntimeError, ValueError) as exc:
                record.update(status="error", error=str(exc)[:500])
            record["finished_at"] = now()
            try:
                save_json(project.home / "index" / "last-index.json", record)
            except OSError:
                pass
            with self._cache_lock:
                self._index_jobs[project.id] = {"running": False}
            self.changed.set()

        threading.Thread(target=work, name="patchrondo-index", daemon=True).start()
        self.changed.set()
        return {"started": True}

    # --- tasks ----------------------------------------------------------------------

    def task_summary(self, project: Project, path: Path, state: dict, cfg: dict | None) -> dict:
        item = {key: state.get(key) for key in SUMMARY_FIELDS}
        item["id"] = path.name
        item["project"] = project.id
        review, error, plan = state.get("review"), state.get("last_error"), state.get("recovery")
        item["verdict"] = review.get("verdict") if isinstance(review, dict) else None
        item["issues"] = len(review.get("issues") or []) if isinstance(review, dict) else 0
        item["error_kind"] = error.get("kind") if isinstance(error, dict) else error if isinstance(error, str) else None
        item["error_category"] = repair.category(item["error_kind"])
        checked = state.get("environment")
        item["environment"] = {key: checked.get(key) for key in ENVIRONMENT_FIELDS} if isinstance(checked, dict) else None
        item["recovery"] = {key: plan.get(key) for key in (
            "status", "resume_at", "provider", "schedule_source", "stop_reason", "consecutive_failures",
            "max_consecutive_retries")} if isinstance(plan, dict) else None
        tests = state.get("tests")
        item["tests"] = [test.get("status") for test in tests if isinstance(test, dict)] if isinstance(tests, list) else []
        history = state.get("history")
        item["events"] = len(history) if isinstance(history, list) else 0
        item["recent"] = [_public_event(event) for event in history[-3:] if isinstance(event, dict)]             if isinstance(history, list) else []
        item["max_iterations"] = None
        if cfg:
            try:
                item["max_iterations"] = effective_config(cfg, state)["workflow"]["max_iterations"]
            except ValueError:
                pass
        signature = _signature(path / RUN_LOG)
        item["log_size"] = signature[1] if signature else 0
        item["acceptance"] = self._acceptance(path, state)
        item["agents"] = self._used(state)
        item["runtime"] = runinfo.runtime(path, state, self._owned((project.id, path.name)))
        return item

    def _acceptance(self, path: Path, state: dict) -> dict | None:
        """Results and counts of a task's criteria, judged against its evidence ledger as it is now; None without a record.

        A record this version cannot read gives None as well: the task page says
        why. Nothing is written. The result is kept while state.json and the
        ledger keep their signatures.
        """
        if not isinstance(state.get("acceptance"), dict):
            return None
        key = (_signature(path / "state.json"), _signature(path / evidence.LEDGER))
        with self._cache_lock:
            cached = self._judged.get(path)
        if cached and cached[0] == key and cached[2]:
            return cached[1]
        try:
            record = criteria.Acceptance.load(state)
        except ValueError:
            record = None
        result = None
        if record is not None:
            developing = state.get("status") == "running" and state.get("phase") == "develop"
            current, _ = criteria.judged_now(record, evidence.read(path), developing=developing)
            result = current.compact()
        with self._cache_lock:
            self._judged[path] = (key, result, all(signature is None or _settled(signature) for signature in key))
        return result

    def collect(self) -> dict:
        """Authoritative view of everything the interface lists: projects, task summaries, settings."""
        projects, tasks, error = {}, {}, None
        try:
            registered = self.ws.projects()
            settings = self.ws.settings()
        except (OSError, ValueError, RuntimeError) as exc:
            registered, settings, error = [], None, str(exc)
        seen: set[Path] = set()
        for project in registered:
            projects[project.id] = self.project_info(project)
            cfg, _ = self._config(project)
            folder = project.home / "tasks"
            for file in folder.glob("T-*/state.json") if folder.is_dir() else []:
                if not TASK_ID.fullmatch(file.parent.name):
                    continue
                seen.add(file)
                state = self._state(file)
                if state is not None:
                    tasks[f"{project.id}/{file.parent.name}"] = self.task_summary(project, file.parent, state, cfg)
        with self._cache_lock:
            for file in set(self._states) - seen:
                del self._states[file]
            for folder in set(self._judged) - {file.parent for file in seen}:
                del self._judged[folder]
            for folder in set(self._indexed) - {file.parent for file in seen}:
                del self._indexed[folder]
        return {"projects": projects, "tasks": tasks, "settings": settings, "error": error,
                "providers": self.providers.view()}

    def new_task(self, project: Project, payload: dict) -> dict:
        fields = {key: payload.get(key) for key in ("title", "description", "developer", "reviewer")}
        if not all(isinstance(value, str) for value in fields.values()):
            raise ValueError("title, description, developer and reviewer must be strings")
        if len(fields["title"]) > 200:
            raise ValueError("The title must have at most 200 characters")
        # Each criterion is text, or text with what its author says about it: required, categories, depends_on.
        acceptance = criteria.parse_items(payload.get("acceptance", []))
        overrides = validate_overrides(payload.get("overrides"))
        # The task's own level of the agent settings, checked like any other level before anything is created.
        chosen = agents.clean_layer(payload.get("agent_settings"))
        for role, blocks in chosen.items():
            for name, block in blocks.items():
                agents.check_folders(name, role, block, private=(self.ws.root, project.home),
                                     repository=project.repository and Path(project.repository))

        def create() -> dict:
            task_id, _ = create_task(project.home, acceptance=acceptance, overrides=overrides or None,
                                     agent_settings=chosen or None, **fields)
            with self._cache_lock:
                self._repos.pop(project.id, None)
            self.changed.set()
            return {"id": task_id, "project": project.id}

        return self.once(payload.get("request_id"), create)

    def quick_start(self, project: Project, payload: dict) -> dict:
        """Create a task from a description and start it at once: the one-step path of the home page.

        Roles default to the project's, then to the global ones; a missing
        title is the first line of the description. Starting is exactly
        `start_run`: the environment is checked by the run before any agent is
        called, and the test consent of the project is neither read as given
        nor changed. A task that was created but could not be started is
        returned with the reason, so nothing is created twice.
        """
        unknown = sorted(set(payload) - {"description", "title", "developer", "reviewer", "acceptance", "request_id",
                                         "agent_settings"})
        if unknown:
            raise ValueError(f"Unknown field: {', '.join(unknown)}")
        description, title = payload.get("description"), payload.get("title")
        if not isinstance(description, str) or not description.strip():
            raise ValueError("Describe what should be done")
        if title is not None and not isinstance(title, str):
            raise ValueError("title must be a string")
        if not title or not title.strip():
            first = next((line.strip().lstrip("#-* ").strip() for line in description.splitlines() if line.strip()), "")
            title = first if len(first) <= QUICK_TITLE else first[:QUICK_TITLE - 1].rstrip() + "…"
        cfg, _ = self._config(project)
        defaults = {**self.ws.settings()["defaults"], **((cfg or {}).get("agents") or {})}
        roles = {role: payload.get(role) or defaults[role] for role in ("developer", "reviewer")}

        def create_and_start() -> dict:
            created = self.new_task(project, {"title": title or "Task", "description": description, **roles,
                                              "acceptance": payload.get("acceptance", []),
                                              "agent_settings": payload.get("agent_settings")})
            try:
                return {**created, "started": True, "run": self.start_run(project, created["id"], {})}
            except (Conflict, RuntimeError, OSError, ValueError) as exc:
                return {**created, "started": False, "error": str(exc)}

        return self.once(payload.get("request_id"), create_and_start)

    def _logs(self, path: Path) -> list[dict]:
        """Readable log and transcript files of a task. The viewer can only ask for an ID listed here."""
        files = []
        signature = _signature(path / RUN_LOG)
        if signature:
            files.append({"id": "run", "label": "Run output", "group": "Run", "size": signature[1],
                          "file": path / RUN_LOG})
        runs = path / "runs"
        for folder in sorted(runs.glob("iteration-*")) if runs.is_dir() else []:
            if not folder.is_dir() or folder.is_symlink():
                continue
            number = folder.name.partition("-")[2]
            group = f"Iteration {int(number)}" if number.isdigit() else folder.name
            drafts = []
            for file in sorted(folder.iterdir()):
                if DRAFT_FOLDER.fullmatch(file.name) and file.is_dir() and not file.is_symlink():
                    drafts.append(file)  # a request for tests: its own transcripts, under a group of their own
                    continue
                if file.suffix not in LOG_SUFFIXES or file.is_symlink() or not file.is_file():
                    continue
                files.append({"id": f"{folder.name}/{file.name}", "label": file.name, "group": group,
                              "size": file.stat().st_size, "file": file})
            for draft in drafts:
                label = f"{group} · tests written on request {int(DRAFT_FOLDER.fullmatch(draft.name).group(1))}"
                for file in sorted(draft.iterdir()):
                    if file.suffix not in LOG_SUFFIXES or file.is_symlink() or not file.is_file():
                        continue
                    files.append({"id": f"{folder.name}/{draft.name}/{file.name}", "label": file.name, "group": label,
                                  "size": file.stat().st_size, "file": file})
            # One folder per attempt of a step (`runfiles`), beside the flat files of earlier runs of the same iteration.
            # Folders and files are taken only as themselves: never a link, a junction or another reparse point.
            for phase, ordinal, attempt in runfiles.attempts(folder):
                label = f"{group} · {ATTEMPT_LABELS[phase]} attempt {ordinal}"
                for file in sorted(attempt.iterdir()):
                    if file.suffix not in LOG_SUFFIXES or not runfiles.LOG_NAME.fullmatch(
                            f"{folder.name}/{phase}/{attempt.name}/{file.name}") or not runfiles.plain_file(file):
                        continue
                    files.append({"id": f"{folder.name}/{phase}/{attempt.name}/{file.name}", "label": file.name,
                                  "group": label, "size": file.stat().st_size, "file": file})
        return files

    def task_detail(self, project: Project, task_id) -> dict:
        path = self.task_path(project, task_id)
        state = self._state(path / "state.json")
        if state is None:
            raise FileNotFoundError("Task not found")
        cfg, config_error = self._config(project)
        effective = None
        if cfg:
            try:
                merged = effective_config(cfg, state)
                effective = {"max_iterations": merged["workflow"]["max_iterations"],
                             "agent_timeout_seconds": merged["workflow"]["agent_timeout_seconds"],
                             "test_timeout_seconds": merged["workflow"]["test_timeout_seconds"],
                             "recovery_enabled": merged["recovery"]["enabled"],
                             "tests_enabled": merged["tests"]["enabled"],
                             "test_commands": [join_command(list(check.command)) for check in verification.checks(merged)]}
            except ValueError as exc:
                config_error = str(exc)
        worktree = state.get("worktree")
        return {"project": project.id, "state": _public_state(state), "agents": self._task_agents(state, cfg),
                "acceptance": self._criteria(path, state),
                "summary": self.task_summary(project, path, state, cfg),
                "effective": effective, "config_error": config_error,
                "worktree_exists": isinstance(worktree, str) and Path(worktree).is_dir(),
                "documents": {key: _text(path / name) for key, name in DOCUMENTS.items()},
                "logs": [{key: value for key, value in entry.items() if key != "file"} for entry in self._logs(path)]}

    @staticmethod
    def _criteria(path: Path, state: dict) -> dict:
        """The criteria of a task with their evidence, judged in memory against its ledger as it is now; nothing is written."""
        problems = []
        try:
            record = criteria.Acceptance.load(state)
        except ValueError as exc:
            record, problems = None, [str(exc)]
        written = criteria.from_task_text(_text(path / DOCUMENTS["task"]) or "") if record is None else None
        shown = criteria.view(record, evidence.read(path), pending=written,
                              developing=state.get("status") == "running" and state.get("phase") == "develop")
        shown["problems"] += problems
        return shown

    def criteria_preview(self, project: Project, payload: dict) -> dict:
        """The preflight of a task that does not exist yet: how its criteria would be classified and planned."""
        unknown = sorted(set(payload) - {"acceptance", "developer", "reviewer", "agent_settings"})
        if unknown:
            raise ValueError(f"Unknown field: {', '.join(unknown)}")
        return preflight(project.home, acceptance=payload.get("acceptance", []), developer=payload.get("developer"),
                         reviewer=payload.get("reviewer"), agent_settings=payload.get("agent_settings"), agents_root=self.ws.root)

    def _on_criteria(self, project: Project, task_id, payload: dict, fields: set, action) -> dict:
        """One action of the user on a task's criteria: under the run slot and the task lock, never beside a run.

        With `resume`, a task that would now finish without calling an agent
        is started, so that it completes. Anything else is left to Resume,
        which says what it will call.
        """
        unknown = sorted(set(payload) - fields - {"resume"})
        if unknown:
            raise ValueError(f"Unknown field: {', '.join(unknown)}")
        resume = payload.get("resume", False)
        if type(resume) is not bool:
            raise ValueError("resume must be a JSON boolean (true/false)")
        self.task_path(project, task_id)
        with self.run_slot((project.id, task_id)):  # no run of this task starts while its criteria are being judged
            try:
                result = action()
            except LockBusy as exc:
                raise Conflict("The task is running or its lock is present: its criteria are judged by that run") from exc
            except AcceptanceRefused as exc:
                raise Conflict(str(exc)) from exc
            finally:
                self.changed.set()
        if resume and result["completes"]:
            try:
                result["run"] = self.start_run(project, task_id, {})
            except (Conflict, RuntimeError, OSError) as exc:
                result["run_error"] = str(exc)  # what was recorded is saved either way
        return result

    def criteria_check(self, project: Project, task_id, payload: dict) -> dict:
        """Detect capabilities again and judge the criteria of a task from its evidence. No model, no command."""
        return self._on_criteria(project, task_id, payload, set(),
                                 lambda: recheck_acceptance(project.home, task_id, agents_root=self.ws.root))

    def criteria_evidence(self, project: Project, task_id, criterion: str, payload: dict) -> dict:
        """Record a check the user did by hand for one criterion, with where its proof can be found."""
        return self._on_criteria(project, task_id, payload, {"summary", "reference", "artifact", "passed"}, lambda: attach_evidence(
            project.home, task_id, criterion, summary=payload.get("summary"), reference=payload.get("reference"),
            artifact=payload.get("artifact"), passed=payload.get("passed", True), agents_root=self.ws.root))

    def criteria_authorize(self, project: Project, task_id, criterion: str, payload: dict) -> dict:
        """Record the user's decision about the operation a criterion needs. Granting needs `confirm: true`; nothing is run."""
        decision = payload.get("decision")
        if decision not in ("granted", "denied"):
            raise ValueError("decision must be granted or denied")
        if decision == "granted" and payload.get("confirm") is not True:
            raise ValueError("Authorizing an operation is your explicit decision: confirm must be true")
        return self._on_criteria(project, task_id, payload, {"decision", "confirm"}, lambda: decide_authorization(
            project.home, task_id, criterion, granted=decision == "granted", agents_root=self.ws.root))

    # --- verification center --------------------------------------------------------
    #
    # What the Verification Center shows, read from what the engine saved: the gate as the last checkpoint saved it,
    # the criteria and the validity of each record judged against the ledger as it is now (`judged_now`,
    # `provenance.recorded`), and the actions the backend carries out from there. Nothing is written, no file of the
    # worktree is read and no gate is evaluated here: a run, or "Check again", evaluates it.

    def _evidence_index(self, path: Path, state: dict) -> tuple[evidence.Ledger, evidence.Ledger, list[dict]]:
        """The ledger as read, as proof for the saved state, and each record's validity; kept while both files are unchanged."""
        key = (_signature(path / "state.json"), _signature(path / evidence.LEDGER))
        with self._cache_lock:
            cached = self._indexed.get(path)
        if cached and cached[0] == key and cached[4]:
            return cached[1], cached[2], cached[3]
        raw = evidence.read(path)
        try:
            record = criteria.Acceptance.load(state)
        except ValueError:
            record = None
        ledger = raw.for_state(record.ledger) if record is not None else raw
        rows = bundle.validity_rows(ledger)
        with self._cache_lock:
            self._indexed[path] = (key, raw, ledger, rows, all(signature is None or _settled(signature) for signature in key))
        return raw, ledger, rows

    def _task_state(self, project: Project, task_id) -> tuple[Path, dict]:
        path = self.task_path(project, task_id)
        state = self._state(path / "state.json")
        if state is None:
            raise FileNotFoundError("Task not found")
        return path, state

    def _fingerprint(self, workspace: Path) -> str:
        """`gitops.fingerprint` of a worktree, taken after this call began: never a reading made before it.

        Views asked for at once share one reading, and only one that started
        after each of them arrived: a later request waits for the reading in
        progress and then takes its own, so no view is told that the files are
        as they were before it asked. Nothing is kept across requests as proof.
        Raises what `fingerprint` raises.
        """
        with self._cache_lock:
            self._print_ticket += 1
            ticket = self._print_ticket
            entry = self._prints.setdefault(workspace, {"lock": threading.Lock(), "covers": 0, "value": None, "error": None})
        with entry["lock"]:
            if entry["covers"] < ticket:
                with self._cache_lock:
                    entry["covers"] = self._print_ticket  # every request numbered so far arrived before this reading starts
                try:
                    entry["value"], entry["error"] = fingerprint(workspace, reader=True), None  # no lock taken in the copy
                except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as exc:
                    entry["value"], entry["error"] = None, exc
            if entry["error"] is not None:
                raise entry["error"]
            return entry["value"]

    def _freshness(self, project: Project, state: dict, raw: evidence.Ledger, ledger: evidence.Ledger,
                   saved: dict | None, active: bool) -> dict:
        """Whether the saved gate still describes the task as it is now: its ledger, its files and its configuration.

        `state` is `current` only when all three were compared and are what the
        gate was evaluated on; `behind` when one of them changed (`causes` says
        which); `unknown` when one could not be compared (the files could not
        be read, the configuration cannot be read, or the gate was evaluated
        without the files); `historical` for a task that ended, whose gate
        describes that moment and is not compared again; `running` and
        `not_evaluated` as before. The files are fingerprinted only when the
        ledger has not already moved on, never for a running or ended task.
        Nothing is written and no gate is evaluated: "Evaluate again" does.
        """
        found = {"state": "not_evaluated", "ledger": "not_compared", "files": "not_compared",
                 "configuration": "not_compared", "evidence": "not_compared", "causes": [], "checked_at": None}
        if saved is None:
            return found
        if active:
            return {**found, "state": "running"}
        seen = saved.get("ledger") if isinstance(saved.get("ledger"), dict) else {}
        ledger_current = (seen.get("count"), seen.get("head")) == (raw.count, raw.head)
        found["ledger"] = "current" if ledger_current else "changed"
        if state.get("status") in {"done", "blocked"}:
            return {**found, "state": "historical"}
        if not ledger_current:
            return {**found, "state": "behind", "causes": ["LEDGER_CHANGED"]}
        snapshot = saved.get("snapshot")
        workspace = Path(str(state.get("worktree") or ""))
        if not isinstance(snapshot, str) or not snapshot:
            return {**found, "state": "unknown", "causes": ["FILES_NOT_COMPARED"]}
        if not state.get("worktree") or not workspace.is_dir():
            return {**found, "state": "unknown", "files": "unknown", "causes": ["WORKTREE_MISSING"]}
        try:
            current = self._fingerprint(workspace)
        except (OSError, RuntimeError, subprocess.SubprocessError, ValueError):
            return {**found, "state": "unknown", "files": "unknown", "causes": ["FINGERPRINT_UNAVAILABLE"],
                    "checked_at": now()}
        found["checked_at"] = now()
        cfg, _error = self._config(project)
        compared = None
        if cfg is not None:
            try:
                compared = gate_currency(effective_config(cfg, state), state, ledger, workspace, current)
            except (OSError, RuntimeError, ValueError, KeyError, TypeError):
                compared = None
        if compared is None:
            compared = {"files": "current" if current == snapshot else "changed", "configuration": "unknown",
                        "evidence": "not_compared"}
        found.update(compared)
        causes = [cause for name, cause in (("files", "WORKSPACE_CHANGED"), ("configuration", "CONFIGURATION_CHANGED"),
                                            ("evidence", "EVIDENCE_OUTDATED")) if found[name] == "changed"]
        if causes:
            return {**found, "state": "behind", "causes": causes}
        if found["configuration"] != "current":
            return {**found, "state": "unknown", "causes": ["CONFIGURATION_UNREADABLE" if found["configuration"] == "unknown"
                                                            else "FILES_NOT_COMPARED"]}
        return {**found, "state": "current"}

    def verification_view(self, project: Project, task_id) -> dict:
        """The Verification Center of one task: the gate as saved and whether it still describes the task (its ledger,
        files and configuration), the criteria and evidence judged now, what keeps the task open and the actions that
        address it. Reads only: the files are fingerprinted to compare them, and nothing is written or evaluated."""
        path, state = self._task_state(project, task_id)
        raw, ledger, rows = self._evidence_index(path, state)
        runtime = runinfo.runtime(path, state, self._owned((project.id, path.name)))
        problems = list(ledger.problems)
        try:
            record = criteria.Acceptance.load(state)
        except ValueError as exc:
            record, problems = None, [*problems, str(exc)]
        current = None
        if record is not None:
            current, saved_status = criteria.judged_now(record, raw, developing=state.get("status") == "running"
                                                        and state.get("phase") == "develop")
        saved = state.get("gate") if isinstance(state.get("gate"), dict) else None
        freshness = self._freshness(project, state, raw, ledger, saved, bool(runtime["active"]))
        gate_state = freshness["state"]
        conditions = [entry for entry in (saved or {}).get("conditions") or [] if isinstance(entry, dict)]

        def named(decision: str) -> list[str]:
            return sorted({name for entry in conditions if entry.get("decision") == decision for name in entry.get("criteria") or []})

        overview = provenance.overview(ledger)
        reverify = [{"check": name, "records": [item.evidence for item in found],
                     "causes": sorted({str(cause) for item in found for cause in item.causes})}
                    for name, found in overview["reverify"].items()]
        criteria_rows = []
        if current is not None:
            for item in current.criteria:
                refusal = current.manual_refusal(item)
                open_ = item.status != criteria.Status.VERIFIED
                criteria_rows.append({
                    "id": item.id, "text": item.text, "required": item.required, "status": str(item.status),
                    "saved_status": saved_status[item.id], "basis": current.basis.get(item.id), "reason": item.reason,
                    "evidence": list(item.evidence), "categories": list(item.categories), "verifier": item.verifier,
                    "missing": list(item.missing), "records": [row["id"] for row in rows if item.id in row["criteria"]][-12:],
                    "actions": {"evidence": open_ and refusal is None, "evidence_refusal": refusal if open_ else None,
                                "authorize": open_ and item.authorization_required}})
        summary = current.summary() if current is not None else None
        view = {
            "task": {"id": path.name, "title": state.get("title"), "status": state.get("status"), "phase": state.get("phase"),
                     "iteration": state.get("iteration"), "updated_at": state.get("updated_at")},
            "tracked": current is not None, "problems": problems, "runtime": {key: runtime.get(key) for key in (
                "activity", "active", "can_start")},
            "gate": saved, "gate_state": gate_state, "freshness": freshness,
            "code": current.code.get("status") if current is not None else None,
            "outcome": str(current.outcome) if current is not None else None,
            "summary": summary,
            "counts": {"validity": bundle.counts(rows), "reverify": len(reverify), "blocked": named("BLOCKED"),
                       "needs_reverification": named("NEEDS_REVERIFICATION"), "failed": named("FAIL")},
            "reverify": reverify,
            "criteria": criteria_rows,
            "ledger": {"count": raw.count, "head": raw.head, "anchored": ledger is raw, "problems": len(ledger.problems)},
            "words": {"causes": {str(cause): text for cause, text in provenance.REASONS.items()}, "freshness": FRESHNESS},
        }
        view["actions"] = self._verification_actions(state, runtime, saved, gate_state, current, criteria_rows, conditions,
                                                     freshness["causes"])
        return view

    @staticmethod
    def _verification_actions(state: dict, runtime: dict, saved: dict | None, gate_state: str, current, rows: list[dict],
                              conditions: list[dict], causes: list[str] = ()) -> list[dict]:
        """What the user can do about the gate now: only operations the backend carries out, each with why it is (not) possible.

        A run is the only thing that evaluates and completes; recording a check
        or a decision is the user's, under the task lock, and never completes
        anything by itself. Nothing here marks a criterion as verified. An
        evaluation that is not `current` offers no completion: what it allowed
        was decided on another ledger, other files or another configuration.
        Completion is decided again by the backend when it is asked for
        (`recheck_acceptance`, then `core._complete`).
        """
        status = state.get("status")
        ended = status in {"done", "blocked"}
        can = bool(runtime.get("can_start")) and not ended
        why = None if can else "The task has ended" if ended else "Available when the task is not running"
        error = state.get("last_error")
        kind = error.get("kind") if isinstance(error, dict) else error
        found: list[dict] = []

        def add(name: str, label: str, detail: str, *, enabled: bool = can, reason: str | None = None, **extra) -> None:
            found.append({"kind": name, "label": label, "detail": detail, "enabled": enabled,
                          "why": None if enabled else (reason or why), **extra})

        if runtime.get("active"):
            add("wait", "The run is working", "It evaluates the gate again at each checkpoint, and this page follows it.",
                enabled=False, reason="Nothing to do while the run works")
        elif not ended:
            if kind == "tests_disabled":
                add("allow_tests", "Allow this project's tests", "Without them the task can never be completed. The decision "
                    "is yours, on the Overview; nothing runs until you make it.", calls_agents=False)
            if saved is None:
                add("resume", "Run" if status == "ready" else "Resume", "The gate is evaluated by the run, at every judgement "
                    "of the criteria. This calls the agents and uses your plan quota.", calls_agents=True)
            else:
                action = saved.get("next_action")
                if gate_state == "behind":
                    said = FRESHNESS.get(causes[0] if causes else "LEDGER_CHANGED", FRESHNESS["LEDGER_CHANGED"])
                    add("check_again", "Evaluate again", f"{said}. Checking again judges the criteria and the gate on the task "
                        "as it is now. No agent is called and nothing is run.", calls_agents=False, primary=True)
                if action == "COMPLETE":
                    if gate_state != "current":
                        pass  # it allowed completion of the task as it was; "Evaluate again" or "Check again" says what holds now
                    elif status == "paused" and state.get("phase") == "validate":
                        add("complete", "Complete the task", "The gate allows completion. The run that completes it fingerprints "
                            "the files and reads the ledger again first. No agent is called.", calls_agents=False, primary=True)
                    else:
                        add("resume", "Resume", "The gate allows completion; the run completes the task after checking the "
                            "files and the ledger again.", calls_agents=False, primary=True)
                elif action in {"DEVELOP", "REVIEW", "CONTINUE", "RUN_CHECKS"} and kind != "tests_disabled":
                    text = {"DEVELOP": "The developer changes the code, then the tests and the review run again.",
                            "REVIEW": "The reviewer reads the files as they are now: an earlier approval does not count for them.",
                            "RUN_CHECKS": "PatchRondo runs the project's configured checks again, under your consent; the "
                                          "review that follows calls the reviewer.",
                            "CONTINUE": "The workflow continues from its last checkpoint."}[action]
                    add("resume", "Run" if status == "ready" else "Resume", f"{text} This calls the agents and uses your plan quota.",
                        calls_agents=True, primary=True)
                elif action == "RESTORE_CONFIGURATION":
                    switches = sorted({entry.get("switch") for entry in saved.get("protections") or [] if isinstance(entry, dict)})
                    add("restore_switch", "Put back a switched-off protection",
                        f"Unset {' and '.join(str(name) for name in switches) or 'the switch'} (or set it to anything but 0) where "
                        "PatchRondo runs, then resume. It is an environment variable: the interface does not change it.",
                        enabled=False, reason="Only you can change the environment PatchRondo runs in")
                elif action == "REPAIR_EVIDENCE":
                    add("check_again", "Check again", "A ledger that failed its check is put aside unchanged and started again; "
                        "what it verified has to be verified again. No agent is called.", calls_agents=False, primary=True)
                by_id = {row["id"]: row for row in rows}
                done: set[tuple[str, str]] = set()
                for entry in conditions:
                    wanted = entry.get("action")
                    for name in entry.get("criteria") or []:
                        row = by_id.get(name)
                        if row is None or row["status"] == "VERIFIED":
                            continue
                        if wanted == "WAIT_FOR_AUTHORIZATION" and row["actions"]["authorize"] and ("authorize", name) not in done:
                            done.add(("authorize", name))
                            add("authorize", f"Authorize or decline the operation of {name}", "Your decision is recorded; nothing "
                                "is run either way, and the criterion then waits for the evidence that it was done.",
                                criterion=name, calls_agents=False)
                        elif wanted in {"WAIT_FOR_USER_VALIDATION", "WAIT_FOR_EXTERNAL_VERIFICATION"} and ("evidence", name) not in done:
                            done.add(("evidence", name))
                            refused = row["actions"]["evidence_refusal"]
                            add("attach_evidence", f"Attach the evidence for {name}", "Say what you checked and where the proof is "
                                "(a reference, or a file PatchRondo hashes). A statement alone is refused.", criterion=name,
                                calls_agents=False, enabled=can and row["actions"]["evidence"], reason=refused)
                        elif wanted == "PROVIDE_CAPABILITY" and ("settings", name) not in done:
                            done.add(("settings", name))
                            section = "agents" if row["basis"] == "REVIEWER_CAPABILITY_BLOCKED" else "tests"
                            add("open_settings", f"Provide what {name} needs", "A tool, a command or a setting nobody in this "
                                "workflow has. Change it in the settings, then check again: PatchRondo does not install anything.",
                                criterion=name, section=section, calls_agents=False, enabled=True)
            if current is not None and not any(item["kind"] == "check_again" for item in found):
                add("check_again", "Check again", "Looks at this computer and at the evidence again, judges the criteria and "
                    "evaluates the gate. No agent is called and nothing is run.", calls_agents=False)
        add("export", "Export evidence", "A ZIP of what was recorded, with a manifest of SHA-256 hashes you can check.",
            enabled=True, calls_agents=False)
        return found

    def verification_evidence(self, project: Project, task_id, query: dict) -> dict:
        """One page of the task's evidence, newest first, filtered on the server so that a large ledger stays quick."""
        path, state = self._task_state(project, task_id)
        raw, _ledger, rows = self._evidence_index(path, state)

        def one(name: str) -> str | None:
            value = (query.get(name) or [None])[0]
            return value if value else None

        text = (one("q") or "").strip().casefold()
        if len(text) > SEARCH_LIMIT:
            raise ValueError(f"Search at most {SEARCH_LIMIT} characters")
        validity, result, kind, criterion, run = (one(name) for name in ("validity", "result", "kind", "criterion", "run"))
        if validity is not None and validity not in provenance.Validity.__members__:
            raise ValueError("validity must be VALID, STALE, INVALID or UNKNOWN")
        if kind is not None and kind not in provenance.JUDGED:
            raise ValueError(f"kind must be one of {', '.join(provenance.JUDGED)}")
        try:
            offset, limit = int(one("offset") or 0), int(one("limit") or EVIDENCE_PAGE)
        except ValueError:
            raise ValueError("offset and limit must be whole numbers") from None
        if offset < 0 or not 1 <= limit <= EVIDENCE_PAGE_LIMIT:
            raise ValueError(f"offset must be 0 or more and limit between 1 and {EVIDENCE_PAGE_LIMIT}")
        matched = [row for row in reversed(rows)
                   if (validity is None or row["validity"] == validity) and (result is None or row["result"] == result)
                   and (kind is None or row["kind"] == kind) and (criterion is None or criterion in row["criteria"])
                   and (run is None or row["run"] == run)
                   and (not text or text in row["id"].casefold() or text in str(row["check"] or "").casefold())]
        facets = {"results": sorted({str(row["result"]) for row in rows if row["result"] is not None}),
                  "kinds": sorted({row["kind"] for row in rows}), "runs": sorted({row["run"] for row in rows if row["run"]}),
                  "criteria": sorted({name for row in rows for name in row["criteria"]})}
        return {"total": len(rows), "matched": len(matched), "offset": offset, "limit": limit,
                "items": matched[offset:offset + limit], "facets": facets, "ledger": {"count": raw.count, "head": raw.head}}

    def verification_record(self, project: Project, task_id, record_id) -> dict:
        """One record of the ledger with its provenance, validity, the invalidations that name it and its criteria."""
        path, state = self._task_state(project, task_id)
        if not isinstance(record_id, str) or not evidence.RECORD_ID.fullmatch(record_id):
            raise FileNotFoundError("Evidence record not found")
        _raw, ledger, _rows = self._evidence_index(path, state)
        record = ledger.get(record_id)
        if record is None:
            raise FileNotFoundError("Evidence record not found")
        shown = {key: value for key, value in record.items() if key != "prev"}
        assessed = provenance.recorded(ledger, record).dump() if record.get("kind") in provenance.JUDGED else None
        later = [{key: entry.get(key) for key in ("id", "at", "cause", "reason", "validity", "snapshot", "reverify", "detector")}
                 for entry in ledger.records if entry.get("kind") == "invalidation" and record_id in evidence.listed(entry, "of")]
        try:
            saved = criteria.Acceptance.load(state)
        except ValueError:
            saved = None
        named = [{"id": item.id, "text": item.text, "required": item.required, "counts": record_id in item.evidence}
                 for item in (saved.criteria if saved is not None else [])
                 if item.id in evidence.listed(record, "criteria") or record_id in item.evidence]
        logs = {entry["id"] for entry in self._logs(path)}
        log = record.get("log") if isinstance(record.get("log"), str) else None
        return {"record": shown, "assessment": assessed, "invalidations": later, "criteria": named,
                "log": {"id": log, "available": log in logs} if log else None,
                "words": {"causes": {str(cause): text for cause, text in provenance.REASONS.items()}}}

    def _bundle(self, project: Project, task_id, mode) -> bundle.Bundle:
        path = self.task_path(project, task_id)
        if mode not in bundle.MODES:
            raise ValueError(f"mode must be one of {', '.join(bundle.MODES)}")
        if not self._exports.acquire(blocking=False):
            raise Conflict("Other evidence bundles are being made: try again in a moment")
        try:
            return bundle.build(path, mode)
        except bundle.Inconsistent as exc:
            raise Conflict(str(exc)) from exc
        finally:
            self._exports.release()

    def bundle_preview(self, project: Project, task_id, mode) -> dict:
        """What an export would hold now: built in memory and described, never written anywhere."""
        made = self._bundle(project, task_id, mode)
        return {"name": made.name, "size": len(made.data), "manifest": made.manifest}

    def bundle_export(self, project: Project, task_id, mode) -> bundle.Bundle:
        """An evidence bundle of the task as it is now, to be downloaded. Nothing is written to disk."""
        return self._bundle(project, task_id, mode)

    def log_chunk(self, project: Project, task_id, file_id, offset, limit) -> dict:
        """A bounded slice of one listed log file, by byte offset; a negative offset reads from the end."""
        path = self.task_path(project, task_id)
        entry = next((item for item in self._logs(path) if item["id"] == file_id), None)
        if entry is None:
            raise FileNotFoundError("Log file not found")
        limit = min(max(int(limit), 1), CHUNK_LIMIT)
        size = entry["file"].stat().st_size
        offset = int(offset)
        start = max(0, size + offset) if offset < 0 else min(offset, size)
        with entry["file"].open("rb") as stream:
            stream.seek(start)
            data = stream.read(limit + 4)
        end = min(len(data), limit)
        if start + end < size:
            while 0 < end < len(data) and (data[end] & 0xC0) == 0x80:  # do not cut a UTF-8 sequence in half
                end -= 1
        skip = 0
        if start > 0:
            while skip < end and (data[skip] & 0xC0) == 0x80:
                skip += 1
        return {"id": file_id, "offset": start + skip, "next": start + end, "size": size,
                "eof": start + end >= size, "text": data[skip:end].decode("utf-8", errors="replace")}

    # --- execution report (Phase 2.5, Step 13) ---------------------------------------
    #
    # What the Execution Center (Step 14) shows, read from what the engine saved: `execreport.build` over one reading of
    # state.json (one atomic file holds the execution record, the adaptive record, the history and the pause), the logs
    # the Logs tab lists, process truth and the engine's own read-only predicates (`core.resume_outlook`). No lock is
    # taken, nothing is written, no agent or command is started and the worktree is not fingerprinted.

    def _execution_state(self, project: Project, task_id) -> tuple[Path, dict]:
        path = self.task_path(project, task_id)
        state = self._state(path / "state.json")
        if state is None:
            raise Conflict("The task's state.json cannot be read now: it may be being replaced, or it is not valid JSON. "
                           "Nothing was changed; ask again in a moment.")
        return path, state

    def _execution_reads(self, project: Project, path: Path, state: dict) -> dict:
        """The log IDs the Logs tab lists (never their files) and process truth, for one task."""
        return {"logs": [{key: value for key, value in entry.items() if key != "file"} for entry in self._logs(path)],
                "runtime": runinfo.runtime(path, state, self._owned((project.id, path.name)))}

    def execution_view(self, project: Project, task_id) -> dict:
        """The execution report of one task (`execreport.build`): attempts, budgets, continuations, progress, blocker."""
        path, state = self._execution_state(project, task_id)
        reads = self._execution_reads(project, path, state)
        cfg, config_error = self._config(project)
        merged = None
        if cfg is not None:
            try:
                merged = effective_config(cfg, state)
            except ValueError:
                merged = None
        outlook = resume_outlook(path, state, merged, not providers.simulated())
        section = (cfg or {}).get("execution")
        configured = {"readable": False} if cfg is None else {
            "readable": True, "present": isinstance(section, dict),
            "enabled": isinstance(section, dict) and section.get("enabled") is True,
            "profile": section.get("profile") if isinstance(section, dict) and isinstance(section.get("profile"), str) else None,
            "adaptive": isinstance(section, dict) and section.get("adaptive") is True}
        _raw, ledger, _rows = self._evidence_index(path, state)
        stale = [{"check": name, "records": [item.evidence for item in found],
                  "causes": sorted({str(cause) for item in found for cause in item.causes})}
                 for name, found in sorted(provenance.overview(ledger)["reverify"].items())]
        return execreport.build(
            state, **reads, record_missing=outlook["record_missing"], lost=outlook["lost"], stale=stale,
            configured=configured,
            admission={"checked": state.get("phase") in ("develop", "review"), "refusal": outlook["refusal"]},
            resume={"waits": outlook["waits"], "refuses": outlook["refuses"]})

    def execution_attempts(self, project: Project, task_id, query: dict) -> dict:
        """One page of a task's attempts, by attempt number."""
        path, state = self._execution_state(project, task_id)

        def first(name: str, default: str) -> str:
            return (query.get(name) or [default])[0]

        return execreport.page(state, **self._execution_reads(project, path, state), offset=first("offset", "0"),
                               limit=first("limit", str(execreport.PAGE)))

    def execution_attempt(self, project: Project, task_id, attempt_id) -> dict:
        """One attempt of a task with every log it lists. An ID that is not an attempt ID is refused before anything is read."""
        if execreport.attempt_id(attempt_id) is None:
            raise FileNotFoundError("Attempt not found")
        path, state = self._execution_state(project, task_id)
        try:
            return execreport.one(state, attempt_id, **self._execution_reads(project, path, state))
        except KeyError:
            raise FileNotFoundError("Attempt not found") from None

    def activity_page(self, project: Project, task_id, cursor=None, before=None, limit=activity.PAGE_EVENTS) -> dict:
        """One page of the task's activity journal: its end, or what follows or precedes a cursor."""
        return activity.read(self.task_path(project, task_id), cursor, before=before, limit=int(limit))

    def task_files(self, project: Project, task_id) -> dict:
        """Changed files of a task worktree with a bounded diff. Read-only Git, no external diff tools."""
        path = self.task_path(project, task_id)
        state = self._state(path / "state.json") or {}
        result = {"available": False, "reason": None, "worktree": state.get("worktree"),
                  "base_sha": state.get("base_sha"), "branch": f"patchrondo/{task_id}",
                  "files": [], "stat": "", "diff": "", "truncated": False, "untracked": []}
        worktree = Path(state["worktree"]) if isinstance(state.get("worktree"), str) else None
        if worktree is None or not worktree.is_dir():
            result["reason"] = "The task worktree was not found"
            return result
        try:
            status, _ = _git(worktree, "status", "--short", "--untracked-files=all")
            result["stat"], _ = _git(worktree, "diff", "--no-ext-diff", "--no-textconv", "--no-color", "--stat", "HEAD")
            result["diff"], result["truncated"] = _git(
                worktree, "diff", "--no-ext-diff", "--no-textconv", "--no-color", "HEAD", limit=DIFF_LIMIT)
        except (OSError, RuntimeError) as exc:
            result["reason"] = str(exc)[:300]
            return result
        root = worktree.resolve()
        for line in status.splitlines():
            code, name = line[:2], line[3:]
            result["files"].append({"code": code.strip() or "?", "path": name})
            if code != "??" or len(result["untracked"]) >= UNTRACKED_FILES:
                continue
            # New files are not part of `git diff HEAD`: show their text, never following links out.
            target = root / name.strip('"')
            entry = {"path": name, "size": None, "text": None, "note": None}
            try:
                if target.is_symlink() or not target.is_file() or not target.resolve().is_relative_to(root):
                    entry["note"] = "Not a regular file inside the worktree"
                else:
                    entry["size"] = target.stat().st_size
                    with target.open("rb") as stream:
                        data = stream.read(UNTRACKED_BYTES + 1)
                    if b"\0" in data[:8192]:
                        entry["note"] = "Binary file"
                    else:
                        entry["text"] = data[:UNTRACKED_BYTES].decode("utf-8", errors="replace")
                        if len(data) > UNTRACKED_BYTES:
                            entry["note"] = "Truncated"
            except OSError as exc:
                entry["note"] = str(exc)[:200]
            result["untracked"].append(entry)
        result["available"] = True
        return result

    # --- runs -----------------------------------------------------------------------

    @staticmethod
    def _run_command(project: Project, task_id: str, flags: list[str]) -> list[str]:
        return [sys.executable, "-m", "patchrondo", "--home", str(project.home), "run", task_id, *flags]

    def track(self, key: tuple[str, str], process: subprocess.Popen) -> None:
        with self.runs:
            # Reap finished runs so they do not linger as zombies on POSIX.
            for other, processes in list(self.children.items()):
                alive = [child for child in processes if child.poll() is None]
                if alive:
                    self.children[other] = alive
                else:
                    del self.children[other]
            self.children.setdefault(key, []).append(process)

    @contextmanager
    def run_slot(self, key: tuple[str, str]):
        """Mark a run start in progress; refused once closing or while the same task is being started."""
        with self.runs:
            if self.closing:
                raise Conflict("PatchRondo is shutting down")
            if key in self.starting_tasks:
                raise Conflict("This task is already being started")
            self.starting_tasks.add(key)
            self.starting += 1
        try:
            yield
        finally:
            with self.runs:
                self.starting_tasks.discard(key)
                self.starting -= 1
                self.runs.notify_all()

    def close_runs(self, timeout: float = 30) -> RunsAtExit:
        """Refuse new run starts, wait for those in progress and report what may still run."""
        with self.runs:
            self.closing = True
            self.runs.wait_for(lambda: self.starting == 0, timeout)
            # After a timeout, `pending` starts may still launch a run: callers must keep its files.
            active = [child for processes in self.children.values() for child in processes if child.poll() is None]
            return RunsAtExit(active, self.starting)

    def start_run(self, project: Project, task_id, payload: dict) -> dict:
        """Start `patchrondo run` in its own process group; its lock prevents concurrent runs.

        `auto_resume` true/false is passed as --auto-resume/--no-auto-resume; null
        leaves the configured default. `unlock` passes --unlock, which the engine
        honors only after its own check of every recorded process. A run that
        exits with an error during the first moments is reported, not shown as
        started.

        `draft_tests` starts `patchrondo run --draft-tests` instead: the task's
        developer writes tests while the task waits for the test consent
        (`core.draft_tests`). It is a real agent call, so it needs `confirm`
        true, and it never retries.
        """
        auto_resume, unlock = payload.get("auto_resume"), payload.get("unlock", False)
        draft = payload.get("draft_tests", False)
        if auto_resume is not None and type(auto_resume) is not bool:
            raise ValueError("auto_resume must be true, false or null")
        if type(unlock) is not bool:
            raise ValueError("unlock must be a JSON boolean (true/false)")
        if type(draft) is not bool:
            raise ValueError("draft_tests must be a JSON boolean (true/false)")
        if set(payload) - {"auto_resume", "unlock", "draft_tests", "confirm"} or ("confirm" in payload and not draft):
            raise ValueError("Unknown run option")
        if draft and payload.get("confirm") is not True:
            raise ValueError("Writing tests calls the task's developer agent and uses your plan's quota: confirm it")
        if draft and auto_resume is not None:
            raise ValueError("Writing tests never retries: auto_resume must be left out")
        path = self.task_path(project, task_id)
        key = (project.id, task_id)
        with self.run_slot(key):
            state = read_json(path / "state.json")
            status = state.get("status")
            if status in {"done", "blocked"}:
                raise Conflict(f"Task is {status} and cannot be run again")
            error = state.get("last_error")
            if draft and not (status == "paused" and state.get("phase") == "test" and isinstance(error, dict)
                              and error.get("kind") == "tests_disabled"):
                raise Conflict("Tests can be written this way only while the task waits for the test consent")
            runtime = runinfo.runtime(path, state, self._owned(key))
            if runtime["lock"] is not None:
                if not unlock:
                    raise Conflict("The task lock is present: a run is active, or it ended abruptly"
                                   if runtime["activity"] != "running" else "Task is already running")
                if not runtime["can_unlock"]:
                    if os.name != "posix" and runtime["activity"] == "stale_lock":
                        # Step 15B.3: the dashboard offers no unlock on native Windows; the CLI checks and explains.
                        raise Conflict("The lock is not released from the dashboard on native Windows: run "
                                       f"patchrondo resume {task_id} --unlock in a terminal. It removes the lock only "
                                       "after showing that the run and every process it recorded have ended")
                    raise Conflict("The lock cannot be released here: its process may still be running, or this "
                                   "platform cannot verify it")
            elif unlock:
                raise Conflict("There is no lock to release")
            if runtime["activity"] == "starting":
                raise Conflict("A run for this task is already starting")
            if runtime["activity"] == "exiting":
                raise Conflict("The previous run of this task is ending: start again once it has")
            if runtime["waiting_process"] and auto_resume is not False:
                raise Conflict("A process is already waiting to retry this task. Stop it, or run once now "
                               "without automatic recovery")
            if runtime["waiting_unverified"] and auto_resume is not False:
                raise Conflict("A process was recorded as waiting to retry this task and this computer cannot verify "
                               f"it ({_unverified(path, runtime)}). Until then, run once now without automatic recovery")
            cfg = config(project.home)
            if not Path(str(state.get("worktree"))).is_dir():
                raise Conflict("The task worktree was not found")
            flags = (["--unlock"] if unlock else []) + (["--draft-tests"] if draft else []) + \
                    ([] if auto_resume is None else ["--auto-resume" if auto_resume else "--no-auto-resume"])
            auto = False if draft else recovery.active(effective_config(cfg, state), auto_resume)
            fd = os.open(path / RUN_LOG, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "ab") as log:
                what = "tests asked of the developer" if draft else "run started"
                log.write(f"\n=== {now()} · {what} from the dashboard ===\n".encode())
                log.flush()
                extra = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt"
                         else {"start_new_session": True})
                # The child runs from the state directory: make inherited entries absolute.
                inherited = [os.path.abspath(entry) for entry in os.environ.get("PYTHONPATH", "").split(os.pathsep) if entry]
                # The run is given the project's own state directory: tell it where the global agent settings are.
                env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PATCHRONDO_UI_CHILD": "1",
                       agents.WORKSPACE: str(self.ws.root), "PYTHONPATH": os.pathsep.join([PACKAGE_ROOT, *inherited])}
                process = subprocess.Popen(self.run_command(project, task_id, flags), cwd=project.home,
                                           stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                           env=env, **extra)
            self.track(key, process)
            self.changed.set()
            try:
                code = process.wait(timeout=STARTUP_GRACE_SECONDS)
            except subprocess.TimeoutExpired:
                return {"started": True, "auto_resume": auto}
            finally:
                self.changed.set()
            if code not in (0, 2):  # 0 = done, 2 = paused/blocked; anything else is a failure to run
                lines = (_text(path / RUN_LOG, tail=True) or "").strip().splitlines()
                raise RuntimeError(f"Run exited immediately (code {code}): {lines[-1] if lines else 'see the Run log'}")
            return {"started": True, "auto_resume": auto, "finished": True, "code": code}

    def repair_task(self, project: Project, task_id, payload: dict) -> dict:
        """Check the environment of a task again and apply the repairs that are allowed. No model is called.

        Unattended repairs are tried again; a repair that is the user's
        decision is applied only when `confirm` names it. The check holds the
        task lock, so it never overlaps a run, and its record and events are
        saved with the task like those of a run. With `resume`, a task that
        is ready afterwards is started.
        """
        confirm, resume = payload.get("confirm", []), payload.get("resume", False)
        if set(payload) - {"confirm", "resume"}:
            raise ValueError("Unknown repair option")
        if not isinstance(confirm, list) or set(confirm) - CONFIRMABLE_REPAIRS:
            raise ValueError(f"confirm may only list: {', '.join(sorted(CONFIRMABLE_REPAIRS))}")
        if type(resume) is not bool:
            raise ValueError("resume must be a JSON boolean (true/false)")
        path = self.task_path(project, task_id)
        key = (project.id, task_id)
        with self.run_slot(key):  # no run of this task is started while it is being checked
            try:
                with TaskLock(path):
                    state = read_json(path / "state.json")
                    if state.get("status") in {"done", "blocked"}:
                        raise Conflict(f"Task is {state['status']}: there is nothing to repair")
                    worktree = state.get("worktree")
                    if not isinstance(worktree, str) or not Path(worktree).is_dir():
                        raise Conflict("The task worktree was not found")
                    cfg = config(project.home)
                    previous = state.get("environment") if isinstance(state.get("environment"), dict) else None
                    record = self.environment.check(project.home, state, live=not providers.simulated(),
                                                    confirmed=tuple(confirm), previous=previous,
                                                    repository=Path(cfg["repository"]))
                    record_environment(state, record)
                    state["updated_at"] = now()
                    save_json(path / "state.json", state)
            except LockBusy as exc:
                raise Conflict("The task is running or its lock is present: it cannot be checked now") from exc
            finally:
                self.changed.set()
        result = {"ready": record["status"] == "ready",
                  "environment": {name: record.get(name) for name in ENVIRONMENT_FIELDS}}
        if resume and result["ready"]:
            try:
                result["run"] = self.start_run(project, task_id, {})
            except (Conflict, RuntimeError, OSError) as exc:
                result["run_error"] = str(exc)  # the check itself succeeded and is saved
        return result

    def stop_run(self, project: Project, task_id, payload: dict | None = None) -> dict:
        """Stop the run of a task: it pauses at its last checkpoint, or stops waiting and keeps the retry plan.

        POSIX: the verified processes are interrupted, as Ctrl+C in their
        terminal would (`run_id` is not needed and not read). Native Windows
        (Step 15B.2): a request to the run the page named (`run_id`), which
        the run carries out itself (`control.py`); the answer is the stop's
        status once the run answered (`STOP_REQUESTED` until its processes
        are shown ended), `ALREADY_STOPPED` when that run had ended, or a
        refusal (`StopRefused`) with its code. Nothing names a PID.
        """
        payload = payload or {}
        if set(payload) - {"run_id"}:
            raise ValueError("Unknown stop option")
        if os.name != "posix":
            if not control.enabled():
                raise Conflict("Stopping a run from here is not available on native Windows. Press Ctrl+C in the "
                               "terminal of that run, or let it reach its next pause")
            path = self.task_path(project, task_id)
            state = read_json(path / "state.json")
            try:
                found = control.request_stop(path, state, task_id, payload.get("run_id"))
            except control.Refused as exc:
                raise StopRefused(exc.code) from exc
            finally:
                self.changed.set()
            if found["status"] == control.REFUSED:
                raise StopRefused(found["code"])
            return {"stop": found}
        path = self.task_path(project, task_id)
        state = read_json(path / "state.json")
        # The numbers stay here: the page is told how many verified processes were interrupted (Step 15B.3).
        targets = [entry["pid"] for entry in runinfo.processes(path, self._owned((project.id, task_id)))
                   if entry["state"] == "alive"]
        if not targets:
            raise Conflict("No verified process is attached to this task")
        for pid in targets:
            try:
                os.kill(pid, signal.SIGINT)
            except ProcessLookupError:
                pass
        self.changed.set()
        return {"signalled": len(targets)}

    # --- snapshot -------------------------------------------------------------------

    def about(self) -> dict:
        return {"version": __version__, "home": str(self.ws.root), "platform": self.platform(),
                "agents": sorted(VALID_AGENTS), "task_overrides": {key: list(value) for key, value in TASK_OVERRIDES.items()},
                "limits": {"workflow": {key: list(value) for key, value in WORKFLOW_LIMITS.items()}}}


def dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
