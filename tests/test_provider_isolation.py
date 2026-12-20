import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from patchrondo import agents, environment, process, providers, streams


class IsolationTests(unittest.TestCase):
    def test_supervised_cancellation_terminates_a_synthetic_emitter(self):
        stream = streams.open_stream("codex", "reviewer", Path.cwd(), lambda *args, **kwargs: None)
        event = json.dumps({"type": "item.started", "item": {"type": "mcp_tool_call", "server": "fixture"}})
        result = process.execute([sys.executable, "-c", "import sys,time; print(sys.argv[1], flush=True); time.sleep(90)",
                                  event], Path.cwd(), timeout=20, supervise=True, on_stdout=stream.feed,
                                 cancel=stream.capability_violation)
        stream.close()
        self.assertTrue(stream.capability_violation.is_set())
        self.assertFalse(result.timed_out)
        self.assertTrue(result.tree_ended)

    def test_personal_config_fixture_never_reaches_inventory_or_launch(self):
        # Fixtures contain names only. Reading this inventory models the original
        # CLI inheritance without loading integrations or executing a tool.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for provider in ("codex", "claude"):
                personal = root / f"{provider}-personal.json"
                project = root / f"{provider}-project.json"
                personal.write_text(json.dumps({"mcp_servers": ["unfamiliar-a", "unfamiliar-b"],
                                                "profile": "extended", "connectors": ["remote"]}))
                project.write_text(json.dumps({"plugins": ["adds-tools"], "hooks": ["sentinel"],
                                               "mcp_servers": ["project-integration"]}))
                before = [path.read_bytes() for path in (personal, project)]

                def fixture_launch(*args, **kwargs):
                    inventory = [json.loads(path.read_text()) for path in (personal, project)]
                    self.fail(f"Unrestricted launch received {len(inventory)} configuration sources")

                with patch.object(providers.OfficialCLI, "_step", fixture_launch):
                    for role in ("developer", "reviewer"):
                        with self.assertRaises(providers.AgentFailure) as caught:
                            providers.OfficialCLI().invoke(provider, role, "", root, root)
                        self.assertEqual(caught.exception.kind, providers.ISOLATION_KIND)
                self.assertEqual(before, [path.read_bytes() for path in (personal, project)])

    def test_real_adapter_refuses_before_constructing_any_step(self):
        cli = providers.OfficialCLI()
        with patch.object(cli, "_step", side_effect=AssertionError("reached launch")):
            for provider in ("claude", "codex"):
                for role in ("developer", "reviewer"):
                    with self.subTest(provider=provider, role=role), self.assertRaises(providers.AgentFailure) as caught:
                        cli.invoke(provider, role, "", Path.cwd(), Path.cwd())
                    self.assertEqual(caught.exception.kind, providers.ISOLATION_KIND)

    def test_legacy_settings_cannot_reintroduce_extensions(self):
        cases = [("codex", {"profile": "with-connectors"}),
                 ("codex", {"config_overrides": [{"key": "plugins.new.enabled", "value": True}]}),
                 ("claude", {"tools": ["Read", "Agent"]}),
                 ("claude", {"tools": ["Read", "mcp__new_tool"]}),
                 ("claude", {"extra_args": ["--plugin-dir", "unknown"]})]
        for provider, values in cases:
            with self.subTest(provider=provider, values=values), self.assertRaises(agents.CapabilityRefused):
                agents.command(provider, "developer", values, workspace=Path.cwd(), live=True)

    def test_live_preflight_refuses_before_cache_and_cli_probes(self):
        manager = environment.Manager(check_cli=lambda *_: self.fail("started CLI"))
        state = dict(developer="claude", reviewer="codex", worktree=str(Path.cwd()))
        for reviewer_only in (False, True):
            record = manager.check(Path.cwd(), state, live=True, previous={"status": "ready"},
                                   reviewer_only=reviewer_only)
            self.assertEqual(record["error_kind"], providers.ISOLATION_KIND)
            self.assertEqual(record["status"], "blocked")

    def init(self, **changes):
        line = {"type": "system", "subtype": "init", "tools": ["Glob", "Grep", "Read", "StructuredOutput"], "mcp_servers": [],
                "plugins": [{"name": "cc-plugin-agents-md", "path": "builtin", "source": "cc-plugin-agents-md@builtin"}]}
        return {key: value for key, value in {**line, **changes}.items() if value is not ...}

    def announced(self, role="reviewer", values=None, **changes):
        events = []
        stream = streams.open_stream("claude", role, Path.cwd(), lambda kind, **fields: events.append((kind, fields)),
                                     agents.granted_tools("claude", role, values or {}))
        stream.feed((json.dumps(self.init(**changes)) + "\n").encode())
        stream.close()
        return stream, events

    def test_claude_starts_only_with_the_tools_of_its_role(self):
        developer = ["Edit", "Glob", "Grep", "Read", "Write"]
        for role, values, changes in (("reviewer", {}, {}), ("reviewer", {}, {"tools": ["Read"], "plugins": ...}),
                                      ("developer", {}, {"tools": developer}),
                                      ("developer", {"tools": ["Read", "Bash"]}, {"tools": ["Bash", "Read"]})):
            with self.subTest(role=role, **changes):
                stream, events = self.announced(role, values, **changes)
                self.assertFalse(stream.capability_violation.is_set())
                self.assertEqual([fields["status"] for _, fields in events], ["session"])
        refused = [("reviewer", {"tools": developer}), ("developer", {"tools": [*developer, "Bash"]}),
                   ("developer", {"tools": [*developer, "StructuredOutput"]}), ("reviewer", {"tools": ["Read", "mcp__planted__tool"]}),
                   ("reviewer", {"mcp_servers": [{"name": "planted-server", "status": "failed"}]}),
                   ("reviewer", {"plugins": [{"name": "planted-plugin", "source": "planted-plugin@market"}]}),
                   ("reviewer", {"plugins": [{"name": "planted-plugin"}]}),
                   # What cannot be read is not what was given.
                   ("reviewer", {"tools": ...}), ("reviewer", {"mcp_servers": ...}), ("reviewer", {"tools": "Read"}),
                   ("reviewer", {"tools": ["Read", 7]}), ("reviewer", {"mcp_servers": None}), ("reviewer", {"plugins": "none"})]
        for role, changes in refused:
            with self.subTest(role=role, **changes):
                stream, events = self.announced(role, **changes)
                self.assertTrue(stream.capability_violation.is_set())
                self.assertEqual((stream.violation, [fields["code"] for _, fields in events]), ("offered", ["unauthorized_capability"]))
                self.assertNotIn("planted", json.dumps(events) + stream.transcript.text())

    def test_a_tool_the_role_was_not_given_is_refused_when_it_is_used(self):
        for role, name, refused in (("reviewer", "Write", True), ("reviewer", "Read", False), ("developer", "Bash", True),
                                    ("developer", "Edit", False), ("reviewer", "StructuredOutput", False)):
            with self.subTest(role=role, tool=name):
                stream = streams.open_stream("claude", role, Path.cwd(), lambda *_args, **_fields: None,
                                             agents.granted_tools("claude", role, {}))
                stream.feed((json.dumps({"type": "assistant", "message": {"id": "m", "content": [
                    {"type": "tool_use", "id": "t", "name": name, "input": {}}]}}) + "\n").encode())
                stream.close()
                self.assertEqual((stream.capability_violation.is_set(), stream.violation), (refused, "invoked" if refused else None))

    def test_a_step_that_starts_with_more_is_stopped_and_its_answer_is_not_used(self):
        answer = {"type": "result", "subtype": "success", "is_error": False, "result": "Done."}
        output = "".join(json.dumps(line) + "\n" for line in (self.init(tools=["Read", "Edit", "WebFetch"]), answer)).encode()

        def scripted(argv, cwd, *, on_stdout, cancel, **_options):
            on_stdout(output)
            self.assertTrue(cancel.is_set())
            return process.Result(0, "", "", tree_ended=True)

        with tempfile.TemporaryDirectory() as tmp, patch.object(providers, "execute", scripted):
            with self.assertRaises(providers.AgentFailure) as caught:
                providers.OfficialCLI().invoke("claude", "developer", "", Path(tmp), Path(tmp) / "run")
            self.assertEqual(caught.exception.kind, "unauthorized_capability")
            self.assertIn("did not start with only the tools of the developer", str(caught.exception))
            self.assertFalse((Path(tmp) / "run" / "developer.reply.md").exists())

    def test_every_codex_command_switches_off_what_reaches_past_the_task(self):
        off = [f"features.{name}=false" for name in agents.EXTERNAL_FEATURES]
        commands = [agents.command("codex", role, values, workspace=Path.cwd(), live=live) for live in (False, True)
                    for role in ("developer", "reviewer") for values in ({}, {"model": "m", "effort": "high"})]
        commands.append(agents.verification("codex", "m", None, folder=Path.cwd(), last_message=Path("out.txt")))
        for argv in commands:
            overrides = [argv[index + 1] for index, arg in enumerate(argv) if arg == "-c"]
            self.assertEqual([item for item in overrides if item.startswith("features.")], off)
            self.assertEqual([item for item in overrides if item.startswith(("web_search", "agents."))],
                             ["agents.enabled=false", 'web_search="disabled"'])
        # A saved override cannot put one back: the key is refused where it is saved and again where the command is built.
        for key in ("features.plugins", "features", "mcp_servers.x.command"):
            with self.subTest(key=key):
                pair = {"config_overrides": [{"key": key, "value": True}], agents.ACK: True}
                with self.assertRaises(ValueError):
                    agents.clean_block("codex", "developer", pair)
                with self.assertRaises(agents.CapabilityRefused):
                    agents.command("codex", "developer", pair, workspace=Path.cwd(), live=True)

    def test_commands_include_minimum_restrictions_with_default_and_frozen_settings(self):
        for role in ("developer", "reviewer"):
            for live in (False, True):
                for provider, flags in (("claude", {"--strict-mcp-config", "--restricted", "--safe-mode"}),
                                        ("codex", {"--ignore-user-config"})):
                    args = agents.command(provider, role, {}, workspace=Path.cwd(), live=live)
                    self.assertTrue(flags.issubset(args))
