"""The runs of a task read back from its history: identity, who was called, what it used, and what does not hold together.

Events are built by hand for the view (`trajectory.view`), which is pure, and
recorded by the engine for the rest, with the emulated CLI of `test_attempts`
and `test_adaptive`. No real CLI is started. Every amount an agent's CLI did
not report has to stay unknown: a test that finds a 0 there fails.
"""
import ast
import copy
from datetime import timedelta
import json
from pathlib import Path
import random
import sys
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evaluation_cases import APPROVES, CASES, COST, refuses, right, wrong  # noqa: E402
from test_acceptance import Agents  # noqa: E402
from test_adaptive import Scripted, WorkflowCase  # noqa: E402
from test_attempts import Crash  # noqa: E402

from patchrondo import adaptive, core, execution, history, providers, rag, recovery, report, sessions, streams, trajectory  # noqa: E402
from patchrondo.storage import read_json, save_json  # noqa: E402

TASK = "T-0123456789ab"
RUN, OTHER = "R-" + "a" * 16, "R-" + "b" * 16
PACKAGE = Path(core.__file__).parent
CLAUDE_FIELDS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")


class Reporting(Scripted):
    """The scripted CLI, with a Claude whose final result carries the usage and the cost its plan names."""

    def claude(self, argv, cwd, stdin, reviewer, plan):
        lines, code, stderr = super().claude(argv, cwd, stdin, reviewer, plan)
        if lines and lines[-1].get("type") == "result":
            if "usage" in plan:
                usage = plan["usage"]
                lines[-1]["usage"] = dict(zip(CLAUDE_FIELDS, usage)) if isinstance(usage, tuple) else usage
            if "cost" in plan:
                lines[-1]["total_cost_usd"] = plan["cost"]
        return lines, code, stderr


class ReportingCase(WorkflowCase):
    def setUp(self):
        super().setUp()
        self.cli = Reporting()
        guard = patch("patchrondo.providers.execute", side_effect=self.cli)
        guard.start()
        self.addCleanup(guard.stop)

    def steps(self, state: dict) -> list[dict]:
        return [step for run in trajectory.view(state)["runs"] for step in run["steps"]]


# --- the identity of a run --------------------------------------------------------------------------------------------

class RunIdentityTests(unittest.TestCase):
    def state(self) -> dict:
        return {"id": TASK, "iteration": 1, "phase": "develop", "history": []}

    def test_events_name_their_run_only_inside_one(self):
        state = self.state()
        before = history.append(state, "evidence_recorded")
        with history.of_run() as run:
            first, second = history.append(state, "run_started"), history.append(state, "task_paused")
        after = history.append(state, "authorization_decided")
        self.assertRegex(run, r"^R-[0-9a-f]{16}$")
        self.assertEqual((first["run_id"], second["run_id"]), (run, run))
        self.assertNotIn("run_id", before)
        self.assertNotIn("run_id", after)

    def test_a_run_inside_a_run_is_the_same_and_the_next_one_is_not(self):
        with history.of_run(RUN) as outer, history.of_run(OTHER) as inner:
            self.assertEqual((outer, inner), (RUN, RUN))
        with history.of_run() as one:
            pass
        with history.of_run() as two:
            pass
        self.assertNotEqual(one, two)

    def test_a_failed_run_leaves_no_identity_behind(self):
        with self.assertRaises(RuntimeError), history.of_run(RUN):
            raise RuntimeError
        self.assertNotIn("run_id", history.append(self.state(), "evidence_recorded"))

    def test_another_thread_is_not_in_the_run(self):
        # The dashboard records what the user asks on threads of its own: those events are of no run.
        seen = {}
        with history.of_run(RUN):
            thread = threading.Thread(target=lambda: seen.update(history.append(self.state(), "authorization_decided")))
            thread.start()
            thread.join()
        self.assertEqual(seen["event"], "authorization_decided")
        self.assertNotIn("run_id", seen)

    def test_a_run_id_of_another_form_is_refused_and_no_detail_sets_one(self):
        for value in ("", "R-1", "R-" + "g" * 16, RUN + "0", 7):
            with self.subTest(value=value), self.assertRaises(ValueError), history.of_run(value):
                pass
        with self.assertRaisesRegex(ValueError, "run_id"):
            history.append(self.state(), "run_started", run_id=RUN)


# --- what the CLIs report ---------------------------------------------------------------------------------------------

class ReportedUsageTests(unittest.TestCase):
    USAGE = dict(zip(CLAUDE_FIELDS, (3, 20, 100, 7)))

    def test_claude_usage_is_read_whole_or_not_at_all(self):
        final = {"type": "result", "usage": {**self.USAGE, "service_tier": "standard"}}
        self.assertEqual(providers._claude_usage(final), self.USAGE)
        self.assertEqual(providers._claude_usage(json.dumps(final)), self.USAGE)
        for broken in (None, [], "x", {}, {**self.USAGE, "output_tokens": None}, {**self.USAGE, "input_tokens": -1},
                       {**self.USAGE, "input_tokens": 1.5}, {**self.USAGE, "input_tokens": True},
                       {key: value for key, value in self.USAGE.items() if key != "cache_read_input_tokens"},
                       dict.fromkeys(CLAUDE_FIELDS, 0), {**self.USAGE, "output_tokens": history.COUNT_LIMIT},
                       dict.fromkeys(CLAUDE_FIELDS, 10 ** 400)):
            with self.subTest(usage=broken):
                self.assertIsNone(providers._claude_usage({"usage": broken}))
        for final in (None, "not json", "[]", 7):
            self.assertIsNone(providers._claude_usage(final))

    def test_an_event_and_an_attempt_record_count_up_to_the_same_number(self):
        self.assertEqual(history.COUNT_LIMIT, execution.COUNT_LIMIT)  # only a few modules may read `execution` (`test_execution`)

    def test_a_cost_is_a_positive_number_or_unknown(self):
        self.assertEqual(providers._claude_cost({"total_cost_usd": 0.0227824}), 0.022782)
        self.assertEqual(providers._claude_cost({"total_cost_usd": 2}), 2.0)
        # 10 ** 400 is valid JSON and no float holds it; 1e-9 rounds to a zero.
        for value in (0, 0.0, -1, True, "0.02", None, float("nan"), float("inf"), 10 ** 9, 10 ** 400, -10 ** 400, 1e-9):
            with self.subTest(value=str(value)[:20]):
                self.assertIsNone(providers._claude_cost({"total_cost_usd": value}))
        self.assertIsNone(providers._claude_cost(json.dumps({"total_cost_usd": 10 ** 400})))

    def codex(self, *turns) -> tuple:
        """What a Codex stream with these `usage` objects, one per turn, says the call used; and what its journal shows."""
        shown = []
        stream = streams.CodexStream("developer", PACKAGE, lambda kind, **fields: shown.append(fields))
        for usage in turns:
            stream.handle({"type": "turn.completed", "usage": usage})
        return stream.tokens, stream.usage, [(entry["input_tokens"], entry["output_tokens"]) for entry in shown]

    def test_codex_usage_is_read_whole_or_not_at_all(self):
        told = {"input_tokens": 10, "cached_input_tokens": 0, "output_tokens": 5}
        self.assertEqual(self.codex(told), (15, {"input_tokens": 10, "output_tokens": 5, "cached_input_tokens": 0}, [(10, 5)]))
        self.assertEqual(self.codex({**told, "output_tokens": 0})[0], 10)  # one kind may be zero, as for Claude
        # `Usage::default()`: what Codex writes when it received no count. Not a call that used nothing.
        nothing = {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0}
        self.assertEqual(self.codex(nothing), (None, None, [(None, None)]))
        self.assertEqual(self.codex(told, nothing)[:2], (None, None))  # a part is not the whole
        for broken in ({}, {"input_tokens": 3}, {**told, "input_tokens": -1}, {**told, "output_tokens": 10 ** 400}):
            self.assertEqual(self.codex(broken)[:2], (None, None))

    def test_an_observation_says_only_what_it_knows(self):
        seen = providers.Observation(watch=False)
        self.assertIsNone(seen.launch)
        self.assertEqual(seen.details(), {})
        seen.usage, seen.cost, seen.model = self.USAGE, 0.5, "sonnet"
        self.assertEqual(seen.details(), {"effective_model": "sonnet", "usage": self.USAGE, "cost_usd": 0.5,
                                          "cost_basis": "cli_estimate"})


class RecordedCallTests(ReportingCase):
    def ended(self, state: dict) -> list[dict]:
        return self.named(state, "attempt_ended")

    def test_the_end_of_a_call_carries_what_its_cli_reported(self):
        task_id, _ = self.task()
        self.cli.plan({**right(), "usage": (3, 20, 100, 7), "cost": 0.0227824}, APPROVES)
        state = self.go(task_id)
        self.assertEqual(state["status"], "done", state.get("last_error"))
        claude, codex = self.ended(state)
        self.assertEqual((claude["turns"], claude["tokens"], claude["usage"]), (3, 130, dict(zip(CLAUDE_FIELDS, (3, 20, 100, 7)))))
        self.assertEqual((claude["cost_usd"], claude["cost_basis"], claude["effective_model"]), (0.022782, "cli_estimate", "fake"))
        self.assertEqual((codex["turns"], codex["tokens"], codex["usage"]), (None, 15, {"input_tokens": 10, "output_tokens": 5}))
        self.assertFalse({"cost_usd", "cost_basis", "effective_model"} & codex.keys())  # its stream says neither
        # A Codex call has no turns: that is not a number nobody reported.
        self.assertEqual(trajectory.view(state)["totals"]["turns"], {"value": 3, "known": 1, "unknown": 0, "not_applicable": 1})
        self.assertIn("reviewer, codex; 1 call, tokens 15, cost unknown", "\n".join(trajectory.rows(state)))
        self.assertNotIn("call", self.named(state, "development_completed")[0])  # the attempt's event already says it

    def test_usage_changes_no_budget(self):
        charged = []
        for usage in ({}, {"usage": (3, 20, 100, 7), "cost": 9.0}):
            task_id, _ = self.task()
            self.cli.plan({"content": "good", **usage}, APPROVES)
            record = execution.load(self.go(task_id))
            charged.append([(str(line.unit), line.used, line.unknown) for line in record.budget.lines
                            if str(line.unit) != "seconds"])
        self.assertTrue(charged[0])
        self.assertEqual(charged[0], charged[1])

    def test_what_is_not_reported_or_reported_as_zero_stays_unknown(self):
        for told in ({}, {"usage": (0, 0, 0, 0), "cost": 0}, {"usage": {"input_tokens": 5}, "cost": "free"}):
            with self.subTest(told=told):
                task_id, _ = self.task()
                self.cli.plan({"content": "good", **told}, APPROVES)
                state = self.go(task_id)
                event = self.ended(state)[0]
                self.assertIsNone(event["tokens"])
                self.assertFalse({"usage", "cost_usd", "cost_basis"} & event.keys())
                total = trajectory.view(state)["totals"]
                self.assertEqual(total["cost_usd"], {"value": None, "known": 0, "unknown": 2, "not_applicable": 0})
                self.assertEqual(total["tokens"], {"value": 15, "known": 1, "unknown": 1, "not_applicable": 0})
                text = "\n".join(trajectory.rows(state))
                self.assertIn("cost unknown", text)
                self.assertNotIn("$0", text)

    def test_a_cost_no_float_can_hold_never_stops_the_step(self):
        for section in (self.EXECUTION, None):
            with self.subTest(execution=section):
                self.configure(execution=section)
                task_id, path = self.task()
                self.cli.plan({**right(), "usage": dict.fromkeys(CLAUDE_FIELDS, 10 ** 400), "cost": 10 ** 400}, APPROVES)
                state = self.go(task_id)
                self.assertEqual(state["status"], "done", state.get("last_error"))
                self.assertFalse([entry for entry in state["history"] if {"usage", "cost_usd"} & {*entry, *entry.get("call", {})}
                                  and entry.get("phase") == "develop"])
                total = trajectory.view(read_json(path / "state.json"))["totals"]
                self.assertEqual((total["calls"], total["cost_usd"]["known"], total["tokens"]["known"]), (2, 0, 1))

    def test_a_result_that_cannot_be_read_pauses_the_task_and_is_no_answer(self):
        # Without a stream the answer and the measures are one JSON text, and Python refuses a number this long.
        body = '{"type": "result", "subtype": "success", "result": "done", "total_cost_usd": ' + "9" * 5000 + "}"
        for section in (self.EXECUTION, None):
            with self.subTest(execution=section), patch.dict("os.environ", {"PATCHRONDO_LIVE_ACTIVITY": "0"}), \
                    patch("patchrondo.providers.execute", return_value=providers.Result(0, body, "")):
                self.configure(execution=section)
                state = self.go(self.task()[0])
                self.assertEqual((state["status"], state["last_error"]["kind"], state["phase"]), ("paused", "invalid_output", "develop"))
                self.assertNotIn("development_completed", self.events(state))
                self.assertIsNone(trajectory.view(state)["totals"]["cost_usd"]["value"])

    def test_codex_tokens_of_zero_are_not_recorded_as_a_count(self):
        task_id, _ = self.task()
        real = streams.CodexStream.handle

        def handle(stream, obj):  # the CLI received no count for its turn
            return real(stream, {**obj, "usage": {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0}}
                        if obj.get("type") == "turn.completed" else obj)

        self.cli.plan(right(), APPROVES)
        with patch.object(streams.CodexStream, "handle", handle):
            state = self.go(task_id)
        self.assertEqual(state["status"], "done", state.get("last_error"))
        codex = self.ended(state)[1]
        self.assertIsNone(codex["tokens"])
        self.assertNotIn("usage", codex)
        self.assertEqual(str(execution.load(state).step.last.tokens.availability), "unknown")
        self.assertIn("reviewer, codex; 1 call, tokens unknown, cost unknown", "\n".join(trajectory.rows(state)))

    def test_a_failed_call_keeps_what_it_used(self):
        self.configure(execution={"enabled": True, "profile": "standard"})
        task_id, _ = self.task()
        self.cli.plan({"max_turns": True, "turns": 40, "usage": (1, 2, 3, 4), "cost": 0.3})
        state = self.go(task_id)
        self.assertEqual(state["last_error"]["kind"], "max_turns")
        event = self.ended(state)[0]
        self.assertEqual((event["tokens"], event["cost_usd"]), (10, 0.3))

    def test_the_cost_of_a_resumed_session_is_not_taken_for_the_calls(self):
        # `total_cost_usd` of a resumed session holds its earlier calls: read as this call's, it would be counted twice.
        resumed = sessions.Resume.__new__(sessions.Resume)  # only what `_step` reads of it
        for name, value in (("session_id", "11111111-2222-4333-8444-555555555555"), ("capability", None)):
            object.__setattr__(resumed, name, value)
        final = {"type": "result", "subtype": "success", "result": "done", "num_turns": 2, "total_cost_usd": 0.5,
                 "usage": dict(zip(CLAUDE_FIELDS, (1, 1, 1, 1)))}
        for session, expected in ((None, 0.5), (resumed, None)):
            with self.subTest(resumed=session is not None):
                seen = providers.Observation(watch=False)
                with patch("patchrondo.providers.execute", return_value=providers.Result(0, json.dumps(final), "")), \
                        patch("patchrondo.agents.resume_command", return_value=["claude"]):
                    providers.OfficialCLI()._step("claude", "developer", "p", self.repo, self.home / "observed",
                                                  lambda *args, **fields: None, live=False, observation=seen, resume=session)
                self.assertEqual((seen.cost, seen.tokens), (expected, 4))


class UnrecordedCallTests(ReportingCase):
    """A task without an execution record has no attempt events: the event that ends the step says what its call used."""
    EXECUTION = None

    def test_the_completed_step_says_it(self):
        task_id, _ = self.task()
        self.cli.plan({**right(), "usage": (3, 20, 100, 7), "cost": 0.02}, APPROVES)
        state = self.go(task_id)
        call = self.named(state, "development_completed")[0]["call"]
        self.assertEqual({key: call[key] for key in ("role", "turns", "tokens", "cost_usd", "effective_model")},
                         {"role": "developer", "turns": 3, "tokens": 130, "cost_usd": 0.02, "effective_model": "fake"})
        self.assertGreaterEqual(call["elapsed_seconds"], 0)
        review = self.named(state, "review_completed")[0]["call"]
        self.assertEqual((review["role"], review["tokens"]), ("reviewer", 15))
        self.assertFalse({"turns", "cost_usd", "effective_model"} & review.keys())
        self.assertFalse(self.named(state, "attempt_started"))
        self.assertFalse([call for call in self.cli.calls if call["launch"]])  # started exactly as before: only measured

    def test_the_pause_says_it_when_the_call_failed(self):
        task_id, _ = self.task()
        self.cli.plan({"max_turns": True, "turns": 40, "usage": (1, 2, 3, 4), "cost": 0.3})
        state = self.go(task_id)
        self.assertEqual(state["last_error"]["kind"], "max_turns")
        call = self.named(state, "task_paused")[0]["call"]
        self.assertEqual((call["role"], call["tokens"], call["cost_usd"]), ("developer", 10, 0.3))
        self.assertEqual(self.steps(state)[0]["calls"][0]["failure_kind"], "max_turns")

    def test_a_review_whose_answer_was_refused_still_used_what_it_used(self):
        def unreadable(argv, cwd, stdin, reviewer, plan):
            Path(argv[argv.index("--output-last-message") + 1]).write_text("looks fine to me", encoding="utf-8")
            return [{"type": "thread.started", "thread_id": "fake"},
                    {"type": "turn.completed", "usage": {"input_tokens": 6, "output_tokens": 3}}], 0, ""

        task_id, _ = self.task()
        self.cli.plan(right(), APPROVES)
        with patch.object(self.cli, "codex", side_effect=unreadable):
            state = self.go(task_id)
        self.assertEqual((state["phase"], state["status"]), ("review", "paused"))
        self.assertEqual(self.named(state, "task_paused")[0]["call"]["tokens"], 9)

    def test_a_call_whose_step_never_completed_is_not_lost(self):
        # The review answered, then the files were found changed: no `review_completed` follows, and the call was made.
        task_id, path = self.task()
        late = Path(self.saved(path)["worktree"]) / "late.txt"
        self.cli.plan(right(), {"before_start": lambda: late.write_text("x", encoding="utf-8")})
        state = self.go(task_id)
        self.assertEqual(state["status"], "paused", state.get("last_error"))
        self.assertNotIn("review_completed", self.events(state))
        self.assertEqual(self.named(state, "task_paused")[0]["call"]["role"], "reviewer")

    def test_no_call_is_told_when_the_cli_was_never_started(self):
        task_id, _ = self.task()
        self.cli.plan({"missing": True})
        state = self.go(task_id)
        self.assertEqual(state["last_error"]["kind"], "configuration")
        self.assertNotIn("call", self.named(state, "task_paused")[0])
        view = trajectory.view(state)
        self.assertEqual((view["totals"]["calls"], view["unsettled_steps"]), (0, 1))

    def test_no_call_is_claimed_when_the_system_refused_to_start_the_cli(self):
        task_id, _ = self.task()
        with patch("patchrondo.providers.execute", side_effect=PermissionError("no right to run it")):
            state = self.go(task_id)
        self.assertEqual(state["status"], "paused")
        self.assertNotIn("call", self.named(state, "task_paused")[0])
        view = trajectory.view(state)
        self.assertEqual((view["totals"]["calls"], view["unsettled_steps"]), (0, 1))
        self.assertIn("whether it was called is not recorded", "\n".join(trajectory.rows(state)))

    def test_an_adapter_that_is_not_metered_is_called_as_before(self):
        task_id, _ = self.task()
        state = core.run_task(self.home, task_id, adapter=Agents())
        self.assertEqual(state["status"], "done", state.get("last_error"))
        self.assertFalse([entry for entry in state["history"] if "call" in entry])
        total = trajectory.view(state)["totals"]  # the calls were made; nothing is known of them
        self.assertEqual((total["calls"], total["tokens"]), (2, {"value": None, "known": 0, "unknown": 2, "not_applicable": 0}))

    def test_a_request_for_tests_says_what_it_used_in_the_event_that_ends_it(self):
        self.configure(tests=False)
        for plan, name, tokens in (({"usage": (1, 2, 3, 4), "cost": 0.1}, "test_draft_completed", 10),
                                   ({"max_turns": True, "usage": (1, 1, 1, 1)}, "test_draft_failed", 4)):
            with self.subTest(event=name):
                task_id, _ = self.task()
                self.cli.plan(right())
                self.assertEqual(self.go(task_id)["last_error"]["kind"], "tests_disabled")
                self.cli.plan(plan)
                state = core.draft_tests(self.home, task_id, environment=self.spy)
                event = self.named(state, name)[0]
                self.assertEqual((event["call"]["role"], event["call"]["tokens"]), ("developer", tokens))
                self.assertEqual([run["kind"] for run in trajectory.view(state)["runs"]], ["run", "test_draft"])
                self.assertEqual(self.steps(state)[-1]["calls"][0]["tokens"], tokens)


# --- who was called, and with what ------------------------------------------------------------------------------------

class StartedStepTests(ReportingCase):
    EXECUTION = None

    def test_the_started_events_name_the_provider_and_the_version_this_run_saw(self):
        real = type(self.spy).check
        shown = {"cli.claude": "2.1.295 (Claude Code)", "cli.codex": "a line in another form"}

        def check(manager, home, state, **options):
            record = real(manager, home, state, **options)
            for item in record["checks"]:
                if item["id"] in shown:
                    item["version"] = shown[item["id"]]
            return record

        task_id, _ = self.task()
        self.cli.plan(right(), APPROVES)
        with patch.object(type(self.spy), "check", check):
            state = self.go(task_id)
        develop, review = self.named(state, "development_started")[0], self.named(state, "review_started")[0]
        self.assertEqual((develop["provider"], develop["cli_version"]), ("claude", "2.1.295"))
        self.assertEqual(review["provider"], "codex")
        self.assertNotIn("cli_version", review)  # not in the form that CLI prints: unknown, never copied

    def test_a_version_is_never_taken_from_a_run_that_did_not_check(self):
        state = {"developer": "claude", "environment": {"checks": [{"id": "cli.claude", "version": "2.1.295 (Claude Code)"}]}}
        self.assertEqual(core._called(state, "developer", {}, checked=True)["cli_version"], "2.1.295")
        self.assertEqual(core._called(state, "developer", {"model": "sonnet"}, checked=False),
                         {"provider": "claude", "model": "sonnet"})
        for broken in (None, [], {"checks": None}, {"checks": ["x", {"id": "cli.claude"}]}):
            self.assertEqual(core._called({"developer": "claude", "environment": broken}, "developer", {}, checked=True),
                             {"provider": "claude"})

    def retrieving(self) -> str:
        cfg = read_json(self.home / "config.json")
        cfg["rag"]["enabled"] = True
        save_json(self.home / "config.json", cfg)
        return self.task()[0]

    def test_the_excerpts_an_agent_was_given_are_named_without_their_text(self):
        task_id, prompts, real = self.retrieving(), [], self.cli.claude

        def reads(argv, cwd, stdin, reviewer, plan):
            prompts.append(stdin)
            return real(argv, cwd, stdin, reviewer, plan)

        with patch.object(self.cli, "claude", side_effect=reads), \
                patch("patchrondo.rag.Index.search", return_value=[rag.Hit("src/app.py", 3, 9, "run", "BODY OF IT", 1.0)]):
            self.cli.plan(right(), APPROVES)
            state = self.go(task_id)
        given = self.named(state, "development_started")[0]["retrieved"]
        self.assertEqual([(entry["path"], entry["lines"]) for entry in given], [("src/app.py", "3-9")])
        self.assertRegex(given[0]["digest"], r"^[0-9a-f]{12}$")
        self.assertIn("### src/app.py:3-9", prompts[0])  # the reference is what the prompt holds
        self.assertNotIn("BODY OF IT", json.dumps(state["history"]))
        self.assertEqual(self.steps(state)[0]["retrieved"], 1)

    def test_nothing_found_retrieval_off_and_a_failed_search_are_three_different_things(self):
        task_id = self.retrieving()
        with patch("patchrondo.rag.Index.search", return_value=[]):
            self.cli.plan(right(), APPROVES)
            nothing = self.go(task_id)
        self.assertEqual(self.named(nothing, "development_started")[0]["retrieved"], [])
        task_id = self.retrieving()
        with patch("patchrondo.rag.retrieve", side_effect=OSError("no index")):
            self.cli.plan(right(), APPROVES)
            failed = self.go(task_id)
        self.assertNotIn("retrieved", self.named(failed, "development_started")[0])
        names = self.events(failed)
        self.assertEqual(names[names.index("development_started") + 1], "retrieval_failed")
        self.assertEqual(names[names.index("review_started") + 1], "retrieval_failed")
        self.configure()  # off
        self.cli.plan(right(), APPROVES)
        off = self.go(self.task()[0])
        self.assertNotIn("retrieved", self.named(off, "development_started")[0])
        self.assertNotIn("retrieval_failed", self.events(off))

    def test_only_the_excerpts_that_fit_the_budget_are_named(self):
        hits = [rag.Hit("a.md", 1, 3, "A", "text", 2.0), rag.Hit("b.py", 1, 2, "", "x" * 5000, 1.0)]
        with patch("patchrondo.rag.Index.search", return_value=hits):
            text, given = rag.retrieve(self.home, self.repo, "q", max_chunks=5, max_chars=1000)
        self.assertEqual([entry["path"] for entry in given], ["a.md"])
        self.assertNotIn("b.py", text)


# --- the view, on events built by hand --------------------------------------------------------------------------------

def events(*named, run: str | None = RUN, first: int = 1) -> list[dict]:
    return [{"version": 1, "id": f"WE-{first + place:04d}", "task_id": TASK, "event": name, "iteration": 1, "phase": "develop",
             "at": f"2026-12-20T10:{(first + place) // 60:02d}:{(first + place) % 60:02d}+00:00",
             **({"run_id": run} if run else {}), **details} for place, (name, details) in enumerate(named)]


STEP = (("run_started", {}), ("development_started", {"provider": "claude"}), ("attempt_started", {"attempt": "CX-0001"}),
        ("attempt_ended", {"attempt": "CX-0001", "outcome": "COMPLETED", "termination": "exited", "turns": 4, "tokens": 90,
                           "elapsed_seconds": 12, "cost_usd": 0.25}),
        ("development_completed", {}), ("task_paused", {"reason": "quota"}))


def str_safe(value) -> str:
    """`repr`, for values that hold whole numbers longer than Python writes in decimal."""
    if isinstance(value, dict):
        return repr({key: str_safe(item) for key, item in value.items()})
    if isinstance(value, list):
        return repr([str_safe(item) for item in value])
    return hex(value) if type(value) is int else repr(value)


def codes(view: dict) -> list[str]:
    return [problem["code"] for problem in view["problems"]]


class ViewTests(unittest.TestCase):
    def view(self, entries, **state) -> dict:
        return trajectory.view({"id": TASK, "status": "paused", "history": entries, **state})

    def test_a_run_is_read_back_whole(self):
        view = self.view(events(*STEP))
        self.assertEqual((view["problems"], view["outside"], len(view["runs"])), ([], 0, 1))
        run = view["runs"][0]
        self.assertEqual((run["run_id"], run["identified"], run["events"], run["first_event"], run["last_event"]),
                         (RUN, True, 6, "WE-0001", "WE-0006"))
        self.assertEqual(run["end"], {"event": "task_paused", "reason": "quota"})
        step = run["steps"][0]
        self.assertEqual((step["role"], step["outcome"], step["again"], len(step["calls"])), ("developer", "completed", False, 1))
        self.assertEqual(run["totals"], {"calls": 1, "uncertain": 0, "turns": {"value": 4, "known": 1, "unknown": 0, "not_applicable": 0},
                                         "tokens": {"value": 90, "known": 1, "unknown": 0, "not_applicable": 0},
                                         "cost_usd": {"value": 0.25, "known": 1, "unknown": 0, "not_applicable": 0},
                                         "elapsed_seconds": {"value": 12, "known": 1, "unknown": 0, "not_applicable": 0}})

    def test_a_duplicate_event_is_reported_and_counted_once(self):
        entries = events(*STEP)
        view = self.view(entries[:4] + [copy.deepcopy(entries[3])] + entries[4:])
        self.assertEqual(codes(view), ["DUPLICATE_ID"])
        self.assertEqual(view["totals"]["cost_usd"]["value"], 0.25)
        unrecorded = events(("run_started", {}), ("development_started", {}),
                            ("development_completed", {"call": {"tokens": 5, "cost_usd": 0.5}}))
        twice = self.view(unrecorded + [unrecorded[-1]], status="running")
        self.assertEqual((codes(twice), twice["totals"]["calls"], twice["totals"]["cost_usd"]["value"]), (["DUPLICATE_ID"], 1, 0.5))

    def test_what_does_not_hold_together_is_said_and_left_alone(self):
        entries = events(*STEP)
        entries[1], entries[2] = entries[2], entries[1]
        self.assertEqual(codes(self.view(entries)), ["CALL_WITHOUT_STEP", "OUT_OF_ORDER"])
        strange = ["x", None, {"event": 3}, {**events(("run_started", {}))[0], "task_id": "T-other"},
                   {**events(("run_started", {}))[0], "version": 2}]
        view = self.view(strange)
        self.assertEqual(codes(view), ["NOT_AN_EVENT"] * 3 + ["ANOTHER_TASK", "NEWER_VERSION"])
        self.assertEqual(view["runs"], [])
        self.assertEqual(codes(self.view(events(("run_started", {}), ("attempt_ended", {"attempt": "CX-0009"}),
                                                ("task_paused", {})))), ["END_WITHOUT_START"])
        self.assertEqual(codes(self.view("lost")), ["HISTORY_UNREADABLE"])

    def test_a_run_without_an_end_is_said_unless_the_task_is_running(self):
        entries = events(*STEP[:3])
        lost = self.view(entries)
        self.assertEqual(codes(lost), ["RUN_WITHOUT_END"])
        self.assertIsNone(lost["runs"][0]["end"])
        # The call was recorded before its process existed, and nothing says that there was one: not counted as made.
        self.assertEqual((lost["totals"]["calls"], lost["totals"]["uncertain"], lost["totals"]["tokens"]),
                         (0, 1, {"value": None, "known": 0, "unknown": 0, "not_applicable": 0}))
        self.assertEqual(codes(self.view(entries, status="running")), [])
        again = self.view(entries + events(("run_started", {}), run=OTHER, first=4), status="running")
        self.assertEqual([(problem["code"], problem["run"]) for problem in again["problems"]], [("RUN_WITHOUT_END", 1)])

    def test_the_end_of_a_call_found_by_a_later_run_belongs_to_the_call(self):
        entries = events(*STEP[:3]) + events(("attempt_ended", {"attempt": "CX-0001", "outcome": "INTERRUPTED", "found": True,
                                                              "termination": "reconciled"}), ("task_paused", {}),
                                             run=OTHER, first=4)
        view = self.view(entries)
        self.assertEqual([len(run["steps"]) for run in view["runs"]], [1, 0])
        self.assertEqual(view["runs"][0]["steps"][0]["calls"][0]["outcome"], "INTERRUPTED")
        self.assertEqual((view["totals"]["calls"], view["totals"]["uncertain"]), (1, 0))

    def test_a_call_nothing_confirms_is_told_apart_from_the_calls_made(self):
        entries = events(*STEP[:5], ("review_started", {"provider": "codex"}), ("attempt_started", {"attempt": "CX-0002"}))
        view = self.view(entries)
        self.assertEqual((view["totals"]["calls"], view["totals"]["uncertain"], view["unsettled_steps"]), (1, 1, 0))
        self.assertEqual([call["started"] for step in view["runs"][0]["steps"] for call in step["calls"]], [True, None])
        text = "\n".join(trajectory.rows({"id": TASK, "history": entries}))
        self.assertIn("reviewer, codex; 1 call may have been made: no end is recorded; no recorded end", text)
        self.assertIn("All runs: 1 call, turns 4 (at least), tokens 90 (at least)", text)  # what it used, if made, is in no sum
        self.assertIn("; 1 more call may have been made: no end is recorded.", text)
        # An end that does not say whether a process ran confirms nothing either.
        silent = self.view(entries + events(("attempt_ended", {"attempt": "CX-0002"}), first=50))
        self.assertEqual((silent["totals"]["calls"], silent["totals"]["uncertain"]), (1, 1))

    def test_a_call_found_gone_by_a_later_run_was_made(self):
        for ended, used in ((None, None), ({"termination": "unverified", "outcome": "TIMED_OUT", "tokens": 70}, 70)):
            with self.subTest(ended=ended):
                first = events(*STEP[:3], *([("attempt_ended", {"attempt": "CX-0001", **ended})] if ended else []))
                found = events(("run_started", {}), ("attempt_reconciled", {"attempt": "CX-0001", "outcome": "UNKNOWN"}),
                               ("task_paused", {"reason": "attempt_reconciled"}), run=OTHER, first=20)
                view = self.view(first + found)
                self.assertEqual((view["totals"]["calls"], view["totals"]["uncertain"]), (1, 0))
                self.assertEqual(view["totals"]["tokens"]["value"], used)  # its own end still says what it used
                self.assertEqual(view["runs"][0]["steps"][0]["calls"][0]["outcome"], "UNKNOWN")
        self.assertEqual(codes(self.view(events(("run_started", {}), ("attempt_reconciled", {"attempt": "CX-0009"}),
                                                ("task_paused", {})))), ["END_WITHOUT_START"])

    def test_amounts_saved_by_an_earlier_version_are_held_to_the_same_rules(self):
        for told in ({"tokens": 0, "usage": {"input_tokens": 0, "output_tokens": 0}, "cost_usd": 0},
                     {"tokens": 10 ** 400, "turns": 10 ** 400, "cost_usd": 10 ** 400}):
            with self.subTest(told=str(told)[:40]):
                ended = ("attempt_ended", {"attempt": "CX-0001", "outcome": "COMPLETED", "termination": "exited", **told})
                view = self.view(events(*STEP[:3], ended, *STEP[4:]))
                for name in ("tokens", "cost_usd", "turns"):
                    self.assertEqual(view["totals"][name], {"value": None, "known": 0, "unknown": 1, "not_applicable": 0})
                self.assertFalse(view["runs"][0]["steps"][0]["calls"][0]["usage"])
                self.assertIn("tokens unknown", "\n".join(trajectory.rows({"id": TASK, "history": events(*STEP[:3], ended)})))

    def test_a_call_that_never_ran_used_nothing_and_is_not_a_call(self):
        entries = events(("run_started", {}), ("development_started", {}), ("attempt_started", {"attempt": "CX-0001"}),
                         ("attempt_ended", {"attempt": "CX-0001", "termination": "not_started", "tokens": 0, "turns": 0}),
                         ("task_paused", {"reason": "configuration"}))
        total = self.view(entries)["totals"]
        self.assertEqual((total["calls"], total["tokens"]), (0, {"value": None, "known": 0, "unknown": 0, "not_applicable": 0}))

    def test_older_events_are_placed_by_order_and_said_to_be(self):
        older = [{"at": "2026-10-01T10:00:00+00:00", "event": name, "iteration": 1, **more} for name, more in (
            ("run_started", {}), ("development_started", {"model": "opus"}), ("task_paused", {"reason": "tests_disabled"}),
            ("evidence_recorded", {}), ("run_started", {}), ("development_started", {}), ("development_completed", {}),
            ("task_completed", {}))]
        view = self.view(older, status="done")
        self.assertEqual([(run["identified"], run["run_id"], run["events"]) for run in view["runs"]],
                         [(False, None, 3), (False, None, 4)])
        self.assertEqual(view["outside"], 1)  # what the user recorded between the two
        self.assertEqual([step["again"] for run in view["runs"] for step in run["steps"]], [False, True])
        self.assertEqual((view["problems"], view["unsettled_steps"]), ([], 1))  # the first does not say if it was called
        self.assertIsNone(view["runs"][0]["steps"][0]["provider"])  # absent then: never filled in from the task
        self.assertIn("placed by order", "\n".join(trajectory.rows({"id": TASK, "history": older, "status": "done"})))

    def test_a_request_of_the_user_is_never_put_in_the_run_before_it(self):
        older = [{"event": "run_started", "iteration": 1}, {"event": "attempt_released", "iteration": 1, "attempt": "CX-0001"}]
        view = self.view(older)
        self.assertEqual((view["outside"], view["runs"][0]["events"]), (1, 1))

    def test_the_wait_for_a_quota_is_told_apart_from_the_work(self):
        entries = events(("run_started", {}), ("development_started", {}), ("task_paused", {"reason": "quota"}),
                         ("recovery_scheduled", {}), ("recovery_wait_started", {}))
        entries += events(("recovery_retry_started", {}), ("run_started", {}), ("development_started", {}),
                          ("development_completed", {}), ("task_completed", {}), first=100)
        view = self.view(entries, status="done")
        self.assertEqual(len(view["runs"]), 1)
        run = view["runs"][0]
        self.assertEqual((run["retries"], run["end"]["event"], [wait["seconds"] for wait in run["waits"]]),
                         (1, "task_completed", [95]))

    def test_a_retry_is_counted_where_it_is_told_and_not_by_how_often_a_run_started(self):
        paused = events(("run_started", {}), ("development_started", {}), ("task_paused", {"reason": "quota"}),
                        ("recovery_scheduled", {}), ("recovery_wait_started", {}))
        # The supervisor was lost while it waited. The next one waits for the same plan: its first start is the retry.
        retried = (("recovery_wait_started", {}), ("recovery_retry_started", {}), ("run_started", {}),
                   ("development_started", {}), ("task_completed", {}))
        view = self.view(paused + events(*retried, run=OTHER, first=20), status="done")
        self.assertEqual([run["retries"] for run in view["runs"]], [0, 1])
        # Asked again by the user after the plan was dropped: a run like any other.
        view = self.view(paused + events(("recovery_cancelled", {}), *retried[2:], run=OTHER, first=20), status="done")
        self.assertEqual([run["retries"] for run in view["runs"]], [0, 0])
        # Older events are placed by order: the retry is the run that follows, and the wait is of the run before it.
        view = self.view([{key: value for key, value in entry.items() if key != "run_id"}
                          for entry in paused[:4] + events(*retried, first=20)], status="done")
        self.assertEqual([(run["retries"], len(run["waits"])) for run in view["runs"]], [(0, 1), (1, 0)])

    def test_anything_in_a_history_is_read_without_raising(self):
        choice = random.Random(20261220)
        values = [None, 0, -1, 1.5, float("nan"), float("inf"), 10 ** 400, 10 ** 4400, True, "", "x", [], ["x", 3], {}, {"a": 1},
                  {"tokens": "5", "cost_usd": -3}, {"tokens": 10 ** 4400, "turns": 10 ** 4400, "cost_usd": 10 ** 400}]
        names = [*trajectory.STARTS, *trajectory.COMPLETED, *trajectory.ENDS, *trajectory.REQUESTS, "run_started",
                 "attempt_started", "attempt_ended", "attempt_reconciled", "tests_completed", "recovery_wait_started",
                 "recovery_retry_started"]
        fields = ["termination", "id", "task_id", "version", "at", "iteration", "run_id", "attempt", "call", "usage", "tokens", "cost_usd",
                  "statuses", "truncated", "finding_ids", "verdict", "retrieved", "reason", "provider", "cli_version"]
        for _ in range(400):
            entries = [choice.choice([{"event": choice.choice(names), **{field: choice.choice(values) for field in
                                                                        choice.sample(fields, choice.randint(0, 9))}},
                                      choice.choice(values)]) for _ in range(choice.randint(0, 12))]
            state = {"id": choice.choice([TASK, None, 3]), "history": entries, "status": choice.choice(values)}
            before = copy.deepcopy(state)
            view = trajectory.view(state)
            trajectory.rows(state)
            self.assertEqual(str_safe(state), str_safe(before))
            for name in trajectory.MEASURES:
                found = view["totals"][name]
                self.assertEqual(found["value"] is None, found["known"] == 0, entries)
        for state in (None, [], {}, {"history": None}):
            trajectory.view(state)

    def test_the_problems_listed_are_bounded_and_their_number_is_whole(self):
        view = self.view(["x"] * 500)
        self.assertEqual((len(view["problems"]), view["problem_count"]), (trajectory.PROBLEMS, 500))
        self.assertEqual(trajectory.rows({"history": ["x"] * 500}), [])  # no run: the History section says what it holds
        text = "\n".join(trajectory.rows({"id": TASK, "history": events(*STEP) + ["x"] * 500}))
        self.assertIn("an entry is not an event (100); 400 more not listed", text)


class StructureTests(unittest.TestCase):
    @staticmethod
    def imported(name: str) -> set[str]:
        return {alias.name for node in ast.walk(ast.parse((PACKAGE / name).read_text(encoding="utf-8")))
                if isinstance(node, (ast.Import, ast.ImportFrom)) for alias in node.names}

    def test_the_engine_never_reads_the_view(self):
        for name in ("core.py", "recovery.py", "gate.py", "adaptive.py", "execution.py", "providers.py", "history.py",
                     "acceptance.py", "findings.py", "progress.py"):
            self.assertNotIn("trajectory", self.imported(name), name)

    def test_the_view_opens_starts_and_writes_nothing(self):
        self.assertEqual(self.imported("trajectory.py"), {"annotations", "datetime", "COUNT_LIMIT", "history"})
        tree = ast.parse((PACKAGE / "trajectory.py").read_text(encoding="utf-8"))
        self.assertFalse([node for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                          and node.func.id in {"open", "exec", "eval", "__import__"}])


# --- whole tasks, read back from their history alone ------------------------------------------------------------------

class EvaluationTests(ReportingCase):
    def check(self, case) -> None:
        self.configure(execution=case.execution, max_iterations=case.max_iterations)
        self.cli.calls.clear()
        task_id, path = self.task()
        for plans in case.runs:
            self.cli.plan(*copy.deepcopy(plans))
            state = self.go(task_id)
            self.assertEqual(self.cli.plans, [])  # every call the case describes was made
        error = state["last_error"]
        self.assertEqual((state["status"], error["kind"] if isinstance(error, dict) else error), (case.status, case.reason))
        view = trajectory.view(read_json(path / "state.json"))
        self.assertEqual((view["problems"], view["outside"], view["unsettled_steps"]), ([], 0, 0))
        self.assertEqual(len(view["runs"]), len(case.runs))
        self.assertEqual(len({run["run_id"] for run in view["runs"]}), len(case.runs))
        steps = [step for run in view["runs"] for step in run["steps"]]
        made = {role: sum(len(step["calls"]) for step in steps if step["role"] == role) for role in ("developer", "reviewer")}
        self.assertEqual(made, {"developer": case.developer_calls, "reviewer": case.reviewer_calls})
        self.assertEqual(made, {role: self.roles().count(role) for role in made})  # what really was called
        self.assertEqual(sum(step["verdict"] is not None for step in steps), case.iterations)
        self.assertEqual(len({name for step in steps for name in step["findings"]}), case.findings)
        if case.streak is not None:
            self.assertEqual(adaptive.load(state).streak, case.streak)
        # Each developer's call reported a cost, no reviewer's did: a lower bound that says so, never a zero.
        self.assertEqual(view["totals"]["cost_usd"], {"value": round(COST * case.developer_calls, 6),
                                                      "known": case.developer_calls, "unknown": case.reviewer_calls,
                                                      "not_applicable": 0})
        self.assertIn(f"at least; unknown for {case.reviewer_calls} call", "\n".join(trajectory.rows(state)))

    def test_each_case_comes_to_what_it_says_and_its_history_tells_it_whole(self):
        for case in CASES:
            with self.subTest(case=case.name):
                self.check(case)

    def test_a_lost_run_is_told_and_the_next_one_is_another(self):
        for section in (self.EXECUTION, None):
            with self.subTest(execution=section):
                self.configure(execution=section)
                task_id, path = self.task()
                self.cli.plan({"crash": "running"})
                with self.assertRaises(Crash):
                    self.go(task_id)
                view = trajectory.view({**self.saved(path), "status": "paused"})
                self.assertEqual(codes(view), ["RUN_WITHOUT_END"])
                self.assertIsNone(view["totals"]["cost_usd"]["value"])
                # Its process ran, and the history of a lost run cannot say so: told as uncertain, never as made.
                self.assertEqual((view["totals"]["calls"], view["totals"]["uncertain"] + view["unsettled_steps"]), (0, 1))
                if section is None:
                    self.cli.plan(right(), APPROVES)
                    done = trajectory.view(self.go(task_id))
                    self.assertEqual([run["end"] and run["end"]["event"] for run in done["runs"]], [None, "task_completed"])
                    self.assertTrue(done["runs"][1]["steps"][0]["again"])

    def test_a_run_lost_before_its_call_had_a_folder_made_no_call(self):
        task_id, path = self.task()
        with patch("patchrondo.core.runfiles.allocate", side_effect=Crash()), self.assertRaises(Crash):
            self.go(task_id)
        view = trajectory.view(self.saved(path))
        self.assertEqual((self.cli.calls, view["totals"]["calls"], view["totals"]["uncertain"]), ([], 0, 1))
        self.cli.plan(right(), APPROVES)
        state = self.go(task_id)  # the next run proves that nothing was started, and says so
        self.assertEqual(state["status"], "done", state.get("last_error"))
        view = trajectory.view(state)
        self.assertEqual((len(self.cli.calls), view["totals"]["calls"], view["totals"]["uncertain"]), (2, 2, 0))
        self.assertIn("no call was started", "\n".join(trajectory.rows(state)))

    def test_the_report_tells_the_runs_and_never_stops_a_checkpoint(self):
        task_id, path = self.task()
        self.cli.plan(wrong(1), refuses("Wrong."), right(), APPROVES)
        self.go(task_id)
        section = (path / "report.md").read_text(encoding="utf-8").split("## Runs")[1].split("## ")[0]
        for words in ("iteration 1, developer, claude", "iteration 1, reviewer, codex", "CHANGES_REQUESTED", "findings RF-001",
                      "All runs: 4 calls"):
            self.assertIn(words, section)
        with patch("patchrondo.trajectory.view", side_effect=RuntimeError("no")):
            self.assertIn("The runs could not be read back (RuntimeError)", report.render_report(self.saved(path)))

    def test_retries_waited_for_are_one_run(self):
        self.configure(execution=None)
        task_id, _ = self.task()
        self.cli.plan({"quota": True}, right(), APPROVES)
        at = [recovery.utcnow()]

        def sleep(seconds):
            at[0] += timedelta(seconds=seconds)

        with patch("patchrondo.core.EnvironmentManager", return_value=self.spy):
            state = recovery.supervise(self.home, task_id, auto_resume=True, clock=lambda: at[0], sleep=sleep)
            self.assertEqual(state["status"], "done", state.get("last_error"))
            self.cli.plan(right(), APPROVES)
            other = recovery.supervise(self.home, self.task()[0], auto_resume=False)
        view = trajectory.view(state)
        self.assertEqual((len(view["runs"]), view["runs"][0]["retries"], len(view["runs"][0]["waits"])), (1, 1, 1))
        self.assertEqual(len({entry.get("run_id") for entry in state["history"]}), 1)
        self.assertEqual([step["outcome"] for step in view["runs"][0]["steps"]], ["paused", "completed", "completed"])
        self.assertNotEqual(other["history"][0]["run_id"], state["history"][0]["run_id"])

    def test_a_supervisor_started_again_while_it_waited_makes_a_retry(self):
        self.configure(execution=None)
        task_id, _ = self.task()
        self.cli.plan({"quota": True}, right(), APPROVES)
        at, lost = [recovery.utcnow()], [True]

        def sleep(seconds):
            if lost.pop() if lost else False:
                raise KeyboardInterrupt
            at[0] += timedelta(seconds=seconds)

        with patch("patchrondo.core.EnvironmentManager", return_value=self.spy):
            waiting = recovery.supervise(self.home, task_id, auto_resume=True, clock=lambda: at[0], sleep=sleep)
            self.assertEqual((waiting["status"], waiting["recovery"]["status"]), ("paused", "scheduled"))
            state = recovery.supervise(self.home, task_id, auto_resume=True, clock=lambda: at[0], sleep=sleep)
        self.assertEqual(state["status"], "done", state.get("last_error"))
        view = trajectory.view(state)
        self.assertEqual([run["retries"] for run in view["runs"]], [0, 1])
        self.assertEqual(sum(run["retries"] for run in view["runs"]), len(self.named(state, "recovery_retry_started")))
        self.assertIn("automatic retries: 1", "\n".join(trajectory.rows(state)))


if __name__ == "__main__":
    unittest.main()
