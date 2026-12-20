"""The turns a Claude call used (Phase 2.5, Step 15C.2C): API responses, as `--max-turns` counts them.

Claude Code's `num_turns` counts the entries of its transcript. The authorized
calls of November 26, 2026 reported 8 for two API responses, and 2 for each
call of one turn. The shapes below repeat those calls with scripted lines: no
provider is started.
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_attempts import AttemptCase, FakeCLI  # noqa: E402

from patchrondo import execution, providers, streams  # noqa: E402
from patchrondo.core import run_task  # noqa: E402
from patchrondo.execution import Availability, Unit  # noqa: E402

RESULT = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 8, "result": "Done."}


def said(*names, parent=None) -> list[dict]:
    """One `assistant` line for each name, the `message.id` of its API response; None leaves the ID out."""
    return [{"type": "assistant", "parent_tool_use_id": parent,
             "message": {**({} if name is None else {"id": name}), "content": [{"type": "text", "text": "Working"}]}}
            for name in names]


class StreamTurnTests(unittest.TestCase):
    def read(self, *objects, extra: bytes = b"") -> streams.ClaudeStream:
        self.events = []
        stream = streams.open_stream("claude", "developer", Path(tempfile.gettempdir()),
                                     lambda kind, **fields: self.events.append({"type": kind, **fields}))
        stream.feed("".join(json.dumps(obj) + "\n" for obj in objects).encode("utf-8") + extra)
        stream.close()
        return stream

    def test_the_lines_of_one_response_are_one_turn(self):
        # Call 15 of Step 15C.1: two responses, the first one printed as text and three parallel tools.
        stream = self.read(*said("msg_1", "msg_1", "msg_1", "msg_1", "msg_2"), RESULT)
        self.assertEqual(stream.turns, 2)
        self.assertEqual(providers._claude_turns(stream.result, stream.turns, 4), 2)
        # The journal says what the budget is charged, not the entries of the transcript.
        self.assertEqual([event["turns"] for event in self.events if event.get("status") == "result"], [2])

    def test_without_certainty_there_is_no_count(self):
        oversized = b'{"type": "assistant", "message": {"id": "msg_2", "content": "' + b"x" * (9 << 20) + b'"}}\n'
        cases = {
            "no final result": (said("msg_1"), b""),
            "a response without an ID": ([*said("msg_1", None), RESULT], b""),
            "an ID that is not text": ([*said("msg_1", 7), RESULT], b""),
            "an empty ID": ([*said("msg_1", ""), RESULT], b""),
            "an ID too long to keep": ([*said("msg_1", "m" * (streams.RESPONSE_ID_LIMIT + 1)), RESULT], b""),
            "a message that is not an object": ([*said("msg_1"), {"type": "assistant", "message": "text"}, RESULT], b""),
            "no response at all": ([RESULT], b""),
            "a line cut in the middle": ([*said("msg_1"), RESULT], b'{"type": "assistant", "message": {"id": "ms\n'),
            "a line too long to read": ([*said("msg_1"), RESULT], oversized),
        }
        for name, (objects, extra) in cases.items():
            with self.subTest(name):
                self.assertIsNone(self.read(*objects, extra=extra).turns)

    def test_too_many_responses_are_not_counted_short(self):
        with patch("patchrondo.streams.RESPONSES_LIMIT", 2):
            self.assertIsNone(self.read(*said("msg_1", "msg_2", "msg_3"), RESULT).turns)
            self.assertEqual(self.read(*said("msg_1", "msg_2"), RESULT).turns, 2)

    def test_a_delegated_run_is_not_a_turn_of_this_call(self):
        self.assertEqual(self.read(*said("msg_1"), *said("msg_s", parent="toolu_1"), RESULT).turns, 1)


class UsageTests(unittest.TestCase):
    LIMIT = {**RESULT, "subtype": "error_max_turns", "is_error": True, "num_turns": 2}

    def test_the_result_stands_when_the_responses_were_not_counted(self):
        self.assertEqual(providers._claude_turns(RESULT), 8)
        self.assertEqual(providers._claude_turns(json.dumps(RESULT)), 8)

    def test_a_result_without_turns_stays_unknown(self):
        for turns in (None, "8", True, -1):
            with self.subTest(turns=turns):
                self.assertIsNone(providers._claude_turns({**RESULT, "num_turns": turns}, 2, 4))
        self.assertIsNone(providers._claude_turns(None, 2, 4))

    def test_a_call_that_reached_its_limit_used_all_of_it(self):
        self.assertEqual(providers._claude_turns(self.LIMIT, 1, 1), 1)  # a call of P6: one turn, reported as two
        self.assertEqual(providers._claude_turns(self.LIMIT, 1, 40), 40)  # fewer were seen than the CLI says it used
        self.assertEqual(providers._claude_turns(self.LIMIT, 41, 40), 41)


class NamedCLI(FakeCLI):
    """`FakeCLI` whose Claude names its responses: `responses` lists the `message.id` of each assistant line."""

    def claude(self, argv, cwd, stdin, reviewer, plan):
        lines, code, stderr = super().claude(argv, cwd, stdin, reviewer, plan)
        if "responses" in plan:
            place = next(index for index, line in enumerate(lines) if line["type"] == "assistant")
            lines[place:place + 1] = said(*plan["responses"])
        return lines, code, stderr


class BudgetTests(AttemptCase):
    EXECUTION = {"enabled": True, "profile": "standard", "adaptive": True,
                 "continuation": {"checkpoint_resume": True, "native_resume": "off"}}

    def setUp(self):
        super().setUp()
        self.cli = NamedCLI()
        guard = patch("patchrondo.providers.execute", side_effect=self.cli)
        guard.start()
        self.addCleanup(guard.stop)

    def developed(self, *plans) -> tuple[dict, execution.ExecutionRecord]:
        self.configure(tests=False)
        task_id, _path = self.task()
        self.cli.plan(*plans)
        state = run_task(self.home, task_id)
        return state, execution.load(state)

    def used(self, record) -> int:
        return record.step.budget.line(Unit.CLAUDE_TURNS).used

    def test_the_budget_is_charged_the_responses(self):
        state, record = self.developed({"responses": ["msg_1", "msg_1", "msg_2"], "turns": 8})
        self.assertEqual(state["last_error"]["kind"], "tests_disabled")
        turns = record.step.last.turns
        self.assertEqual((turns.availability, turns.value, self.used(record)), (Availability.OBSERVED, 2, 2))

    def test_without_live_activity_the_reported_number_is_charged(self):
        with patch.dict(os.environ, {"PATCHRONDO_LIVE_ACTIVITY": "0"}):
            _state, record = self.developed({"responses": ["msg_1", "msg_2"], "turns": 8})
        self.assertEqual((record.step.last.turns.value, self.used(record)), (8, 8))

    def test_a_continuation_gets_every_turn_the_first_call_left(self):
        # 40 of the step's 80 turns are used: the next call is a whole one. Charging the 41 reported made it 39.
        state, record = self.developed({"max_turns": True, "turns": 41, "responses": [f"msg_{n}" for n in range(40)]}, {})
        self.assertEqual(state["last_error"]["kind"], "tests_disabled")
        limits = [call["argv"][call["argv"].index("--max-turns") + 1] for call in self.cli.calls]
        self.assertEqual((limits, record.step.attempts[0].turns.value), (["40", "40"], 40))


if __name__ == "__main__":
    unittest.main()
