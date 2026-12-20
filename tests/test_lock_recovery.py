"""Task-lock recovery, the status of a run that is ending, and what the dashboard is told (Phase 2.5, Step 15B.3).

`storage.check_lock` is the one read-only rule of `--unlock` (`TaskLock(force=True)`) and of the dashboard's
diagnosis: a lock is removed only when the run that took it is shown gone (by its process number and start time on
native Windows, never by a number alone) and every process recorded in the task's runs is shown gone; an
unreadable lock or process file is never removed. Nothing removes a lock automatically. A run notes in its marker
when it takes and releases the lock, so a run that is ending is shown as such and not as starting. The dashboard
gets states, counts, codes and run IDs, never a process number, a start time or a job.

Real local processes stand in for runners and agents; no provider CLI is started (the engine tests reach the fake CLI
of `test_attempts` through `patchrondo.providers.execute`). Tests that need a job object run on native Windows only,
and POSIX rules on POSIX only: a skip is not a pass.
"""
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
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import ServerCase  # noqa: E402
import execution_fixtures  # noqa: E402
import test_reconciliation  # noqa: E402  (as modules: their test classes are not collected here again)
import test_supervision  # noqa: E402

from patchrondo import control, execution, procinfo, process, runinfo, storage  # noqa: E402
from patchrondo.storage import LockBusy, TaskLock, UnlockRefused, check_lock, read_json, save_json  # noqa: E402

WINDOWS = os.name == "nt"
only_windows = unittest.skipUnless(WINDOWS, "a job object exists on native Windows only")
only_posix = unittest.skipUnless(os.name == "posix", "the rule of earlier versions stays on POSIX")
TASK = "T-0123456789ab"
OTHER = "win:1" if WINDOWS else "linux:1"  # a start time no live process here has
RUN = "R-0123456789abcdef"


def gone_pid() -> int:
    """The number of a process that has ended (not reused within a test)."""
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait(30)
    return child.pid


def sleeper(case: unittest.TestCase) -> subprocess.Popen:
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    case.addCleanup(child.wait, 30)
    case.addCleanup(child.kill)
    return child


class Task(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name).resolve() / TASK
        self.path.mkdir()
        self.runs = self.path / "runs" / "iteration-001" / "develop" / "attempt-001"
        self.state({"id": TASK, "status": "paused"})
        process.clear_stop()
        self.addCleanup(process.clear_stop)

    def state(self, state: dict) -> None:
        save_json(self.path / "state.json", state)

    def lock(self, pid: int, start: str | None = OTHER, **extra) -> bytes:
        save_json(self.path / ".run.lock", {"pid": pid, "time": "2026-11-25T10:00:00+00:00", "task": TASK,
                                            **({"start": start} if start is not None else {}), **extra})
        return (self.path / ".run.lock").read_bytes()

    def process_file(self, name="developer.active-process.json", **fields) -> Path:
        file = self.runs / name
        save_json(file, fields)
        return file

    def unlock(self) -> TaskLock:
        with TaskLock(self.path, force=True) as held:
            self.assertEqual(read_json(self.path / ".run.lock")["pid"], os.getpid())
        return held

    def refused(self, verdict: str) -> storage.LockCheck:
        before = (self.path / ".run.lock").read_bytes() if (self.path / ".run.lock").is_file() else None
        with self.assertRaises(UnlockRefused) as caught:
            with TaskLock(self.path, force=True):
                self.fail("the lock was taken")
        self.assertEqual(caught.exception.check.verdict, verdict, "\n".join(caught.exception.check.lines()))
        if before is not None:
            self.assertEqual((self.path / ".run.lock").read_bytes(), before)  # never removed while in doubt
        self.assertTrue(os.path.lexists(self.path / ".run.lock"))
        return caught.exception.check


class VerdictTests(Task):
    """`check_lock`: what --unlock would find, read only, and what it may remove."""

    def test_the_lock_of_a_live_runner_is_never_removed(self):
        runner = sleeper(self)
        self.lock(runner.pid, procinfo.identity(runner.pid))
        check = self.refused(storage.ACTIVE_RUN)
        self.assertEqual(check.runner, "running")
        self.assertIn("Task is still active", "\n".join(check.lines()))
        with self.assertRaises(LockBusy):  # and an ordinary start is simply busy
            with TaskLock(self.path):
                pass

    def test_a_lock_this_process_holds_is_never_removed_by_its_own_unlock(self):
        with TaskLock(self.path):
            self.assertEqual(self.refused(storage.ACTIVE_RUN).runner, "this_process")

    def test_the_lock_of_a_runner_that_has_ended_is_released_after_its_check(self):
        self.lock(gone_pid())
        check = check_lock(self.path)
        self.assertEqual((check.verdict, check.runner, check.removable), (storage.VERIFIED_ENDED, "ended", True))
        held = self.unlock()
        self.assertEqual(held.recovered.verdict, storage.VERIFIED_ENDED)
        self.assertFalse((self.path / ".run.lock").exists())

    def test_a_number_that_now_belongs_to_another_program_is_an_identity_mismatch(self):
        other = sleeper(self)
        self.lock(other.pid, OTHER)  # the runner that took it had another start time
        check = check_lock(self.path)
        self.assertEqual((check.verdict, check.runner), (storage.IDENTITY_MISMATCH, "pid_reused"))
        self.unlock()
        self.assertIsNone(other.poll())  # the other program is never touched

    def test_a_task_left_in_the_middle_of_a_run_is_an_orphaned_lock(self):
        for state in ({"id": TASK, "status": "running"}, "not a state"):
            with self.subTest(state=state):
                self.state(state) if isinstance(state, dict) else (self.path / "state.json").write_text(state)
                self.lock(gone_pid())
                check = check_lock(self.path)
                self.assertEqual((check.verdict, check.in_progress, check.removable), (storage.ORPHANED_LOCK, True, True))
                self.unlock()

    def test_an_uncertain_attempt_of_the_record_makes_the_lock_orphaned(self):
        self.state({"id": TASK, **execution_fixtures.uncertain(TASK)})  # paused, its last attempt without an end
        self.lock(gone_pid())
        self.assertEqual(check_lock(self.path).verdict, storage.ORPHANED_LOCK)
        state = read_json(self.path / "state.json")
        state[execution.KEY] = "not a record"
        self.state(state)
        self.assertEqual(check_lock(self.path).verdict, storage.ORPHANED_LOCK)  # unreadable counts
        state.pop(execution.KEY)
        self.state(state)
        self.assertEqual(check_lock(self.path).verdict, storage.VERIFIED_ENDED)  # nothing was going on

    def test_a_lock_without_the_start_time_of_its_run(self):
        self.lock(gone_pid(), start=None)
        if WINDOWS:
            # A number alone may already be another program's: never removed because the number is gone.
            self.assertEqual(self.refused(storage.METADATA_UNREADABLE).runner, "no_identity")
        else:
            self.assertEqual(check_lock(self.path).verdict, storage.VERIFIED_ENDED)  # POSIX: the earlier rule
            self.unlock()

    def test_an_unreadable_lock_is_never_removed(self):
        for content in ("", "not json", "[1]", '{"pid": -1}', '{"pid": "4242"}', '{"pid": null}', "\xff\xfe"):
            with self.subTest(content=content):
                (self.path / ".run.lock").write_bytes(content.encode("latin-1"))
                self.assertEqual(self.refused(storage.METADATA_UNREADABLE).runner, "unreadable")
        (self.path / ".run.lock").unlink()
        (self.path / ".run.lock").mkdir()  # not a file at all
        self.assertEqual(self.refused(storage.METADATA_UNREADABLE).runner, "unreadable")

    def test_a_lock_naming_another_task_is_never_removed(self):
        self.lock(gone_pid(), task="T-ffffffffffff")
        self.assertEqual(self.refused(storage.METADATA_UNREADABLE).runner, "other_task")

    def test_an_unreadable_process_file_keeps_the_lock(self):
        self.lock(gone_pid())
        for content in ("", "not json", "{}", '{"pid": 0}', '{"pid": "x"}'):
            with self.subTest(content=content):
                (self.runs).mkdir(parents=True, exist_ok=True)
                (self.runs / "reviewer.active-process.json").write_text(content, encoding="utf-8")
                check = self.refused(storage.METADATA_UNREADABLE)
                self.assertEqual([item.code for item in check.processes], [storage.PROCESS_UNREADABLE])
                self.assertIn("Unreadable process file", "\n".join(check.lines()))

    def test_a_runner_gone_while_an_agent_it_started_still_runs(self):
        agent = sleeper(self)
        self.lock(gone_pid())
        self.process_file(pid=agent.pid, start=procinfo.identity(agent.pid), command="claude")
        check = self.refused(storage.PROCESS_TREE_UNCERTAIN)
        self.assertEqual([(item.code, item.running) for item in check.processes], [("process_running", True)])
        self.assertIn("still active or may be", "\n".join(check.lines()))

    def test_a_tree_the_system_does_not_confirm_ended_keeps_the_lock(self):
        self.lock(gone_pid())
        self.process_file(pid=4242, start=OTHER, tree=process.JOB, kill_on_close=True, owner_pid=gone_pid(),
                          owner_start=OTHER, job=procinfo.JOB_NAME_PREFIX + "0" * 32, job_session=1)
        for code in ("job_unknown", "job_other_session", "owner_unknown", "descendants_unknown"):
            with self.subTest(code=code), patch("patchrondo.procinfo.tree_state", return_value=(procinfo.UNKNOWN, code)):
                check = self.refused(storage.PROCESS_TREE_UNCERTAIN)
                self.assertEqual([(item.code, item.running) for item in check.processes], [(code, None)])
        with patch("patchrondo.procinfo.tree_state", return_value=(procinfo.DEAD, "job_closed")):
            self.assertEqual(check_lock(self.path).verdict, storage.VERIFIED_ENDED)

    def test_a_runner_the_system_does_not_confirm_keeps_the_lock(self):
        self.lock(gone_pid())
        with patch("patchrondo.storage._runner", return_value="unverified"):
            self.refused(storage.PROCESS_TREE_UNCERTAIN)

    @unittest.skipUnless(WINDOWS, "access refusals of OpenProcess are a native Windows answer")
    def test_an_access_refusal_is_not_an_answer_on_native_windows(self):
        self.lock(4242, OTHER)
        with patch("patchrondo.procinfo._windows", return_value=(procinfo.UNKNOWN, None)):
            self.assertEqual(self.refused(storage.PROCESS_TREE_UNCERTAIN).runner, "unverified")

    def test_an_agent_named_by_its_number_only_keeps_the_lock_on_native_windows(self):
        self.lock(gone_pid())
        self.process_file(pid=gone_pid(), command="claude")
        if WINDOWS:
            self.assertEqual([item.code for item in self.refused(storage.PROCESS_TREE_UNCERTAIN).processes],
                             ["process_running"])  # the rule of earlier versions: a number alone is never gone here
        else:
            self.assertEqual(check_lock(self.path).verdict, storage.VERIFIED_ENDED)

    def test_the_check_reads_only_and_says_the_same_each_time(self):
        self.lock(gone_pid())
        self.process_file(pid=4242, start=OTHER, command="claude")
        listing = sorted(str(item.relative_to(self.path)) for item in self.path.rglob("*"))
        stamp = {str(item): item.stat().st_mtime_ns for item in self.path.rglob("*") if item.is_file()}
        with patch("patchrondo.procinfo.tree_state", return_value=(procinfo.DEAD, "job_closed")):
            first, second = check_lock(self.path), check_lock(self.path)
        self.assertEqual(first, second)
        self.assertEqual(sorted(str(item.relative_to(self.path)) for item in self.path.rglob("*")), listing)
        self.assertEqual({str(item): item.stat().st_mtime_ns for item in self.path.rglob("*") if item.is_file()}, stamp)
        self.assertIsNone(check_lock(self.path / "missing"))

    def test_what_the_check_says_holds_no_process_number_or_identity(self):
        agent = sleeper(self)
        self.lock(gone_pid(), run=RUN)
        self.process_file(pid=agent.pid, start=procinfo.identity(agent.pid), command="claude")
        check = check_lock(self.path)
        said = json.dumps(check.public()) + "\n".join(check.lines())
        for private in (procinfo.identity(agent.pid), OTHER):
            self.assertNotIn(private, said)
        # A whole number: the digits of a PID can also occur inside the run ID or the time, which are public.
        numbers = re.findall(r"\d+", said.replace(RUN, "").replace(check.public()["taken_at"], ""))
        self.assertNotIn(str(agent.pid), numbers)
        self.assertEqual(check.public()["run_id"], RUN)
        self.assertEqual(check.public()["processes"][0]["file"],
                         "runs/iteration-001/develop/attempt-001/developer.active-process.json")
        for verdict in storage.VERDICTS:
            self.assertIn(verdict, storage.VERDICT_WORDS)
            self.assertIn(verdict, storage.ACTION_WORDS)


class WindowsRuleTests(Task):
    """The native Windows rule for the run that took the lock, with the system's answers fixed (runs everywhere)."""

    def setUp(self):
        super().setUp()
        windows = patch.object(storage, "os", SimpleNamespace(**{**vars(os), "name": "nt"}))
        windows.start()
        self.addCleanup(windows.stop)

    def verdict(self, state: str, identity: str | None = None, start: str | None = OTHER) -> tuple[str, str]:
        self.lock(4242, start)
        with patch("patchrondo.procinfo.state", return_value=state), \
                patch("patchrondo.procinfo.identity", return_value=identity):
            check = check_lock(self.path)
        return check.verdict, check.runner

    def test_the_run_is_gone_only_when_the_system_shows_it(self):
        self.assertEqual(self.verdict(procinfo.ALIVE, OTHER), (storage.ACTIVE_RUN, "running"))
        self.assertEqual(self.verdict(procinfo.UNKNOWN), (storage.PROCESS_TREE_UNCERTAIN, "unverified"))
        self.assertEqual(self.verdict(procinfo.DEAD, None), (storage.VERIFIED_ENDED, "ended"))
        self.assertEqual(self.verdict(procinfo.DEAD, "win:2"), (storage.IDENTITY_MISMATCH, "pid_reused"))

    def test_a_number_alone_is_never_enough(self):
        self.assertEqual(self.verdict(procinfo.DEAD, None, start=None), (storage.METADATA_UNREADABLE, "no_identity"))
        self.assertEqual(self.verdict(procinfo.DEAD, None, start=""), (storage.METADATA_UNREADABLE, "no_identity"))


class LockFileTests(Task):
    """The lock is created whole, names its task and run, and only the lock that was checked is ever removed."""

    def test_the_lock_is_never_seen_half_written(self):
        seen = []
        real = os.rename if WINDOWS else os.link

        def placed(source, target, *args, **kwargs):
            seen.append(Path(source).read_text(encoding="utf-8"))  # complete before it has its name
            return real(source, target, *args, **kwargs)

        process.set_run(RUN)
        with patch(f"patchrondo.storage.os.{'rename' if WINDOWS else 'link'}", side_effect=placed):
            with TaskLock(self.path):
                held = read_json(self.path / ".run.lock")
        self.assertEqual(json.loads(seen[0]), held)
        self.assertEqual((held["pid"], held["task"], held["run"], held["start"]),
                         (os.getpid(), TASK, RUN, procinfo.identity()))
        self.assertEqual(sorted(item.name for item in self.path.iterdir()), ["state.json"])  # no temporary file left

    @only_posix
    def test_a_filesystem_without_links_falls_back_to_the_exclusive_create(self):
        with patch("patchrondo.storage.os.link", side_effect=OSError(1, "Operation not permitted")):
            with TaskLock(self.path):
                self.assertEqual(read_json(self.path / ".run.lock")["pid"], os.getpid())
                with self.assertRaises(LockBusy):
                    with TaskLock(self.path):
                        pass
        self.assertFalse((self.path / ".run.lock").exists())

    def test_a_lock_that_changed_after_its_check_is_not_removed(self):
        stale = self.lock(gone_pid())
        check = check_lock(self.path)
        runner = sleeper(self)
        taken = self.lock(runner.pid, procinfo.identity(runner.pid))  # another run took the task meanwhile
        self.assertNotEqual(stale, taken)
        with patch("patchrondo.storage.check_lock", return_value=check), self.assertRaises(LockBusy):
            with TaskLock(self.path, force=True):
                self.fail("the lock was taken")
        self.assertEqual((self.path / ".run.lock").read_bytes(), taken)

    def test_every_unlock_checks_while_it_holds_the_turn(self):
        self.lock(gone_pid())
        turn = self.path / ".run.lock.lock"
        real = storage.check_lock
        held = []

        def checking(path):
            held.append(turn.exists())
            return real(path)

        with patch("patchrondo.storage.check_lock", side_effect=checking):
            self.unlock()
        self.assertEqual(held, [True])
        self.assertFalse(turn.exists())

    def test_two_unlocks_at_once_leave_one_owner(self):
        self.lock(gone_pid())
        real = storage.check_lock
        start = threading.Barrier(2)
        entered, refused, inside = [], [], threading.Event()

        def slow(path):
            found = real(path)
            time.sleep(0.2)  # both would check the same stale lock without taking turns
            return found

        def attempt(name):
            start.wait(10)
            try:
                with TaskLock(self.path, force=True):
                    entered.append(name)
                    inside.wait(2)
            except (UnlockRefused, LockBusy) as exc:
                refused.append(type(exc).__name__)
            finally:
                inside.set()

        with patch("patchrondo.storage.check_lock", side_effect=slow):
            workers = [threading.Thread(target=attempt, args=(name,)) for name in ("a", "b")]
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join(30)
        self.assertEqual((len(entered), len(refused)), (1, 1), (entered, refused))
        self.assertFalse((self.path / ".run.lock").exists())

    def test_an_unlock_of_a_task_without_a_lock_takes_it_as_a_start_does(self):
        held = self.unlock()
        self.assertIsNone(held.recovered)

    def test_a_stop_request_of_a_lost_run_is_neither_removed_nor_read_by_the_next_one(self):
        old, new = control.new_run_id(), control.new_run_id()
        request = self.path / control.FOLDER / f"stop-{old}.json"
        save_json(request, {"version": control.VERSION, "kind": "stop", "task": TASK, "run": old,
                            "request": "SR-0123456789ab", "pid": os.getpid(), "start": procinfo.identity()})
        written = request.read_bytes()
        self.lock(gone_pid(), run=old)
        self.unlock()
        self.assertEqual(request.read_bytes(), written)
        watcher = control.Watcher(self.path, TASK, new, poll=10)
        watcher.check()
        self.assertEqual((watcher.handled, process.stop_requested()), (set(), None))
        self.assertFalse((self.path / control.FOLDER / f"stop-{new}.answer.json").exists())
        self.assertFalse((self.path / control.FOLDER / f"stop-{old}.answer.json").exists())


class MarkerStageTests(Task):
    """A run says in its marker when it holds and releases the lock; the dashboard shows an ending run as such."""

    def runtime(self, status="paused", owned=None) -> dict:
        return runinfo.runtime(self.path, {"id": TASK, "status": status}, owned)

    def test_the_marker_follows_the_lock(self):
        marker = self.path / runinfo.MARKERS / f"{os.getpid()}.json"
        with runinfo.attached(self.path, False, RUN):
            self.assertNotIn("lock", read_json(marker))
            self.assertEqual(self.runtime("ready")["activity"], "starting")
            with TaskLock(self.path):
                self.assertEqual(read_json(marker)["lock"], "held")
                self.assertEqual(self.runtime("running")["activity"], "running")
            self.assertEqual(read_json(marker)["lock"], "released")
            found = self.runtime("paused")
            self.assertEqual((found["activity"], found["active"], found["can_start"], found["needs_attention"]),
                             ("exiting", True, False, False))
            self.assertEqual(self.runtime("done")["activity"], "done")  # a final status is shown as such
        self.assertEqual(self.runtime("paused")["activity"], "paused")
        with TaskLock(self.path):  # a process without a marker (the dashboard's own operations) writes none
            pass
        self.assertFalse((self.path / runinfo.MARKERS).exists())

    def test_a_lock_released_before_its_note_is_ending_too(self):
        save_json(self.path / runinfo.MARKERS / f"{os.getpid()}.json",
                  {"pid": os.getpid(), "start": procinfo.identity(), "since": "x", "auto_resume": False, "lock": "held"})
        self.assertEqual(self.runtime("paused")["activity"], "exiting")

    def test_a_new_run_starting_beside_an_ending_one_is_starting(self):
        child = sleeper(self)
        save_json(self.path / runinfo.MARKERS / f"{os.getpid()}.json",
                  {"pid": os.getpid(), "start": procinfo.identity(), "since": "x", "auto_resume": False, "lock": "released"})
        self.assertEqual(self.runtime("paused", [child])["activity"], "starting")

    def test_a_child_of_the_dashboard_takes_the_stage_of_its_marker(self):
        child = sleeper(self)
        save_json(self.path / runinfo.MARKERS / f"{child.pid}.json",
                  {"pid": child.pid, "start": procinfo.identity(child.pid), "since": "x", "auto_resume": False,
                   "lock": "released"})
        found = self.runtime("paused", [child])
        self.assertEqual(found["activity"], "exiting")
        self.assertEqual([entry["lock"] for entry in found["processes"]], ["released"])

    def test_waiting_for_a_planned_retry_stays_waiting(self):
        save_json(self.path / runinfo.MARKERS / f"{os.getpid()}.json",
                  {"pid": os.getpid(), "start": procinfo.identity(), "since": "x", "auto_resume": True, "lock": "released"})
        plan = {"status": "scheduled", "resume_at": "2026-11-25T11:00:00+00:00"}
        self.assertEqual(runinfo.runtime(self.path, {"status": "paused", "recovery": plan})["activity"], "waiting_retry")

    def test_a_failed_note_never_fails_the_lock(self):
        save_json(self.path / runinfo.MARKERS / f"{os.getpid()}.json", {"pid": os.getpid()})
        with patch("patchrondo.storage.save_json", side_effect=OSError("read-only")):
            with TaskLock(self.path):
                pass
        self.assertFalse((self.path / ".run.lock").exists())

    def test_an_ending_run_offers_no_stop_and_a_late_request_is_answered(self):
        with patch("patchrondo.control.enabled", return_value=True):
            run = control.new_run_id()
            state = {"id": TASK, "status": "paused", "history": [{"event": "run_started", "run": run}]}
            save_json(self.path / runinfo.MARKERS / f"{os.getpid()}.json",
                      {"pid": os.getpid(), "start": procinfo.identity(), "since": "x", "auto_resume": False,
                       "run_id": run, "lock": "released"})
            shown = control.view(self.path, state)
            self.assertEqual((shown["available"], shown["why"]), (False, "run_ending"))
            found = control.request_stop(self.path, state, TASK, run, wait=0)
            self.assertEqual((found["status"], found["code"]), (control.ALREADY, "finished"))
            self.assertFalse((self.path / control.FOLDER).exists())  # nothing written for a run that has done its work
            with self.assertRaises(control.Refused) as caught:
                control.request_stop(self.path, state, TASK, control.new_run_id(), wait=0)
            self.assertEqual(caught.exception.code, "stale_run")

    def test_stopped_is_shown_only_once_the_run_said_how_its_stop_ended(self):
        with patch("patchrondo.control.enabled", return_value=True):
            run = control.new_run_id()
            state = {"id": TASK, "status": "paused", "history": [{"event": "run_started", "run": run}]}
            save_json(self.path / runinfo.MARKERS / f"{os.getpid()}.json",
                      {"pid": os.getpid(), "start": procinfo.identity(), "since": "x", "auto_resume": False,
                       "run_id": run, "lock": "released"})
            save_json(self.path / control.FOLDER / f"stop-{run}.json", {"request": "SR-0123456789ab", "run": run})
            answer = self.path / control.FOLDER / f"stop-{run}.answer.json"
            save_json(answer, {"run": run, "request": "SR-0123456789ab", "status": "accepted", "code": None})
            self.assertEqual(control.view(self.path, state)["status"]["status"], control.REQUESTED)  # ending, not stopped
            save_json(answer, {"run": run, "request": "SR-0123456789ab", "status": "ended", "outcome": "stopped"})
            self.assertEqual(control.view(self.path, state)["status"]["status"], control.STOPPED)


class ControlFolderTests(Task):
    """A stop request is written only into a plain `control` folder of the task: never through a link or a junction."""

    def test_a_link_in_place_of_the_control_folder_receives_nothing(self):
        elsewhere = self.path.parent / "elsewhere"
        elsewhere.mkdir()
        if WINDOWS:
            made = subprocess.run(["cmd", "/c", "mklink", "/J", str(self.path / control.FOLDER), str(elsewhere)],
                                  capture_output=True, check=False)
            if made.returncode != 0:
                self.skipTest("no junction could be made here")
        else:
            os.symlink(elsewhere, self.path / control.FOLDER)
        with self.assertRaises(control.Refused) as caught:
            control._create(self.path / control.FOLDER / f"stop-{RUN}.json", {"x": 1})
        self.assertEqual(caught.exception.code, "control_folder_unsafe")
        watcher = control.Watcher(self.path, TASK, RUN, poll=10)
        watcher._answer("SR-0123456789ab", "refused", "request_mismatch")
        self.assertEqual(list(elsewhere.iterdir()), [])


class NamedJobTests(unittest.TestCase):
    """`procinfo.job_state` and the named job of a supervised call; the kernel's own answers on native Windows."""

    def test_only_a_name_process_gives_is_looked_up(self):
        for name in (None, "", "Local\\other", procinfo.JOB_NAME_PREFIX + "0" * 31, procinfo.JOB_NAME_PREFIX + "G" * 32,
                     "Global\\PatchRondo-job-" + "0" * 32, 7):
            with self.subTest(name=name):
                self.assertEqual(procinfo.job_state(name, procinfo.session_id()), (procinfo.UNKNOWN, "job_unknown"))
        self.assertTrue(procinfo.valid_job_name(procinfo.JOB_NAME_PREFIX + "0123456789abcdef" * 2))

    def test_a_job_of_another_session_is_never_taken_for_gone(self):
        name = procinfo.JOB_NAME_PREFIX + "0" * 32
        with patch("patchrondo.procinfo.sys.platform", "win32"), patch("patchrondo.procinfo.session_id", return_value=1):
            for session in (2, None, "1", True):
                with self.subTest(session=session):
                    self.assertEqual(procinfo.job_state(name, session), (procinfo.UNKNOWN, "job_other_session"))

    def test_a_record_with_a_job_name_asks_the_job_and_one_without_keeps_the_earlier_rule(self):
        entry = {"pid": 4242, "start": OTHER, "tree": process.JOB, "kill_on_close": True, "owner_pid": 4343,
                 "owner_start": OTHER}
        with patch("patchrondo.procinfo.sys.platform", "win32"), \
                patch("patchrondo.procinfo.state", return_value=procinfo.DEAD):
            self.assertEqual(procinfo.tree_state(entry), (procinfo.DEAD, "job_closed"))
            named = {**entry, "job": procinfo.JOB_NAME_PREFIX + "0" * 32, "job_session": 1}
            with patch("patchrondo.procinfo.job_state", return_value=(procinfo.ALIVE, "job_running")) as asked:
                self.assertEqual(procinfo.tree_state(named), (procinfo.ALIVE, "job_running"))
            asked.assert_called_once_with(named["job"], 1)
            with patch("patchrondo.procinfo.job_state", return_value=(procinfo.UNKNOWN, "job_unknown")):
                self.assertEqual(procinfo.tree_state(named), (procinfo.UNKNOWN, "job_unknown"))
            self.assertEqual(procinfo.tree_state({**entry, "job": "not a name", "job_session": 1}),
                             (procinfo.UNKNOWN, "job_unknown"))
        # The run that holds the job is shown running: its job is its own to stop, whatever the job says.
        with patch("patchrondo.procinfo.sys.platform", "win32"), \
                patch("patchrondo.procinfo.state", side_effect=lambda pid, token: procinfo.ALIVE if pid == 4343
                      else procinfo.DEAD), patch("patchrondo.procinfo.job_state") as asked:
            self.assertEqual(procinfo.tree_state(named), (procinfo.ALIVE, "owner_running"))
            asked.assert_not_called()

    @only_windows
    def test_a_job_name_already_taken_is_refused(self):
        first = process._Job(kill_on_close=True, named=True)
        self.addCleanup(first.close)
        with patch("patchrondo.process.secrets.token_hex", return_value=first.name[len(procinfo.JOB_NAME_PREFIX):]):
            with self.assertRaises(OSError) as caught:
                process._Job(kill_on_close=True, named=True)
        self.assertEqual(caught.exception.errno, process._Job.ALREADY_EXISTS)

    @only_windows
    def test_a_named_job_is_found_while_open_and_gone_once_closed(self):
        job = process._Job(kill_on_close=True, named=True)
        self.assertTrue(procinfo.valid_job_name(job.name))
        self.assertEqual(job.session, procinfo.session_id())
        self.assertEqual(procinfo.job_state(job.name, job.session), (procinfo.DEAD, "job_empty"))
        job.close()
        self.assertEqual(procinfo.job_state(job.name, job.session), (procinfo.DEAD, "job_closed"))


@only_windows
class DuplicatedHandleTests(test_supervision.TreeCase):
    """A handle to the job kept open elsewhere keeps the job and its processes alive after the run is lost.

    Before Step 15B.3 the end of the run that held the job was taken for the end of the job; the job's name now lets
    the check ask the job itself. Real processes and the real kernel: the test opens the job by its name, as another
    process with a duplicated handle would hold it.
    """

    def open_by_name(self, name: str):
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenJobObjectW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
        kernel.OpenJobObjectW.restype = wintypes.HANDLE
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = kernel.OpenJobObjectW(0x0004, False, name)
        self.assertTrue(handle, ctypes.get_last_error())
        return lambda: kernel.CloseHandle(handle)

    def test_a_lost_run_whose_job_is_still_open_elsewhere_keeps_the_lock(self):
        owner = self.folder / "owner.py"
        owner.write_text(test_supervision.OWNER, encoding="utf-8", newline="\n")
        run = subprocess.Popen([sys.executable, str(owner), str(self.folder), str(self.tree), test_supervision.SRC])
        self.addCleanup(run.kill)
        test_supervision.wait_for(self.folder / "meta.json")
        test_supervision.wait_for(self.folder / "beat")
        recorded = json.loads((self.folder / "meta.json").read_text(encoding="utf-8"))
        self.assertTrue(procinfo.valid_job_name(recorded["job"]))
        self.assertEqual(recorded["job_session"], procinfo.session_id())
        close = self.open_by_name(recorded["job"])  # the duplicated handle
        closed = False
        try:
            run.kill()  # the run is lost; its own handle closes with it
            run.wait(30)
            # Its CLI ends too (only that process): what it started is left in the job.
            subprocess.run(["taskkill", "/F", "/PID", str(recorded["pid"])], capture_output=True, check=False)
            deadline = time.monotonic() + 10
            while procinfo.state(recorded["pid"], recorded["start"]) != procinfo.DEAD and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertTrue(test_supervision.beating(self.folder))  # the job lives on: nothing stopped its tree
            self.assertEqual(procinfo.tree_state(recorded), (procinfo.ALIVE, "job_running"))
            legacy = {key: value for key, value in recorded.items() if key not in ("job", "job_session")}
            self.assertEqual(procinfo.tree_state(legacy), (procinfo.DEAD, "job_closed"))  # what the earlier rule said
            task = self.folder / "task"
            save_json(task / "runs" / "iteration-001" / "develop" / "attempt-001" / "developer.active-process.json",
                      {**recorded, "command": "claude"})
            save_json(task / "state.json", {"status": "paused"})
            save_json(task / ".run.lock", {"pid": run.pid, "start": OTHER, "time": "x"})
            with self.assertRaises(UnlockRefused) as caught:
                with TaskLock(task, force=True):
                    self.fail("the lock was taken")
            self.assertEqual(caught.exception.check.verdict, storage.PROCESS_TREE_UNCERTAIN)
            close()
            closed = True
            self.assertTrue(test_supervision.stops(self.folder))  # the last handle closed: the system stopped the tree
            deadline = time.monotonic() + 10
            while procinfo.tree_state(recorded)[0] != procinfo.DEAD and time.monotonic() < deadline:
                time.sleep(0.1)
            self.assertEqual(procinfo.tree_state(recorded), (procinfo.DEAD, "job_closed"))
            with TaskLock(task, force=True) as held:
                self.assertEqual(held.recovered.verdict, storage.VERIFIED_ENDED)
        finally:
            if not closed:
                close()


@only_windows
class NestedJobTests(test_supervision.TreeCase):
    """A run that itself runs inside a job object (as some terminals and services start processes): its supervised
    call still gets a named kill-on-close job of its own, nested in the outer one, and the run's loss stops the tree."""

    def test_a_run_inside_a_job_still_holds_its_call_in_a_named_job_of_its_own(self):
        outer = process._Job()  # an ordinary job: it does not stop its processes when closed
        self.addCleanup(outer.close)
        owner = self.folder / "owner.py"
        owner.write_text(test_supervision.OWNER, encoding="utf-8", newline="\n")
        run = subprocess.Popen([sys.executable, str(owner), str(self.folder), str(self.tree), test_supervision.SRC],
                               creationflags=process.CREATE_SUSPENDED)
        self.addCleanup(run.kill)
        outer.assign(run)
        process._resume(run.pid)
        test_supervision.wait_for(self.folder / "meta.json")
        test_supervision.wait_for(self.folder / "beat")
        recorded = json.loads((self.folder / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual((recorded["tree"], recorded["kill_on_close"]), (process.JOB, True))  # nested, not refused
        self.assertTrue(procinfo.valid_job_name(recorded["job"]))
        self.assertGreaterEqual(outer.active(), 3)  # the run, its CLI and the heartbeat are all in the outer job too
        run.kill()
        run.wait(30)
        self.assertTrue(test_supervision.stops(self.folder))  # the inner job's last handle closed with the run
        deadline = time.monotonic() + 10
        while procinfo.tree_state(recorded)[0] != procinfo.DEAD and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertEqual(procinfo.tree_state(recorded), (procinfo.DEAD, "job_closed"))
        self.assertTrue(outer.empty_within(10))


class UnlockEngineTests(test_reconciliation.ReconciliationCase):
    """After --unlock the run decides as any Resume: it reconciles the lost call, starts nothing beside it, and keeps
    every integrity guard. The fake CLI of `test_attempts`; `procinfo.tree_state` fixed where a test says so."""

    def stale_lock(self, path: Path) -> None:
        save_json(path / ".run.lock", {"pid": gone_pid(), "start": OTHER, "time": "2026-11-25T10:00:00+00:00",
                                       "task": path.name})

    def lost(self, lock: bool = True) -> tuple[str, Path]:
        task_id, path = self.task()
        self.cli.plan({"crash": "running", "identity": test_reconciliation.IDENTITY, "tree": process.JOB})
        self.crash(task_id)
        if lock:
            self.stale_lock(path)
        return task_id, path

    def test_a_lost_run_is_unlocked_only_once_its_call_is_shown_ended_and_then_reconciled(self):
        task_id, path = self.lost()
        before, calls, checks = self.saved(path), len(self.cli.calls), self.spy.checks
        with test_reconciliation.system(procinfo.ALIVE, "process_running"):
            with self.assertRaises(UnlockRefused) as caught:
                self.go(task_id, force_unlock=True)
        self.assertEqual(caught.exception.check.verdict, storage.PROCESS_TREE_UNCERTAIN)
        self.assertEqual((self.saved(path), len(self.cli.calls), self.spy.checks), (before, calls, checks))
        self.assertTrue((path / ".run.lock").exists())
        with test_reconciliation.system(procinfo.DEAD, "job_closed"):
            self.assertEqual(check_lock(path).verdict, storage.ORPHANED_LOCK)
            state = self.go(task_id, force_unlock=True)
        self.assert_paused(state, "attempt_reconciled")  # reconciled, not repeated: the user resumes
        self.assertEqual(len(self.cli.calls), calls)  # no provider call
        self.assertEqual(self.calls_charged(state), self.calls_charged(before))  # nothing charged twice
        self.assertEqual(state["iteration"], before["iteration"])  # no iteration skipped
        self.assertFalse((path / ".run.lock").exists())
        with test_reconciliation.system(procinfo.DEAD, "job_closed"):
            done = self.go(task_id, force_unlock=True)  # no lock now: an ordinary Resume
        self.assertEqual(done["status"], "done", done.get("last_error"))

    def test_after_an_unlock_a_lost_execution_record_still_holds_the_task(self):
        task_id, path = self.lost()
        state = self.saved(path)
        state.pop(execution.KEY)
        save_json(path / "state.json", state)
        calls = len(self.cli.calls)
        with test_reconciliation.system(procinfo.DEAD, "job_closed"):
            held = self.go(task_id, force_unlock=True)
        self.assert_paused(held, "execution_record_missing")
        self.assertNotIn(execution.KEY, held)  # never replaced
        self.assertEqual(len(self.cli.calls), calls)

    def test_after_an_unlock_a_lost_adaptive_record_still_holds_the_task(self):
        task_id, path = self.lost(lock=False)
        with test_reconciliation.system(procinfo.DEAD, "job_closed"):
            self.assert_paused(self.go(task_id), "attempt_reconciled")
        state = self.saved(path)
        self.assertIn("adaptive", state)
        state.pop("adaptive")
        save_json(path / "state.json", state)
        self.stale_lock(path)
        calls = len(self.cli.calls)
        with test_reconciliation.system(procinfo.DEAD, "job_closed"):  # the lost call's process file is still there
            held = self.go(task_id, force_unlock=True)
        self.assert_paused(held, "adaptive_state_missing")
        self.assertNotIn("adaptive", held)
        self.assertEqual(len(self.cli.calls), calls)


class LegacyUnlockTests(test_reconciliation.ReconciliationCase):
    EXECUTION = None

    def test_a_task_never_recorded_runs_as_before_once_its_stale_lock_is_released(self):
        task_id, path = self.task()
        save_json(path / ".run.lock", {"pid": gone_pid(), "start": OTHER, "time": "x", "task": task_id})
        state = self.go(task_id, force_unlock=True)
        self.assertEqual(state["status"], "done", state.get("last_error"))
        self.assertNotIn(execution.KEY, state)
        self.assertEqual([call["role"] for call in self.cli.calls], ["developer", "reviewer"])


class WordingTests(unittest.TestCase):
    """The page has words for every verdict, runner and process code a lock check can give."""

    def block(self, name: str) -> str:
        text = (Path(storage.__file__).parent / "static" / "js" / "tasks.js").read_text(encoding="utf-8")
        found = re.search(r"export const " + name + r" = \{(.*?)\n\};", text, re.S)
        self.assertIsNotNone(found, name)
        return found.group(1)

    def test_every_code_has_words(self):
        verdicts, runners, codes = self.block("LOCK_VERDICTS"), self.block("LOCK_RUNNERS"), self.block("LOCK_PROCESSES")
        for verdict in storage.VERDICTS:
            self.assertRegex(verdicts, rf"\b{verdict}:")
        for runner in storage.RUNNER_WORDS:
            self.assertRegex(runners, rf"\b{runner}:")
        tree = ("process_running", "process_unknown", "no_identity", "no_process_id", "group_running", "group_gone",
                "group_unknown", "descendants_unknown", "owner_running", "owner_unknown", "job_closed", "job_empty",
                "job_running", "job_unknown", "job_other_session")
        for code in (*tree, storage.PROCESS_GONE, storage.PROCESS_UNREADABLE):
            self.assertRegex(codes, rf"\b{code}:")
        source = Path(procinfo.__file__).read_text(encoding="utf-8")
        self.assertEqual(sorted(set(re.findall(r'(?:ALIVE|DEAD|UNKNOWN), "([a-z_]+)"', source))), sorted(tree))


class PrivacyTests(ServerCase):
    """What the dashboard is told: no process number, start time, job or session, in the snapshot, a task's details,
    a Stop answer or a start answer."""

    PRIVATE = re.compile(r'"(pid|owner_pid|owner_start|job_session|supervisor_pid)"\s*:')

    def setUp(self):
        super().setUp()
        self.project, _ = self.add_project()
        self.task_id, self.path = self.add_task(self.project)
        self.url = f"/api/projects/{self.project['id']}/tasks/{self.task_id}"

    def assert_private(self, value) -> str:
        text = json.dumps(value)
        self.assertFalse(self.PRIVATE.search(text), text[:2000])
        for private in (procinfo.identity() or "-", "PatchRondo-job-"):
            self.assertNotIn(private, text)
        return text

    def test_details_and_snapshot_hold_no_process_metadata(self):
        state = read_json(self.path / "state.json")
        state["history"].append({"version": 1, "id": "WE-0999", "task_id": self.task_id, "event": "recovery_wait_started",
                                 "at": "2026-10-10T10:00:00+00:00", "iteration": 0, "phase": "develop",
                                 "resume_at": "2026-10-10T11:00:00+00:00", "supervisor_pid": os.getpid()})
        save_json(self.path / "state.json", state)
        save_json(self.path / runinfo.MARKERS / f"{os.getpid()}.json",
                  {"pid": os.getpid(), "start": procinfo.identity(), "since": "x", "auto_resume": False, "lock": "released"})
        save_json(self.path / "runs" / "iteration-001" / "develop" / "attempt-001" / "launch.json",
                  {"pid": os.getpid(), "job": procinfo.JOB_NAME_PREFIX + "0" * 32, "job_session": 1})
        response, detail = self.get(self.url)
        self.assertEqual(response.status, 200, detail)
        self.assert_private(detail)
        self.assertEqual(read_json(self.path / "state.json")["history"][-1]["supervisor_pid"], os.getpid())  # kept saved
        response, snapshot = self.get("/api/snapshot")
        runtime = next(task for task in snapshot["tasks"] if task["id"] == self.task_id)["runtime"]
        self.assertEqual(runtime["activity"], "exiting")
        self.assert_private(snapshot)
        save_json(self.path / runinfo.MARKERS / f"{os.getpid()}.json",
                  {"pid": os.getpid(), "start": None, "since": "x", "auto_resume": False})
        response, snapshot = self.get("/api/snapshot")
        runtime = next(task for task in snapshot["tasks"] if task["id"] == self.task_id)["runtime"]
        self.assertEqual(runtime["unverified"], 1)
        self.assert_private(snapshot)

    def test_a_stale_lock_is_diagnosed_without_process_metadata_and_never_released_here_on_windows(self):
        (self.path / runinfo.MARKERS).mkdir(exist_ok=True)
        save_json(self.path / ".run.lock", {"pid": gone_pid(), "start": OTHER, "time": "x", "task": self.task_id,
                                            "run": RUN})
        save_json(self.path / "state.json", {**read_json(self.path / "state.json"), "status": "paused"})
        response, snapshot = self.get("/api/snapshot")
        runtime = next(task for task in snapshot["tasks"] if task["id"] == self.task_id)["runtime"]
        self.assertEqual((runtime["activity"], runtime["lock"]["run_id"]), ("stale_lock", RUN))
        self.assertEqual((runtime["lock"]["check"]["verdict"], runtime["lock"]["check"]["removable"]),
                         (storage.VERIFIED_ENDED, True))
        self.assertEqual(runtime["can_unlock"], os.name == "posix")
        self.assert_private(snapshot)
        if WINDOWS:
            response, data = self.post(f"{self.url}/run", {"unlock": True})
            self.assertEqual(response.status, 409, data)
            self.assertIn("--unlock in a terminal", data["error"])
            self.assertTrue((self.path / ".run.lock").exists())

    def test_a_run_is_not_started_beside_one_that_is_ending(self):
        save_json(self.path / runinfo.MARKERS / f"{os.getpid()}.json",
                  {"pid": os.getpid(), "start": procinfo.identity(), "since": "x", "auto_resume": False, "lock": "released"})
        with patch.object(self.app, "run_command", side_effect=AssertionError("no run may start")):
            response, data = self.post(f"{self.url}/run", {})
        self.assertEqual(response.status, 409, data)
        self.assertIn("ending", data["error"])

    @unittest.skipUnless(os.name == "posix", "the dashboard interrupts a run with SIGINT on POSIX only")
    def test_the_posix_stop_says_how_many_runs_it_interrupted_not_which(self):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(child.wait, 30)
        self.addCleanup(child.kill)
        save_json(self.path / runinfo.MARKERS / f"{child.pid}.json",
                  {"pid": child.pid, "start": procinfo.identity(child.pid), "since": "x", "auto_resume": False})
        response, data = self.post(f"{self.url}/stop", {})
        self.assertEqual((response.status, data), (202, {"signalled": 1}))
        child.wait(30)
        self.assertNotIn(str(child.pid), json.dumps(data))

    @unittest.skipUnless(WINDOWS, "the dashboard asks the run through its control channel on native Windows")
    def test_the_windows_stop_answer_names_no_process(self):
        response, data = self.post(f"{self.url}/stop", {"run_id": RUN})
        self.assertEqual(response.status, 409, data)
        self.assert_private(data)

    def test_a_start_answer_names_no_process(self):
        mark = self.root / "started"
        self.app.run_command = lambda project, task_id, flags: [sys.executable, "-c",
                                                                 f"open({str(mark)!r}, 'w').close()"]
        response, data = self.post(f"{self.url}/run", {})
        self.assertEqual(response.status, 202, data)
        self.assertNotIn("pid", data)


if __name__ == "__main__":
    unittest.main()
