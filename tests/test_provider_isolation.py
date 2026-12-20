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

    def test_commands_include_minimum_restrictions_with_default_and_frozen_settings(self):
        for role in ("developer", "reviewer"):
            for live in (False, True):
                for provider, flags in (("claude", {"--strict-mcp-config", "--restricted", "--safe-mode"}),
                                        ("codex", {"--ignore-user-config"})):
                    args = agents.command(provider, role, {}, workspace=Path.cwd(), live=live)
                    self.assertTrue(flags.issubset(args))
