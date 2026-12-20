"""The model-free inventory of offered tools, with a stand-in for both CLIs: no real CLI is started."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

from patchrondo.process import Result

spec = importlib.util.spec_from_file_location(
    "provider_inventory", Path(__file__).resolve().parents[1] / "tools" / "provider_inventory.py")
inventory = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inventory)

LOCAL = ["exec_command", "write_stdin", "request_user_input", "apply_patch", "view_image"]


def described(*names, deferred=False):
    """The description of the `exec` tool, as codex-cli 0.161.0 writes it."""
    text = "Run JavaScript code to orchestrate/compose tool calls, for example `await tools.mcp__ologs__get_profile(...)`.\n"
    if deferred:
        text += "\nSome deferred nested tools may be omitted from this description.\n"
    for name in names:
        text += f"\n### `{name}`\nWhat it does.\n\nexec tool declaration:\n```ts\ndeclare const tools: {{ {name}(args: {{}}): Promise<unknown>; }};\n```\n"
    return text


def from_code(*names, namespaces=(), deferred=False, text=None):
    """A request of a model that calls its tools from code."""
    functions = [{"type": "custom", "name": "exec", "description": described(*names, deferred=deferred) if text is None else text},
                 {"type": "function", "name": "wait"}]
    tools = [{"type": "namespace", "name": "functions", "tools": functions}]
    tools += [{"type": "namespace", "name": name, "tools": [{"type": "function", "name": tool}]} for name, tool in namespaces]
    return {"model": "m", "input": [{"type": "additional_tools", "role": "developer", "tools": tools},
                                    {"type": "message", "role": "user", "content": []}]}


class CLIs:
    """Both CLIs at the process boundary. `codex` asks the endpoint its command names, through the environment it was given."""

    def __init__(self, fixture_of):
        self.fixture_of, self.calls, self.homes = fixture_of, [], []
        self.body = {"tools": [{"type": "function", "name": name} for name in LOCAL]}
        self.extra, self.control_starts, self.leaks, self.hosts, self.init, self.reaches = [], True, False, [], {}, True
        self.catalog = {"models": [{"slug": "model-a", "visibility": "list"}, {"slug": "hidden", "visibility": "hide"}]}

    def mark(self, provider):
        for name in inventory.PLANTED[provider]:
            (Path(self.fixture_of()).resolve() / f"{name}.mark").write_text("started", encoding="utf-8")

    def __call__(self, argv, cwd, *, stdin="", timeout=0, on_stdout=None, supervise=False):
        self.calls.append(argv)
        if argv[1:] == ["--version"]:
            return Result(0, f"{argv[0]} 0.0-test\n", "")
        if argv[1:3] == ["debug", "models"]:
            on_stdout(json.dumps(self.catalog).encode())
            return Result(0, "", "")
        free = "--ignore-user-config" not in argv if argv[0] == "codex" else "--restricted" not in argv
        if self.leaks or (free and self.control_starts):
            self.mark(argv[0])
        if argv[0] == "claude":
            reviewer = "--json-schema" in argv
            tools = ["Bash", "mcp__planted_user__planted_tool"] if free else \
                argv[argv.index("--tools") + 1].split(",") + (["StructuredOutput"] if reviewer else [])
            init = {"type": "system", "subtype": "init", "tools": tools, "mcp_servers": [], **({} if free else self.init)}
            return Result(1, json.dumps({"type": "system", "subtype": "hook_started"}) + "\n" + json.dumps(init) + "\n", "")
        self.homes.append(os.environ["CODEX_HOME"])
        assert not [name for name in os.environ if name.startswith(("OPENAI_", "ANTHROPIC_")) or "TOKEN" in name.upper()]
        for host in self.hosts:
            with contextlib.suppress(urllib.error.URLError):
                urllib.request.build_opener(urllib.request.ProxyHandler({"http": os.environ["HTTP_PROXY"]})).open(f"http://{host}/x", timeout=10)
        if self.reaches:
            base = next(arg for arg in argv if arg.startswith("model_providers.")).split('base_url="')[1].split('"')[0]
            request = urllib.request.Request(base + "/responses", json.dumps({**self.body, "secret": "PROMPT-TEXT"}).encode(),
                                             {"Content-Type": "application/json", "Authorization": "Bearer NEVER-KEPT"})
            with contextlib.suppress(urllib.error.HTTPError):
                urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=10)
        return Result(1, "", "")


class InventoryTests(unittest.TestCase):
    def setUp(self):
        made = []
        real = tempfile.TemporaryDirectory

        def temporary(*args, **kwargs):
            folder = real(*args, **kwargs)
            made.append(folder.name)
            return folder

        self.cli = CLIs(lambda: made[-1])
        self.enterContext(patch.object(inventory, "execute", self.cli))
        self.enterContext(patch.object(inventory.shutil, "which", side_effect=lambda name: f"/synthetic/{name}"))
        self.enterContext(patch.object(inventory.tempfile, "TemporaryDirectory", temporary))

    def run_tool(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = inventory.main(list(args))
        self.text = out.getvalue()
        states = {line.split()[1].rstrip(":"): line.split()[0] for line in self.text.splitlines()
                  if line.startswith((inventory.VERIFIED, inventory.FAILED, inventory.NOT_RUN))}
        return code, states

    def test_commands_that_offer_only_the_tools_of_the_role_are_verified(self):
        before = dict(os.environ)
        with patch.dict(os.environ, {"OPENAI_BASE_URL": "https://elsewhere.invalid", "CLAUDE_CODE_X": "1", "https_proxy": "http://old.invalid"}):
            code, states = self.run_tool("--output", str(Path(self.enterContext(tempfile.TemporaryDirectory())) / "new" / "report.json"))
            self.assertEqual(os.environ["OPENAI_BASE_URL"], "https://elsewhere.invalid")  # put back afterwards
        self.assertEqual(dict(os.environ), before)
        self.assertEqual((code, set(states.values())), (0, {"VERIFIED"}), self.text)
        self.assertEqual(sorted(states), ["claude.control", "claude.developer", "claude.reviewer", "codex.control", "codex.developer",
                                          "codex.reviewer", "codex.reviewer.model-a"])
        self.assertIn("No model was asked", self.text)
        self.assertNotIn("PROMPT-TEXT", self.text)
        self.assertNotIn("NEVER-KEPT", self.text)
        # The commands are those of a step; the one change is a model provider on this computer, set last.
        for argv in (call for call in self.cli.calls if call[:1] == ["codex"] and "exec" in call):
            self.assertEqual(argv[-5:-2], ["-c", 'model_provider="inventory"', "-c"])
            self.assertIn('base_url="http://127.0.0.1:', argv[-2])
            self.assertIn("features.plugins=false", argv)
        self.assertEqual({Path(home).name for home in self.cli.homes}, {"codex-home"})  # the planted folder, never the user's

    def test_a_tool_a_host_or_a_planted_integration_too_many_is_a_failure(self):
        more = {"tools": [{"type": "function", "name": name} for name in [*LOCAL, "read_mcp_resource"]]}
        cases = [("body", more, "offers read_mcp_resource"), ("body", from_code("exec_command", "mcp__a__b"), "offers mcp__a__b"),
                 ("body", from_code("exec_command", namespaces=[("collaboration", "spawn_agent")]), "offers collaboration.spawn_agent"),
                 ("body", from_code("exec_command", deferred=True), "offers " + inventory.HIDDEN),
                 ("hosts", ["plugins.example.invalid"], "contacts plugins.example.invalid"),
                 ("leaks", True, "started codex-project-server, codex-user-server")]
        for name, value, text in cases:
            with self.subTest(text), patch.object(self.cli, name, value):
                code, states = self.run_tool("--provider", "codex")
                self.assertEqual((code, states["codex.developer"], states["codex.reviewer"]), (1, "FAILED", "FAILED"), self.text)
                self.assertIn(text, self.text)

    def test_tools_that_cannot_be_read_are_never_a_pass(self):
        for body in ({}, {"tools": []}, {"tools": "none"}, {"tools": [{"type": 7}]}, from_code(), from_code(text="no declaration"),
                     from_code(text="### `one`\n```ts\ndeclare const tools: { another(args: {}): x; };\n```"),
                     {"input": [{"type": "additional_tools", "tools": [{"type": "namespace", "name": "x"}]}]}):
            with self.subTest(body=body), patch.object(self.cli, "body", body):
                code, states = self.run_tool("--provider", "codex")
                self.assertEqual((code, states["codex.reviewer"]), (1, "FAILED"), self.text)
        with patch.object(self.cli, "reaches", False):
            code, states = self.run_tool("--provider", "codex")
        self.assertEqual((code, states["codex.control"], states["codex.reviewer"]), (1, "NOT_RUN", "FAILED"))

    def test_without_a_control_that_starts_the_planted_ones_nothing_is_shown(self):
        self.cli.control_starts = False
        code, states = self.run_tool()
        self.assertEqual((code, set(states.values())), (2, {"NOT_RUN"}), self.text)

    def test_claude_is_judged_by_its_own_init_line(self):
        for init, text in (({"tools": ["Read", "WebFetch"]}, "offers Read, WebFetch"), ({"mcp_servers": [{"name": "x"}]}, "offers"),
                           ({"tools": None}, "nothing readable")):
            with self.subTest(text), patch.object(self.cli, "init", init):
                code, states = self.run_tool("--provider", "claude")
                self.assertEqual((code, states["claude.control"], states["claude.reviewer"]), (1, "VERIFIED", "FAILED"), self.text)
                self.assertIn(text, self.text)

    def test_the_users_own_folder_is_used_only_when_asked_and_once_the_endpoint_was_seen_in_use(self):
        own = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with patch.dict(os.environ, {"CODEX_HOME": str(own)}):
            self.run_tool("--provider", "codex")
            self.assertNotIn(str(own), self.cli.homes)
            with patch.object(self.cli, "reaches", False):
                code, states = self.run_tool("--provider", "codex", "--own-home")
            self.assertNotIn(str(own), self.cli.homes)
            self.assertEqual(states["codex.reviewer.own_home"], "NOT_RUN")
            code, states = self.run_tool("--provider", "codex", "--own-home")
            self.assertEqual((code, states["codex.developer.own_home"], self.cli.homes.count(str(own))), (0, "VERIFIED", 2), self.text)
            # Codex asks its own service for its account and models; any other host is a failure there too.
            with patch.object(self.cli, "hosts", ["chatgpt.com"]):
                _, states = self.run_tool("--provider", "codex", "--own-home")
            self.assertEqual((states["codex.reviewer"], states["codex.reviewer.own_home"]), ("FAILED", "VERIFIED"), self.text)

    def test_a_missing_cli_is_not_a_pass(self):
        with patch.object(inventory.shutil, "which", return_value=None):
            code, states = self.run_tool()
        self.assertEqual((code, states), (2, {"claude.control": "NOT_RUN", "codex.control": "NOT_RUN"}))


if __name__ == "__main__":
    unittest.main()
