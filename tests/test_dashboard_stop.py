"""Stopping a run from the dashboard (Phase 2.5, Step 15B.2), on real local processes.

On native Windows the run, not the dashboard, owns the job object of each
supervised agent call, so a stop is a request the run carries out itself
(`control.py`): the dashboard writes it for the run the page named, once it
verified that run, and a thread of the run (`control.Watcher`) checks it and
calls `process.request_stop`, which terminates only the job objects the run
holds and lets no process start afterwards. These tests drive that path with
real processes and fake providers only: a "heartbeat" grandchild writes a file
every 50 ms, so a stopped tree is one whose heartbeat stops, and an unrelated
heartbeat must go on.

Tests that need a job object run on native Windows only; a skip is not a pass.
The rest (the run's checks, the dashboard's checks, the engine's boundaries)
run everywhere: there the stop is requested of the run directly, and a call
held by a process group (POSIX) is not signalled by the request; it ends by
itself and the next boundary stops the run.
"""
import contextlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import ScriptedCLI, ServerCase  # noqa: E402
import test_auto_continuation  # noqa: E402  (modules, not classes: a class imported here would be collected twice)
import test_budgets  # noqa: E402
from test_supervision import TreeCase, beating, stops, wait_for  # noqa: E402

import patchrondo  # noqa: E402
from patchrondo import control, core, execution, procinfo, process, recovery, runinfo  # noqa: E402
from patchrondo.core import draft_tests  # noqa: E402
from patchrondo.execution import AttemptOutcome, Termination, Unit  # noqa: E402
from patchrondo.storage import read_json, save_json  # noqa: E402

WINDOWS = os.name == "nt"
only_windows = unittest.skipUnless(WINDOWS, "a job object exists on native Windows only")
SRC = str(Path(patchrondo.__file__).resolve().parent.parent)
REQUEST = {"run": "R-0123456789abcdef", "request": "SR-0123456789ab"}
TASK = "T-0123456789ab"
OTHER = "linux:1" if not WINDOWS else "win:1"  # an identity no live process here has
ENABLED = control.enabled  # the real rule, kept before any test replaces it

# Process trees of a fake provider. Every heartbeat writes its PID to `beat.pid`, so `TreeCase` stops it whatever a test showed.
FAMILY = r'''import pathlib, subprocess, sys, time
mode, folder = sys.argv[1], pathlib.Path(sys.argv[2])
folder.mkdir(parents=True, exist_ok=True)
if mode == "beat":          # the provider is the heartbeat itself
    (folder / "beat.pid").write_text(str(__import__("os").getpid()))
    end = time.time() + float(sys.argv[3] if len(sys.argv) > 3 else 120)
    while time.time() < end:
        (folder / "beat").write_text(repr(time.monotonic()))
        time.sleep(0.05)
elif mode == "parent":      # a provider with a live child
    subprocess.Popen([sys.executable, __file__, "beat", str(folder)])
    time.sleep(120)
elif mode == "family":      # a provider with a live child that has a live grandchild
    subprocess.Popen([sys.executable, __file__, "parent", str(folder)])
    time.sleep(120)
elif mode == "short":       # a provider that exits by itself after a second, leaving its child beating for a while
    subprocess.Popen([sys.executable, __file__, "beat", str(folder), "30"])
    while not (folder / "beat").exists():
        time.sleep(0.02)
    time.sleep(1.0)
elif mode == "quick":       # shows that it ran, and exits
    (folder / "ran").write_text("yes")
elif mode == "slow":
    time.sleep(1.0)
    (folder / "ran").write_text("yes")
'''


class Clean:
    """The stop of a run is state of the process: every test starts and ends without one."""

    def setUp(self):
        process.clear_stop()
        self.addCleanup(process.clear_stop)
        super().setUp()


def ask(path: Path, for_run: str, rid: str = "SR-0123456789ab", **override) -> dict:
    """Write the request for `for_run` as the dashboard writes it, naming this process as the run."""
    request = {"version": control.VERSION, "kind": "stop", "task": TASK, "run": for_run, "request": rid, "pid": os.getpid(),
               "start": procinfo.identity(), "reason": "user_requested", "requested_at": "2026-11-25T10:00:00+00:00",
               **override}
    file = path / control.FOLDER / f"stop-{for_run}.json"
    file.parent.mkdir(parents=True, exist_ok=True)
    save_json(file, request)
    return request


def answer(path: Path, run: str) -> dict | None:
    file = path / control.FOLDER / f"stop-{run}.answer.json"
    return read_json(file) if file.exists() else None


def waited(condition, within: float = 30.0) -> bool:
    deadline = time.monotonic() + within
    while not condition():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.02)
    return True


# --- the run's own stop, on real process trees --------------------------------------------------------------------

class ProcessStopTests(Clean, TreeCase):
    def setUp(self):
        super().setUp()
        self.family = self.folder / "family.py"
        self.family.write_text(FAMILY, encoding="utf-8", newline="\n")

    def call(self, mode: str, *, supervise=True, tree=False, launch=None, folder=None, timeout=60):
        return process.execute([sys.executable, str(self.family), mode, str(folder or self.folder)], self.folder,
                               timeout=timeout, pid_file=self.pid_file, supervise=supervise, tree=tree, launch=launch)

    def in_thread(self, mode: str, **options) -> tuple[threading.Thread, dict]:
        out = {}

        def work():
            try:
                out["result"] = self.call(mode, **options)
            except BaseException as exc:  # noqa: BLE001 - what the call raised is what the test looks at
                out["raised"] = exc
        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        return thread, out

    def ours(self, proc: subprocess.Popen) -> bool:
        """Whether `proc` is the test's own call. Without /proc (macOS) `procinfo.identity` asks `ps` through
        `Popen.communicate` too, while the call is being held: a patched `communicate` must not stop the run there."""
        return str(self.family) in proc.args

    def unrelated(self) -> Path:
        other = self.folder / "unrelated"
        other.mkdir()
        proc = subprocess.Popen([sys.executable, str(self.family), "beat", str(other)])
        self.addCleanup(lambda: (proc.kill(), proc.wait(10)))
        wait_for(other / "beat")
        return other

    @only_windows
    def test_a_stop_ends_the_call_its_child_and_its_grandchild_and_nothing_else(self):
        other = self.unrelated()
        for mode in ("beat", "parent", "family"):
            with self.subTest(mode=mode):
                process.clear_stop()
                folder = self.folder / mode
                launch = process.Launch()
                thread, out = self.in_thread(mode, launch=launch, folder=folder)
                wait_for(folder / "beat")
                self.assertTrue(beating(folder))
                self.assertEqual(process.request_stop(REQUEST), process.STOP_ACCEPTED)
                thread.join(15)
                self.assertFalse(thread.is_alive())
                self.assertIsInstance(out.get("raised"), process.Stopped)
                self.assertEqual(out["raised"].brief(), {"reason": "dashboard_stop", **REQUEST})
                self.assertTrue(stops(folder))
                self.assertEqual((launch.stopped, launch.tree_ended, launch.kill_refused), (True, True, False))
                self.assertEqual(process.stop_outcome(), {"requested": True, "stopped": 1, "unconfirmed": 0,
                                                          "terminate_failed": False})
                self.assertFalse(self.pid_file.exists())
                self.assertEqual(procinfo.tree_state(launch.recorded())[0], procinfo.ALIVE)  # its owner is this process
        self.assertTrue(beating(other))

    @only_windows
    def test_a_stop_while_it_is_still_suspended_never_lets_it_run(self):
        launch = process.Launch(on_start=lambda: process.request_stop(REQUEST))
        with self.assertRaises(process.Stopped):
            self.call("quick", launch=launch)
        self.assertFalse((self.folder / "ran").exists())
        self.assertEqual((launch.tree_ended, launch.kill_refused), (True, False))
        self.assertEqual(process.stop_outcome()["unconfirmed"], 0)

    def test_a_stop_as_the_call_ends_by_itself_is_an_interruption_and_its_end_is_confirmed(self):
        real = subprocess.Popen.communicate

        def communicate(proc, *args, **kwargs):
            found = real(proc, *args, **kwargs)
            if self.ours(proc):
                process.request_stop(REQUEST)  # the stop arrives as the call's own end is seen
            return found

        launch = process.Launch()
        with patch.object(subprocess.Popen, "communicate", communicate), self.assertRaises(process.Stopped):
            self.call("quick", launch=launch)
        self.assertTrue((self.folder / "ran").exists())
        self.assertEqual((launch.stopped, launch.tree_ended, launch.kill_refused), (True, True, False))
        self.assertEqual((process.stop_outcome()["stopped"], process.stop_outcome()["unconfirmed"]), (1, 0))

    def test_a_stop_whose_end_is_not_shown_is_counted_unconfirmed(self):
        real = subprocess.Popen.communicate

        def communicate(proc, *args, **kwargs):
            found = real(proc, *args, **kwargs)
            if self.ours(proc):
                process.request_stop(REQUEST)
            return found

        refused = patch.object(process._Job, "empty_within", return_value=False) if WINDOWS \
            else patch("patchrondo.process._kill_group", return_value=True)
        launch = process.Launch()
        with patch.object(subprocess.Popen, "communicate", communicate), refused, self.assertRaises(process.Stopped):
            self.call("quick", launch=launch)
        self.assertTrue(launch.kill_refused)
        self.assertEqual((process.stop_outcome()["stopped"], process.stop_outcome()["unconfirmed"]), (1, 1))

    def test_a_failure_while_the_run_stops_is_the_stop(self):
        real = subprocess.Popen.communicate

        def communicate(proc, *args, **kwargs):
            found = real(proc, *args, **kwargs)
            if not self.ours(proc):
                return found
            process.request_stop(REQUEST)
            raise OSError("the pipe went away as its job was terminated")

        with patch.object(subprocess.Popen, "communicate", communicate), self.assertRaises(process.Stopped) as caught:
            self.call("quick")
        self.assertIsInstance(caught.exception.__context__, OSError)
        self.assertEqual(process.stop_outcome()["stopped"], 1)

    def test_a_stop_accepted_as_the_process_is_created_stops_it_before_it_counts_as_started(self):
        started = []
        launch = process.Launch(on_start=lambda: started.append(True),
                                on_launch=lambda: process.request_stop(REQUEST))  # after `_spawn` looked
        with self.assertRaises(process.Stopped):
            self.call("slow", launch=launch)
        self.assertEqual(started, [])
        self.assertFalse(self.pid_file.exists())
        self.assertTrue(launch.stopped)
        self.assertFalse((self.folder / "ran").exists())

    def test_after_a_stop_nothing_is_started_not_even_its_launch_record(self):
        self.assertEqual(process.request_stop(REQUEST), process.STOP_ACCEPTED)
        launched = []
        launch = process.Launch(on_launch=lambda: launched.append(True))
        for supervise in (True, False):
            with self.subTest(supervise=supervise), self.assertRaises(process.Stopped):
                self.call("quick", supervise=supervise, launch=launch)
        self.assertEqual(launched, [])
        self.assertFalse((self.folder / "ran").exists() or self.pid_file.exists())
        self.assertEqual(process.stop_outcome()["stopped"], 0)
        with self.assertRaises(process.Stopped):
            process.stop_sleep(30)  # the wait for a planned retry ends at once

    def test_a_repeated_request_is_answered_once(self):
        self.assertEqual(process.request_stop(REQUEST), process.STOP_ACCEPTED)
        self.assertEqual(process.request_stop({"run": REQUEST["run"], "request": "SR-ffffffffffff"}), process.STOP_ALREADY)
        self.assertEqual(process.stop_requested(), REQUEST)  # the first request stays the one accepted

    def test_a_process_no_job_object_holds_refuses_the_stop_and_changes_nothing(self):
        process._control.active[0] = (None, None, process.CHILD)
        self.addCleanup(process._control.active.pop, 0, None)
        self.assertEqual(process.request_stop(REQUEST), process.CALL_NOT_HELD)
        self.assertIsNone(process.stop_requested())
        process.check_stop()  # nothing raised: no stop was set

    @only_windows
    def test_a_real_call_no_job_object_holds_is_never_stopped_from_here(self):
        thread, out = self.in_thread("slow", supervise=False, tree=False)
        self.assertTrue(waited(lambda: bool(process._control.active)))
        self.assertEqual(process.request_stop(REQUEST), process.CALL_NOT_HELD)
        thread.join(15)
        self.assertEqual(out["result"].returncode, 0)  # it ran to its end, untouched
        self.assertTrue((self.folder / "ran").exists())

    @only_windows
    def test_a_job_the_system_refuses_to_terminate_leaves_the_stop_unconfirmed(self):
        # As a TerminateJobObject refused for lack of access: the call goes on to its own end, and its child is left.
        launch = process.Launch()
        with patch.object(process._Job, "kill", return_value=False), patch("patchrondo.process.GROUP_SECONDS", 0.5):
            thread, out = self.in_thread("short", launch=launch)
            wait_for(self.folder / "beat")
            self.assertEqual(process.request_stop(REQUEST), process.TERMINATE_FAILED)
            thread.join(30)
        self.assertIsInstance(out.get("raised"), process.Stopped)
        self.assertEqual((launch.kill_refused, launch.tree_ended), (True, False))
        self.assertEqual(process.stop_outcome(), {"requested": True, "stopped": 1, "unconfirmed": 1, "terminate_failed": True})
        self.assertTrue(stops(self.folder))  # closing the job, set to stop its processes, ended the child; nothing said so

    @only_windows
    def test_a_job_that_cannot_be_asked_how_many_processes_run_is_never_taken_for_empty(self):
        launch = process.Launch()
        with patch.object(process._Job, "active", return_value=None), patch("patchrondo.process.GROUP_SECONDS", 0.3):
            thread, out = self.in_thread("family", launch=launch)
            wait_for(self.folder / "beat")
            self.assertEqual(process.request_stop(REQUEST), process.STOP_ACCEPTED)
            thread.join(30)
        self.assertIsInstance(out.get("raised"), process.Stopped)
        self.assertEqual((launch.kill_refused, launch.tree_ended), (True, False))
        self.assertEqual(process.stop_outcome()["unconfirmed"], 1)
        self.assertTrue(stops(self.folder))


# --- the run's watcher ----------------------------------------------------------------------------------------------

class WatcherTests(Clean, unittest.TestCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name).resolve()
        self.run = control.new_run_id()
        self.state({"id": TASK, "status": "paused", "history": []})

    def state(self, value: dict) -> None:
        save_json(self.path / "state.json", value)

    def watcher(self, run="default") -> control.Watcher:
        return control.Watcher(self.path, TASK, self.run if run == "default" else run, poll=60)

    def test_a_request_for_this_run_is_accepted_and_its_end_answered(self):
        with self.watcher() as watcher:
            self.assertEqual(process.run_id(), self.run)
            ask(self.path, self.run)
            watcher.check()
            self.assertEqual(process.stop_requested(), {"run": self.run, "request": "SR-0123456789ab"})
            said = answer(self.path, self.run)
            self.assertEqual((said["status"], said["code"], said["request"]), ("accepted", None, "SR-0123456789ab"))
        said = answer(self.path, self.run)
        self.assertEqual((said["status"], said["outcome"]), ("ended", "stopped"))
        self.assertIsNone(process.run_id())

    def test_a_request_that_names_another_task_run_or_process_is_refused(self):
        for number, (key, value) in enumerate((("task", "T-ffffffffffff"), ("run", "R-ffffffffffffffff"),
                                               ("pid", os.getpid() + 1), ("start", OTHER), ("version", 2), ("kind", "kill"))):
            with self.subTest(key=key), self.watcher() as watcher:
                process.clear_stop()
                rid = f"SR-{number:012x}"
                ask(self.path, self.run, rid, **{key: value})
                watcher.check()
                self.assertIsNone(process.stop_requested())
                self.assertEqual((answer(self.path, self.run)["status"], answer(self.path, self.run)["code"]),
                                 ("refused", "request_mismatch"))

    def test_each_request_is_read_once_and_a_new_one_after_a_refusal_is_read_again(self):
        with self.watcher() as watcher:
            ask(self.path, self.run, "SR-000000000001", task="T-ffffffffffff")
            watcher.check()
            watcher.check()
            self.assertEqual(answer(self.path, self.run)["status"], "refused")
            ask(self.path, self.run, "SR-000000000002")
            watcher.check()
            self.assertEqual((answer(self.path, self.run)["status"], answer(self.path, self.run)["request"]),
                             ("accepted", "SR-000000000002"))

    def test_while_a_process_no_job_object_holds_runs_the_request_is_refused(self):
        process._control.active[0] = (None, None, process.CHILD)
        self.addCleanup(process._control.active.pop, 0, None)
        with self.watcher() as watcher:
            ask(self.path, self.run)
            watcher.check()
            self.assertEqual((answer(self.path, self.run)["status"], answer(self.path, self.run)["code"]),
                             ("refused", "call_not_held"))
            self.assertIsNone(process.stop_requested())
        self.assertEqual(answer(self.path, self.run)["status"], "refused")  # no end is claimed for a stop never accepted

    def test_without_a_run_id_it_reads_nothing(self):
        with self.watcher(run=None) as watcher:
            self.assertIsNone(watcher.thread)
            self.assertIsNone(process.run_id())
            watcher.check()
        self.assertIsNone(process.stop_requested())

    def test_how_the_stop_ended_is_read_from_the_processes_and_the_state_left(self):
        # The last case: a record that cannot be read is never taken for one whose calls all ended.
        for saved, extra, outcome in (({"status": "done"}, None, "finished"), ({"status": "running"}, None, "state_running"),
                                      ("not json", None, "state_unreadable"), ({"status": "paused"}, "unconfirmed", "tree_unconfirmed"),
                                      ({"status": "paused", "execution": None}, None, "tree_unconfirmed")):
            with self.subTest(outcome=outcome):
                process.clear_stop()
                if isinstance(saved, str):
                    (self.path / "state.json").write_text(saved, encoding="utf-8")
                else:
                    self.state({"id": TASK, "history": [], **saved})
                with self.watcher() as watcher:
                    ask(self.path, self.run, f"SR-{len(outcome):012x}")
                    watcher.check()
                    if extra == "unconfirmed":
                        process._stopped(False)
                self.assertEqual(answer(self.path, self.run)["outcome"], outcome)

    def test_a_request_that_arrives_as_the_run_ends_is_answered_as_too_late(self):
        self.state({"id": TASK, "status": "done", "history": []})
        with self.watcher():
            ask(self.path, self.run)
        said = answer(self.path, self.run)
        self.assertEqual((said["status"], said["outcome"]), ("ended", "finished"))
        self.assertEqual(control.status(self.path, {"history": [{"event": "run_started", "run": self.run}]})["status"],
                         control.ALREADY)


# --- the dashboard's checks before it writes a request ----------------------------------------------------------------

class AvailabilityTests(Clean, unittest.TestCase):
    """This process stands in for the run: its marker and the lock name it with its real identity."""

    def setUp(self):
        super().setUp()
        enabled = patch("patchrondo.control.enabled", return_value=True)
        enabled.start()
        self.addCleanup(enabled.stop)
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name).resolve()
        self.run = control.new_run_id()
        self.saved = {"id": TASK, "status": "running", "execution": {}, "history": [{"event": "run_started", "run": self.run}]}
        self.marker()
        self.lock()

    def marker(self, start="mine", run="mine", auto_resume=False) -> None:
        save_json(self.path / runinfo.MARKERS / f"{os.getpid()}.json",
                  {"pid": os.getpid(), "start": procinfo.identity() if start == "mine" else start, "since": "x",
                   "auto_resume": auto_resume, **({"run_id": self.run if run == "mine" else run} if run else {})})

    def lock(self, start="mine") -> None:
        save_json(self.path / ".run.lock", {"pid": os.getpid(), "time": "x",
                                            "start": procinfo.identity() if start == "mine" else start})

    def process_file(self, name="developer.active-process.json", **fields) -> Path:
        file = self.path / "runs" / "iteration-001" / "develop" / "attempt-001" / name
        save_json(file, {"pid": 4242, "command": "claude", **fields})
        return file

    def held(self) -> dict:
        return {"tree": process.JOB, "kill_on_close": True, "owner_pid": os.getpid(), "owner_start": procinfo.identity(),
                "start": "win:5"}

    def why(self) -> str | None:
        return control.availability(self.path, self.saved)[1]

    def test_a_verified_recorded_run_holding_the_task_can_be_asked_to_stop(self):
        self.process_file(**self.held())
        self.process_file("test-01.active-process.json")  # a test command: the run holds it and decides
        shown = control.view(self.path, self.saved)
        self.assertEqual((shown["via"], shown["available"], shown["why"], shown["run_id"], shown["status"]),
                         ("control", True, None, self.run, None))
        text = json.dumps(shown)
        self.assertFalse(re.search(r'"(pid|start|owner_pid|owner_start|job)"', text))
        self.assertNotIn(procinfo.identity(), text)

    def test_a_process_that_is_not_the_recorded_instance_is_never_the_run(self):
        self.marker(start=OTHER)  # its PID now belongs to another process instance
        self.assertEqual(self.why(), "runner_unverified")
        self.marker()
        self.lock(start=OTHER)
        self.assertEqual(self.why(), "runner_unverified")
        (self.path / ".run.lock").write_text("not json", encoding="utf-8")
        self.assertEqual(self.why(), "runner_unverified")
        # Waiting for a retry, without the lock: only the marker names the run, and its identity decides.
        (self.path / ".run.lock").unlink()
        self.saved.update(status="paused", recovery={"status": "scheduled", "resume_at": "2026-11-25T12:00:00+00:00"})
        self.marker(start=OTHER, auto_resume=True)
        self.assertEqual(self.why(), "no_active_run")
        self.marker(auto_resume=True)
        self.assertIsNone(self.why())

    def test_a_run_without_a_stop_channel_or_without_a_live_process_cannot_be_asked(self):
        self.marker(run=None)
        self.assertEqual(self.why(), "no_control_channel")
        (self.path / runinfo.MARKERS / f"{os.getpid()}.json").unlink()
        (self.path / ".run.lock").unlink()
        self.assertEqual(self.why(), "no_active_run")

    def test_a_run_of_a_task_never_recorded_cannot_be_stopped_while_it_works_but_can_while_it_waits(self):
        self.saved.pop("execution")
        self.assertEqual(self.why(), "not_supervised")
        (self.path / ".run.lock").unlink()
        self.marker(auto_resume=True)
        self.saved.update(status="paused", recovery={"status": "scheduled", "resume_at": "2026-11-25T12:00:00+00:00"})
        self.assertIsNone(self.why())

    def test_a_process_file_held_otherwise_keeps_the_stop_unavailable(self):
        for fields, name, why in ((dict(self.held(), tree=process.CHILD), None, "call_not_held"),
                                  (dict(self.held(), kill_on_close=False), None, "call_not_held"),
                                  (dict(self.held(), owner_pid=os.getpid() + 1), None, "owner_mismatch"),
                                  (dict(self.held(), owner_start=OTHER), None, "owner_mismatch"),
                                  ({}, None, "call_not_held"),
                                  (None, None, "process_file_unreadable")):
            with self.subTest(why=why, fields=fields):
                file = self.process_file(**(fields or {}))
                if fields is None:
                    file.write_text("{", encoding="utf-8")
                self.assertEqual(self.why(), why)
                file.unlink()

    def test_switched_off_nothing_is_offered(self):
        with patch.dict(os.environ, {control.SWITCH: "0"}):
            self.assertFalse(ENABLED())
        with patch.dict(os.environ, {control.SWITCH: "1"}):
            self.assertEqual(ENABLED(), WINDOWS)  # POSIX keeps the signal of earlier versions
        with patch("patchrondo.control.enabled", return_value=False):
            self.assertEqual(self.why(), "switched_off")
            with self.assertRaises(control.Refused) as caught:
                control.request_stop(self.path, self.saved, TASK, self.run, wait=0)
            self.assertEqual(caught.exception.code, "switched_off")

    def test_a_request_names_the_run_the_page_showed(self):
        for run, code in ((None, "run_not_named"), ("R-1", "run_not_named"), ("R-ffffffffffffffff", "stale_run")):
            with self.subTest(run=run):
                with self.assertRaises(control.Refused) as caught:
                    control.request_stop(self.path, self.saved, TASK, run, wait=0)
                self.assertEqual(caught.exception.code, code)
        self.assertFalse((self.path / control.FOLDER).exists())  # nothing written for a refused request

    def test_a_request_is_written_once_and_a_refused_one_may_be_asked_again(self):
        shown = control.request_stop(self.path, self.saved, TASK, self.run, wait=0)
        self.assertEqual((shown["status"], shown["code"], shown["acknowledged"]), (control.REQUESTED, "no_answer", False))
        file = self.path / control.FOLDER / f"stop-{self.run}.json"
        first = read_json(file)
        self.assertEqual((first["task"], first["run"], first["pid"], first["start"]),
                         (TASK, self.run, os.getpid(), procinfo.identity()))
        self.assertEqual(control.request_stop(self.path, self.saved, TASK, self.run, wait=0)["status"], control.REQUESTED)
        self.assertEqual(read_json(file), first)  # asked twice, written once
        self.assertFalse(control.view(self.path, self.saved)["available"])
        self.assertEqual(control.view(self.path, self.saved)["why"], "stop_requested")
        save_json(file.with_name(f"stop-{self.run}.answer.json"),
                  {"run": self.run, "request": first["request"], "status": "refused", "code": "call_not_held"})
        self.assertEqual(control.view(self.path, self.saved)["status"]["status"], control.REFUSED)
        self.assertTrue(control.view(self.path, self.saved)["available"])
        again = control.request_stop(self.path, self.saved, TASK, self.run, wait=0)
        self.assertEqual(again["status"], control.REQUESTED)
        self.assertNotEqual(read_json(file)["request"], first["request"])

    def test_a_run_that_released_the_lock_and_is_ending_is_answered_not_refused(self):
        # Between the run's release of the lock and its own end, its marker lives on: a repeated request (another tab,
        # a second press) is answered where the stop stands, never refused as a run that is starting, and the page
        # never reads the run as lost while it still lives.
        ask(self.path, self.run, task=TASK)
        save_json(self.path / control.FOLDER / f"stop-{self.run}.answer.json",
                  {"run": self.run, "request": "SR-0123456789ab", "status": "accepted", "code": None})
        (self.path / ".run.lock").unlink()
        self.saved.pop("execution")
        written = (self.path / control.FOLDER / f"stop-{self.run}.json").read_bytes()
        shown = control.request_stop(self.path, self.saved, TASK, self.run, wait=0)
        self.assertEqual((shown["status"], shown["code"]), (control.REQUESTED, "accepted"))
        self.assertEqual(control.view(self.path, self.saved)["status"]["status"], control.REQUESTED)
        self.assertEqual((self.path / control.FOLDER / f"stop-{self.run}.json").read_bytes(), written)
        (self.path / runinfo.MARKERS / f"{os.getpid()}.json").unlink()  # the run has ended without its final answer
        self.assertEqual(control.request_stop(self.path, self.saved, TASK, self.run, wait=0)["code"], "runner_lost")

    def test_a_run_that_has_ended_is_already_stopped(self):
        (self.path / ".run.lock").unlink()
        (self.path / runinfo.MARKERS / f"{os.getpid()}.json").unlink()
        self.saved["status"] = "paused"
        shown = control.request_stop(self.path, self.saved, TASK, self.run, wait=0)
        self.assertEqual((shown["status"], shown["code"]), (control.ALREADY, "run_ended"))
        self.assertFalse((self.path / control.FOLDER).exists())

    def test_where_a_stop_stands_follows_the_answer_and_never_reads_unknown_as_stopped(self):
        rid = "SR-0123456789ab"
        ask(self.path, self.run, rid)
        runner, _ = control.availability(self.path, self.saved)
        self.saved.pop("execution")  # a task whose record holds no uncertain call (none was recorded here)
        file = self.path / control.FOLDER / f"stop-{self.run}.answer.json"

        def said(**fields):
            save_json(file, {"run": self.run, "request": rid, **fields})

        cases = [({"status": "accepted", "code": None}, True, (control.REQUESTED, "accepted")),
                 ({"status": "accepted", "code": "terminate_failed"}, True, (control.UNCONFIRMED, "terminate_failed")),
                 ({"status": "accepted", "code": None}, False, (control.UNCONFIRMED, "runner_lost")),
                 ({"status": "ended", "outcome": "stopped"}, False, (control.STOPPED, "stopped")),
                 ({"status": "ended", "outcome": "tree_unconfirmed"}, False, (control.UNCONFIRMED, "tree_unconfirmed")),
                 ({"status": "ended", "outcome": "finished"}, False, (control.ALREADY, "finished")),
                 ({"status": "ended", "outcome": "something new"}, False, (control.UNCONFIRMED, "runner_lost")),
                 ({"status": "refused", "code": "call_not_held"}, True, (control.REFUSED, "call_not_held"))]
        for fields, alive, expected in cases:
            with self.subTest(fields=fields, alive=alive):
                said(**fields)
                shown = control.status(self.path, self.saved, runner if alive else None)
                self.assertEqual((shown["status"], shown["code"]), expected)
        file.unlink()
        self.assertEqual(control.status(self.path, self.saved, runner)["status"], control.REQUESTED)
        self.assertEqual(control.status(self.path, self.saved)["code"], "unanswered")
        # A record that holds the stopped call as uncertain outweighs the run's own word.
        said(status="ended", outcome="stopped")
        self.assertEqual(control.status(self.path, {**self.saved, "execution": None})["status"], control.UNCONFIRMED)
        # A later run without a channel: the earlier stop is no longer this task's current one.
        self.saved["history"].append({"event": "run_started"})
        self.assertIsNone(control.status(self.path, self.saved))


# --- the engine's boundaries ------------------------------------------------------------------------------------------

class EngineStopCase(Clean, test_budgets.BudgetCase):
    """Whole runs whose CLI is a real process (`support.ScriptedCLI`), supervised, with the run's watcher."""

    def setUp(self):
        super().setUp()
        self.scripted = ScriptedCLI(Path(tempfile.mkdtemp(dir=self.home.parent)) / "cli")
        guard = patch("patchrondo.providers.execute", side_effect=self.scripted.execute)
        guard.start()
        self.addCleanup(guard.stop)

    def calls(self, role: str) -> int:
        return sum(1 for call in self.scripted.calls() if call["role"] == role)

    def stopped_run(self, task_id: str, path: Path, role: str | None = None, **options) -> tuple[dict, str]:
        """Run the task as a dashboard run does, and ask it to stop once `role`'s CLI is working (then let the CLI end)."""
        run = control.new_run_id()

        def stop_it():
            if not waited(lambda: self.scripted.reached(role, "working")):
                return
            ask(path, run, task=task_id)
            waited(lambda: (answer(path, run) or {}).get("status") == "accepted", 10)
            self.scripted.release(role, "working")  # on POSIX it ends by itself; on Windows its job was already terminated

        with runinfo.attached(path, False, run), control.Watcher(path, task_id, run, poll=0.02):
            helper = threading.Thread(target=stop_it, daemon=True) if role else None
            if helper:
                helper.start()
            state = self.go(task_id, **options)
            if helper:
                helper.join(30)
        return state, run

    def assert_stopped(self, state: dict, run: str, phase: str) -> None:
        self.assertEqual((state["status"], state["last_error"]["kind"], state["phase"]), ("paused", "interrupted", phase),
                         state["last_error"])
        self.assertEqual(state["last_error"]["stop"], {"reason": "dashboard_stop", "run": run, "request": "SR-0123456789ab"})
        paused = [entry for entry in state["history"] if entry["event"] == "task_paused"][-1]
        self.assertEqual(paused["stop"], state["last_error"]["stop"])
        started = [entry for entry in state["history"] if entry["event"] == "run_started"][-1]
        self.assertEqual(started["run"], run)
        for name in ("review_completed", "code_approved", "task_completed"):
            self.assertNotIn(name, self.events(state))
        self.assertNotEqual((state.get("gate") or {}).get("decision"), "PASS")

    def charged(self, state: dict) -> int:
        return execution.load(state).budget.line(Unit.PROVIDER_CALLS).used


class EngineStopTests(EngineStopCase):
    def test_a_stop_during_development_pauses_the_run_and_charges_the_call_once(self):
        self.configure(tests=False)
        self.scripted.script(developer={"hold": ["working"]})
        task_id, path = self.task()
        state, run = self.stopped_run(task_id, path, "developer")
        self.assert_stopped(state, run, "develop")
        item = execution.load(state).step.last
        self.assertEqual((item.attempt_id, item.outcome, item.termination), ("CX-0001", AttemptOutcome.INTERRUPTED,
                                                                             Termination.STOPPED))
        self.assertEqual((self.calls("developer"), self.calls("reviewer"), self.charged(state)), (1, 0, 1))
        self.assertNotIn("development_completed", self.events(state))
        said = answer(path, run)
        self.assertEqual((said["status"], said["outcome"]), ("ended", "stopped"))
        self.assertEqual(control.status(path, state)["status"], control.STOPPED)
        # A Resume after a confirmed stop is an ordinary run: one new call, charged once.
        process.clear_stop()
        self.scripted.script()
        state = self.go(task_id)
        self.assertEqual((state["last_error"]["kind"], self.calls("developer"), self.charged(state)), ("tests_disabled", 2, 2))
        self.assertIsNone(control.status(path, state))  # the stop belonged to the earlier run

    def test_a_stop_during_review_approves_nothing(self):
        self.scripted.script(reviewer={"hold": ["working"]})
        task_id, path = self.task()
        state, run = self.stopped_run(task_id, path, "reviewer")
        self.assert_stopped(state, run, "review")
        item = execution.load(state).step.last
        self.assertEqual((item.role, item.outcome, item.termination), ("reviewer", AttemptOutcome.INTERRUPTED, Termination.STOPPED))
        self.assertIsNone(state["review"])
        self.assertEqual(state["acceptance"]["code"]["status"], "PENDING")
        self.assertEqual((self.calls("developer"), self.calls("reviewer")), (1, 1))

    def test_a_stop_between_development_and_review_starts_no_review(self):
        real = self.spy.check

        def check(home, state, *, live, **options):
            if options.get("reviewer_only"):
                process.request_stop({"run": REQUEST["run"], "request": "SR-0123456789ab"})
            return real(home, state, live=live, **options)

        self.spy.check = check
        task_id, path = self.task()
        state = self.go(task_id)
        self.assertEqual((state["status"], state["last_error"]["kind"]), ("paused", "interrupted"))
        self.assertEqual(self.calls("reviewer"), 0)
        self.assertEqual([entry["attempt"] for entry in state["history"] if entry["event"] == "attempt_started"], ["CX-0001"])

    def test_a_stop_during_a_checkpoint_save_lets_the_save_finish_and_stops_at_the_next_boundary(self):
        real = core._save
        seen = []

        def save(path, state):
            if not seen and state["phase"] == "test" and "development_completed" in self.events(state):
                seen.append(True)
                process.request_stop(REQUEST)
            return real(path, state)

        task_id, path = self.task()
        with patch("patchrondo.core._save", side_effect=save):
            state = self.go(task_id)
        self.assertTrue(seen)
        self.assertEqual((state["status"], state["last_error"]["kind"], state["phase"]), ("paused", "interrupted", "test"))
        self.assertEqual(self.saved(path), state)
        self.assertIn("development_completed", self.events(state))
        self.assertEqual(execution.load(state).step.last.outcome, AttemptOutcome.COMPLETED)
        self.assertEqual(self.calls("reviewer"), 0)
        self.assertNotIn("command", [record.get("kind") for record in core.evidence.read(path).records])

    def test_a_stop_while_waiting_for_a_planned_retry_starts_no_retry(self):
        cfg = read_json(self.home / "config.json")
        cfg["recovery"]["enabled"] = True
        save_json(self.home / "config.json", cfg)
        self.scripted.script(developer={"quota_once": True})
        clock = test_budgets.Clock()
        for where in ("wait", "loop"):
            with self.subTest(where=where):
                process.clear_stop()
                task_id, path = self.task()
                before = self.calls("developer")
                (self.scripted.folder / "developer.quota_once.once").unlink(missing_ok=True)

                slept = []

                def sleep(seconds):
                    slept.append(seconds)
                    if len(slept) > 3:  # a wait that a stop does not end would never end here (the clock never moves)
                        raise AssertionError("the wait went on after the stop")
                    process.request_stop(REQUEST)
                    process.stop_sleep(seconds)

                real = core.run_task

                def run_task(*args, **kwargs):
                    found = real(*args, **kwargs)
                    process.request_stop(REQUEST)
                    return found

                runner = patch("patchrondo.core.run_task", side_effect=run_task) if where == "loop" else contextlib.nullcontext()
                with runner:
                    state = recovery.supervise(self.home, task_id, auto_resume=True, clock=clock, sleep=sleep)
                self.assertEqual((state["status"], state["last_error"]["kind"], state["recovery"]["status"]),
                                 ("paused", "quota", "scheduled"))
                self.assertEqual(self.calls("developer") - before, 1)
                waits = [entry for entry in self.saved(path)["history"] if entry["event"] == "recovery_wait_started"]
                self.assertEqual(len(waits), 1 if where == "wait" else 0)

    def test_a_stop_before_a_request_for_tests_calls_nobody(self):
        self.configure(tests=False)
        task_id, path = self.task()
        state = self.go(task_id)
        self.assertEqual(state["last_error"]["kind"], "tests_disabled")
        record = execution.load(state)
        process.request_stop(REQUEST)
        state = draft_tests(self.home, task_id, environment=self.spy)
        self.assertEqual((state["test_draft"]["status"], state["test_draft"]["kind"]), ("failed", "interrupted"))
        self.assertEqual(state["test_draft"]["stop"], {"reason": "dashboard_stop", **REQUEST})
        self.assertEqual(state["last_error"]["kind"], "tests_disabled")  # still waiting for the same consent
        self.assertEqual(self.calls("developer"), 1)
        self.assertEqual(execution.load(state).next_attempt, record.next_attempt)  # no attempt admitted or charged

    def test_a_stop_whose_end_cannot_be_confirmed_holds_the_task(self):
        self.configure(tests=False)
        self.scripted.script(developer={"hold": ["working"]})
        task_id, path = self.task()
        refused = patch.object(process._Job, "empty_within", return_value=False) if WINDOWS \
            else patch("patchrondo.process._kill_group", return_value=True)
        with refused:
            state, run = self.stopped_run(task_id, path, "developer")
        self.assertEqual(state["last_error"]["kind"], "interrupted")
        self.assertEqual(execution.load(state).step.last.termination, Termination.UNVERIFIED)
        self.assertEqual(answer(path, run)["outcome"], "tree_unconfirmed")
        self.assertEqual(control.status(path, state)["status"], control.UNCONFIRMED)
        process.clear_stop()
        state = self.go(task_id)
        # Never an ordinary Resume: what Step 09 can show settles it, or it holds; no call either way.
        self.assertIn(state["last_error"]["kind"], ("attempt_uncertain", "attempt_reconciled"))
        self.assertEqual(self.calls("developer"), 1)

    def test_a_stopped_task_that_lost_its_execution_record_still_fails_closed(self):
        self.configure(tests=False)
        self.scripted.script(developer={"hold": ["working"]})
        task_id, path = self.task()
        self.stopped_run(task_id, path, "developer")
        process.clear_stop()
        saved = self.saved(path)
        saved.pop(execution.KEY)
        save_json(path / "state.json", saved)
        state = self.go(task_id)
        self.assertEqual(state["last_error"]["kind"], "execution_record_missing")
        self.assertEqual(self.calls("developer"), 1)


class ContinuationStopTests(Clean, test_auto_continuation.ContinuationCase):
    def setUp(self):
        super().setUp()
        self.scripted = ScriptedCLI(Path(tempfile.mkdtemp(dir=self.home.parent)) / "cli")
        guard = patch("patchrondo.providers.execute", side_effect=self.scripted.execute)
        guard.start()
        self.addCleanup(guard.stop)
        self.configure(tests=False)

    def test_a_stop_just_before_a_continuation_starts_none(self):
        real, checks = self.spy.check, []

        def check(home, state, *, live, **options):
            checks.append(options.get("reviewer_only"))
            if len(checks) == 2:  # the check before the continuation's provider call
                process.request_stop(REQUEST)
            return real(home, state, live=live, **options)

        self.spy.check = check
        self.scripted.script(developer={"max_turns_once": True})
        task_id, path = self.task()
        state = self.go(task_id)
        self.assertEqual((state["status"], state["last_error"]["kind"]), ("paused", "interrupted"))
        self.assertNotIn("continuation_started", self.events(state))
        self.assertEqual(sum(1 for call in self.scripted.calls() if call["role"] == "developer"), 1)
        self.assertEqual(len(execution.load(state).step.attempts), 1)
        # The adaptive record of a stopped task is held to Step 15A as any other.
        process.clear_stop()
        saved = self.saved(path)
        self.assertIn("adaptive", saved)
        saved.pop("adaptive")
        save_json(path / "state.json", saved)
        state = self.go(task_id)
        self.assertEqual(state["last_error"]["kind"], "adaptive_state_missing")
        self.assertEqual(sum(1 for call in self.scripted.calls() if call["role"] == "developer"), 1)


# --- the dashboard and a real run, in two processes ---------------------------------------------------------------

# The real CLI entry point (`patchrondo run`), its provider commands routed to the fake agent below only.
RUN = r'''
import os, shutil, sys
from pathlib import Path
from unittest.mock import patch
fixture, source = Path(sys.argv[1]), sys.argv[2]
sys.path.insert(0, source)
from patchrondo.cli import main
from patchrondo.process import execute
def fake(argv, cwd, **kwargs):
    if argv[0] not in {"claude", "codex"}:
        raise ValueError("Unexpected provider command")
    return execute([sys.executable, str(fixture / "agent.py"), *argv], cwd, **kwargs)
free = os.pathsep.join(d for d in os.environ.get("PATH", "").split(os.pathsep)
                       if d and not any(shutil.which(n, path=d) for n in ("claude", "codex")))
with patch.dict(os.environ, {"PATH": free}), patch("patchrondo.providers.execute", side_effect=fake):
    if any(shutil.which(n) for n in ("claude", "codex")):
        raise RuntimeError("A real provider CLI is still on PATH; refusing the fake run")
    raise SystemExit(main(sys.argv[3:]))
'''
# An agent that starts a child with a heartbeat grandchild and works until it is stopped.
AGENT = r'''import pathlib, subprocess, sys, time
root = pathlib.Path(__file__).parent
sys.stdin.read()
with (root / "calls.txt").open("a") as stream:
    stream.write("call\n")
subprocess.Popen([sys.executable, str(root / "family.py"), "parent", str(root / "tree")])
time.sleep(120)
'''


class RealRunTests(Clean, ServerCase):
    """A real `patchrondo run` started by the dashboard, stopped from it: the dashboard and the run are two processes."""

    def setUp(self):
        super().setUp()
        self.fixture = self.root / "fixture"
        self.fixture.mkdir()
        (self.fixture / "agent.py").write_text(AGENT, encoding="utf-8", newline="\n")
        (self.fixture / "family.py").write_text(FAMILY, encoding="utf-8", newline="\n")
        self.project, _ = self.add_project()
        file = Path(self.project["home"]) / "config.json"
        cfg = read_json(file)
        cfg["execution"] = {"enabled": True, "profile": "standard"}
        save_json(file, cfg)
        self.task_id, self.path = self.add_task(self.project)
        self.base = f"/api/projects/{self.project['id']}/tasks/{self.task_id}"
        self.addCleanup(self.kill_beats)

    def start(self, **options):
        return super().start(run_command=lambda project, task_id, flags: [
            sys.executable, "-c", RUN, str(self.fixture), SRC, "--home", str(project.home), "run", task_id, *flags], **options)

    def kill_beats(self):
        for file in self.root.rglob("beat.pid"):
            try:
                pid = int(file.read_text())
                if WINDOWS:
                    subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True, check=False)
                else:
                    os.kill(pid, 9)
            except (OSError, ValueError):
                pass
        for child in [child for children in self.app.children.values() for child in children] if self.app else []:
            if child.poll() is None:
                child.kill()

    def runtime(self) -> dict:
        return self.get(self.base)[1]["summary"]["runtime"]

    def test_a_stop_from_the_dashboard_ends_the_runs_agent_tree_and_pauses_the_task(self):
        tree = self.fixture / "tree"
        other = self.root / "unrelated"
        unrelated = subprocess.Popen([sys.executable, str(self.fixture / "family.py"), "beat", str(other)])
        self.addCleanup(lambda: (unrelated.kill(), unrelated.wait(10)))
        wait_for(other / "beat")
        self.assertEqual(self.post(f"{self.base}/run")[0].status, 202)
        wait_for(tree / "beat", 60)
        self.assertTrue(beating(tree))
        self.assertTrue(waited(lambda: self.runtime()["can_stop"], 20), self.runtime())
        runtime = self.runtime()
        if WINDOWS:
            stop = runtime["stop"]
            self.assertEqual((stop["via"], stop["available"], stop["status"]), ("control", True, None))
            self.assertNotIn("pid", json.dumps(stop))
            # A page left from another run, a page that names no run, and a request for another task are refused.
            for body, reason in (({"run_id": "R-ffffffffffffffff"}, "stale_run"), ({}, "run_not_named")):
                response, data = self.post(f"{self.base}/stop", body)
                self.assertEqual((response.status, data["code"], data["reason"]), (409, "stop_refused", reason), data)
            other_task, _ = self.add_task(self.project, "Other")
            response, data = self.post(f"/api/projects/{self.project['id']}/tasks/{other_task}/stop", {"run_id": stop["run_id"]})
            self.assertEqual((response.status, data["reason"]), (409, "stale_run"))
            self.assertTrue(beating(tree))  # none of them reached the run
            response, data = self.post(f"{self.base}/stop", {"run_id": stop["run_id"]})
            self.assertEqual(response.status, 202, data)
            self.assertEqual(data["stop"]["status"], control.REQUESTED)
            self.assertNotIn("pid", json.dumps(data))
        else:
            response, data = self.post(f"{self.base}/stop")  # as before Step 15B.2: SIGINT to the verified run
            self.assertEqual(response.status, 202, data)
            self.assertIn("signalled", data)
        self.assertTrue(stops(tree, within=15))
        self.assertTrue(waited(lambda: read_json(self.path / "state.json")["status"] == "paused", 30))
        self.assertTrue(waited(lambda: not self.runtime()["active"], 30))
        state = read_json(self.path / "state.json")
        self.assertEqual(state["last_error"]["kind"], "interrupted")
        item = execution.load(state).step.last
        self.assertEqual((item.outcome, item.termination), (AttemptOutcome.INTERRUPTED, Termination.STOPPED))
        self.assertEqual((self.fixture / "calls.txt").read_text().count("call"), 1)
        self.assertTrue(beating(other))
        self.assertIsNone(unrelated.poll())
        if WINDOWS:
            self.assertEqual(state["last_error"]["stop"]["reason"], "dashboard_stop")
            self.assertTrue(waited(lambda: (self.runtime()["stop"]["status"] or {}).get("status") == control.STOPPED, 10),
                            self.runtime())
            view = self.get(f"{self.base}/execution")[1]
            action = next(entry for entry in view["actions"] if entry["kind"] == "stop")
            self.assertEqual((action["available"], action["stop_status"]["status"]), (False, control.STOPPED))
            response, data = self.post(f"{self.base}/stop", {"run_id": runtime["stop"]["run_id"]})
            self.assertEqual((response.status, data["stop"]["status"]), (200, control.STOPPED))  # repeated: nothing written


class WordingTests(unittest.TestCase):
    def test_the_page_has_words_for_every_status_and_code_of_a_stop(self):
        text = (Path(SRC) / "patchrondo" / "static" / "js" / "tasks.js").read_text(encoding="utf-8")
        statuses = re.search(r"export const STOP_STATUSES = \{(.*?)\n\};", text, re.S).group(1)
        codes = re.search(r"export const STOP_CODES = \{(.*?)\n\};", text, re.S).group(1)
        self.assertEqual(set(re.findall(r"(\w+): \{ label", statuses)), set(control.STATUSES))
        self.assertEqual(set(re.findall(r"(\w+): \"", codes)), set(control.WHY) | set(control.OUTCOME))


if __name__ == "__main__":
    unittest.main()
