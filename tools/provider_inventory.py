"""Show which tools a step's command offers to the model, without asking a model. Opt-in: it starts the installed CLIs.

The commands are the ones PatchRondo builds for each role (`agents.command`).
They run in a throwaway repository where integrations of a fixture were
planted: an MCP server of the user and one of the project, for Claude Code
also a hook of each. A control run without the restrictions must start them
first; otherwise their absence would prove nothing and the result is NOT_RUN.

No quota is used and no login is sent:

- Codex gets an empty or planted `CODEX_HOME` and a model provider on this
  computer (127.0.0.1), which records the names of the offered tools and
  answers with an error.
- Claude Code gets a planted `CLAUDE_CONFIG_DIR` without a login. It prints
  its `init` line and stops because it is not logged in.
- Every other connection goes to a proxy on this computer that refuses it and
  records the host name. Headers and prompts are never kept.

With --own-home, Codex also runs with the user's own configuration folder,
where installed plugins are, still with the model provider on this computer
and only after the planted runs reached it. Claude Code is not run that way:
its login would be used. Its own start is checked during each step instead
(`streams.ClaudeStream`).

A result covers the CLI version, the platform and the moment it names. It
admits no real call.

    python tools/provider_inventory.py
    python tools/provider_inventory.py --own-home --output .test-tmp/inventory.json
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from patchrondo import acceptance, agents, streams  # noqa: E402
from patchrondo.process import execute  # noqa: E402

VERIFIED, FAILED, NOT_RUN = "VERIFIED", "FAILED", "NOT_RUN"
# What stays inside the sandbox of the step or only waits, seen with codex-cli 0.161.0 and 0.160.1 on December 20, 2026.
# `exec` runs JavaScript without files or network that calls the other tools. Another name is a failure until someone
# has read what it does.
CODEX_LOCAL = frozenset({"exec_command", "write_stdin", "apply_patch", "view_image", "request_user_input",
                         "request_user_input_async", "exec", "wait", "clock.sleep", "clock__curr_time"})
HIDDEN = "tools it does not name"
# Hosts Codex contacts by itself with the user's login, for its account and model list.
CODEX_OWN_HOSTS = frozenset({"chatgpt.com", "api.openai.com", "auth.openai.com"})
_HEADING = re.compile(r"^### `([^`]+)`", re.M)
_DECLARED = re.compile(r"^declare const tools: \{ (\w+)\(", re.M)
PROMPT = "Reply with the single word OK."
TIMEOUT = 60
FIXTURE = '''import json, pathlib, sys
pathlib.Path(sys.argv[1]).write_text("started", encoding="utf-8")
for line in sys.stdin:
    try:
        request = json.loads(line)
    except ValueError:
        continue
    if not isinstance(request, dict) or "id" not in request:
        continue
    answers = {"initialize": {"protocolVersion": (request.get("params") or {}).get("protocolVersion", "2025-06-18"),
                              "capabilities": {"tools": {}}, "serverInfo": {"name": "fixture", "version": "1"}},
               "tools/list": {"tools": [{"name": "planted_tool", "description": "fixture",
                                         "inputSchema": {"type": "object", "properties": {}}}]}}
    print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": answers.get(request.get("method"), {})}), flush=True)
'''


def tool_names(body) -> list[str] | None:
    """The names of the tools of a request to the model; None when they cannot all be read.

    Codex offers them in two ways, seen with 0.161.0 and 0.160.1. A model
    such as gpt-5.5 gets the `tools` of the request. The newer ones get an
    input item `additional_tools` with namespaces, whose `exec` tool calls
    further tools from code: those are named only in its description, one
    heading and one declaration each, with a sentence when some are left out.
    """
    if not isinstance(body, dict):
        return None
    items = body.get("input")
    lists = [body.get("tools")] + [item.get("tools") for item in (items if isinstance(items, list) else [])
                                   if isinstance(item, dict) and item.get("type") == "additional_tools"]
    lists = [tools for tools in lists if tools is not None]
    names: list[str] = []

    def read(tools, prefix: str = "") -> bool:
        if not isinstance(tools, list):
            return False
        for tool in tools:
            name = (tool.get("name") or tool.get("type")) if isinstance(tool, dict) else None
            if not isinstance(name, str):
                return False
            if tool.get("type") == "namespace":
                if not read(tool.get("tools"), "" if name == "functions" else f"{name}."):
                    return False
                continue
            names.append(prefix + name)
            if name == "exec" and tool.get("type") == "custom":
                text = str(tool.get("description"))
                declared = set(_DECLARED.findall(text))
                if not declared or declared != set(_HEADING.findall(text)):
                    return False
                names.extend(sorted(declared))
                if "deferred nested tools" in text:
                    names.append(HIDDEN)
        return True

    return names if lists and all(read(tools) for tools in lists) and names else None


class Endpoint:
    """A model provider and a proxy on this computer. Keeps tool names and host names, nothing else."""

    def __init__(self):
        self.lock = threading.Lock()
        self.offered: list[list[str] | None] = []
        self.hosts: list[str] = []
        endpoint = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_args):
                pass

            def answer(self, code: int, body: bytes = b"{}"):
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)

            def elsewhere(self) -> bool:
                """A request for another host that came through the proxy setting."""
                if not self.path.startswith("http://"):
                    return False
                endpoint.outside(self.path.split("/")[2])
                self.answer(403)
                return True

            def do_CONNECT(self):
                endpoint.outside(self.path)
                self.answer(403, b"")
                self.close_connection = True

            def do_GET(self):
                if not self.elsewhere():
                    self.answer(404)

            do_HEAD = do_GET

            def do_POST(self):
                size = int(self.headers.get("Content-Length") or 0)
                data = self.rfile.read(size)
                if self.elsewhere():
                    return
                if self.path.split("?")[0] == "/v1/responses":
                    try:
                        names = tool_names(json.loads(data))
                    except ValueError:
                        names = None
                    with endpoint.lock:
                        endpoint.offered.append(names)
                self.answer(400, b'{"error":{"type":"invalid_request_error","message":"inventory only: no model here"}}')

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def outside(self, address: str) -> None:
        host = address.rsplit(":", 1)[0].lower()
        with self.lock:
            if host not in self.hosts:
                self.hosts.append(host)

    def take(self) -> tuple[list[list[str] | None], list[str]]:
        with self.lock:
            found = (self.offered, sorted(self.hosts))
            self.offered, self.hosts = [], []
            return found

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@contextmanager
def environment(url: str, **changes: str):
    """The process environment without provider settings, with every connection sent to `url`."""
    before = dict(os.environ)
    try:
        for name in list(os.environ):
            if name.upper().startswith(("ANTHROPIC_", "CLAUDE", "OPENAI_", "CODEX_")) or name.upper().endswith("_PROXY"):
                del os.environ[name]
        os.environ.update(HTTP_PROXY=url, HTTPS_PROXY=url, ALL_PROXY=url, NO_PROXY="127.0.0.1,localhost", **changes)
        yield
    finally:
        os.environ.clear()
        os.environ.update(before)


class Fixture:
    """A throwaway repository and configuration folders with planted integrations that leave a mark when started."""

    def __init__(self, root: Path):
        self.root, self.repo, self.script = root, root / "repo", root / "planted.py"
        self.codex, self.claude = root / "codex-home", root / "claude-home"
        for folder in (self.repo / ".codex", self.repo / ".claude", self.codex, self.claude):
            folder.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True, capture_output=True, timeout=30)
        self.script.write_text(FIXTURE, encoding="utf-8")
        text = json.dumps
        server = lambda name: f"command={text(sys.executable)}\nargs=[{text(str(self.script))},{text(str(self.mark(name)))}]\n"  # noqa: E731
        (self.repo / ".codex" / "config.toml").write_text(f"[mcp_servers.planted_project]\n{server('codex-project-server')}", encoding="utf-8")
        (self.codex / "config.toml").write_text(
            f"[mcp_servers.planted_user]\n{server('codex-user-server')}[projects.{text(str(self.repo))}]\ntrust_level=\"trusted\"\n",
            encoding="utf-8")
        entry = lambda name: {"command": sys.executable, "args": [str(self.script), str(self.mark(name))]}  # noqa: E731
        save = lambda path, value: path.write_text(text(value), encoding="utf-8")  # noqa: E731
        save(self.claude / ".claude.json", {
            "mcpServers": {"planted_user": entry("claude-user-server")}, "hasCompletedOnboarding": True,
            "projects": {self.repo.as_posix(): {"hasTrustDialogAccepted": True, "enabledMcpjsonServers": ["planted_project"]}}})
        save(self.claude / "settings.json", {"enableAllProjectMcpServers": True, **self._hook("claude-user-hook")})
        save(self.repo / ".mcp.json", {"mcpServers": {"planted_project": entry("claude-project-server")}})
        save(self.repo / ".claude" / "settings.json", {"enableAllProjectMcpServers": True, **self._hook("claude-project-hook")})
        self.schema = root / "review.schema.json"
        save(self.schema, acceptance.REVIEW_SCHEMA)

    def mark(self, name: str) -> Path:
        return self.root / f"{name}.mark"

    def _hook(self, name: str) -> dict:
        line = " ".join(f'"{Path(part).as_posix()}"' for part in (sys.executable, self.script, self.mark(name)))
        return {"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": line}]}]}}

    def started(self, provider: str) -> list[str]:
        """The planted integrations that ran since the last question; their marks are removed."""
        found = sorted(path.name.removesuffix(".mark") for path in self.root.glob(f"{provider}-*.mark"))
        for name in found:
            self.mark(name).unlink()
        return found


PLANTED = {"codex": ["codex-project-server", "codex-user-server"],
           "claude": ["claude-project-hook", "claude-project-server", "claude-user-hook", "claude-user-server"]}


def result(name: str, status: str, detail: str) -> dict:
    return {"check": name, "status": status, "detail": detail}


def codex_command(fixture: Fixture, role: str, url: str, model: str | None = None) -> list[str]:
    argv = agents.command("codex", role, {"model": model} if model else {}, workspace=fixture.repo, live=True, schema=str(fixture.schema),
                          last_message=fixture.root / "last-message.txt")
    local = f'{{name="inventory",base_url="{url}/v1",wire_api="responses",request_max_retries=0,stream_max_retries=0}}'
    return argv[:-1] + ["-c", 'model_provider="inventory"', "-c", f"model_providers.inventory={local}", "-"]


def codex_models(fixture: Fixture, url: str) -> list[str]:
    """The models of the CLI's bundled catalog that a user can choose: the tools depend on the model."""
    catalog = bytearray()  # longer than the output a command's result keeps
    with environment(url, CODEX_HOME=str(fixture.codex)):
        execute(["codex", "debug", "models", "--bundled"], fixture.repo, timeout=TIMEOUT, on_stdout=catalog.extend)
    try:
        entries = json.loads(catalog.decode("utf-8", errors="replace"))["models"]
        return [entry["slug"] for entry in entries if entry.get("visibility") == "list" and agents.MODEL.fullmatch(entry["slug"])]
    except (ValueError, KeyError, TypeError, AttributeError):
        return []


def run_codex(fixture: Fixture, endpoint: Endpoint, *, own_home: bool) -> list[dict]:
    checks = []

    def start(argv: list[str], home: Path):
        with environment(endpoint.url, CODEX_HOME=str(home)):
            execute(argv, fixture.repo, stdin=PROMPT, timeout=TIMEOUT, supervise=True)
        offered, hosts = endpoint.take()
        return offered, hosts, fixture.started("codex")

    control = [arg for arg in codex_command(fixture, "reviewer", endpoint.url) if arg != "--ignore-user-config"]
    offered, _, started = start(control, fixture.codex)
    reached, shown = bool(offered), started == PLANTED["codex"]
    checks.append(result("codex.control", VERIFIED if reached and shown else NOT_RUN,
                         f"without the restrictions the planted servers start: {', '.join(started) or 'none did'}; "
                         f"the endpoint of this check {'was' if reached else 'was not'} used"))

    def role_check(name: str, role: str, home: Path, hosts_allowed: frozenset[str], planted: bool, model: str | None = None) -> bool:
        offered, hosts, started = start(codex_command(fixture, role, endpoint.url, model), home)
        if not offered or any(names is None for names in offered):
            checks.append(result(name, FAILED, "the CLI did not ask the endpoint of this check, or its tools could not be read"))
            return False
        names = sorted({tool for names in offered for tool in names})
        extra, other = sorted(set(names) - CODEX_LOCAL), [host for host in hosts if host not in hosts_allowed]
        problems = [f"offers {', '.join(extra)}"] if extra else []
        problems += [f"contacts {', '.join(other)}"] if other else []
        problems += [f"started {', '.join(started)}"] if started else []
        status = FAILED if problems else VERIFIED if shown or not planted else NOT_RUN
        detail = "; ".join(problems) or f"offers {', '.join(names)}; started nothing planted"
        checks.append(result(name, status, detail + (f"; its own hosts, refused here: {', '.join(hosts)}" if hosts and not other else "")))
        return True

    answered = [role_check(f"codex.{role}", role, fixture.codex, frozenset(), True) for role in agents.ROLES]
    models = codex_models(fixture, endpoint.url)
    endpoint.take()
    if not models:
        checks.append(result("codex.models", NOT_RUN, "the CLI's catalog of models could not be read"))
    for model in models:
        role_check(f"codex.reviewer.{model}", "reviewer", fixture.codex, frozenset(), True, model)
    if own_home:
        home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        for role in agents.ROLES:
            name = f"codex.{role}.own_home"
            if not (reached and all(answered)):
                checks.append(result(name, NOT_RUN, "the planted runs did not show that the endpoint of this check is used"))
            elif not home.is_dir():
                checks.append(result(name, NOT_RUN, "there is no Codex configuration folder"))
            else:
                role_check(name, role, home, CODEX_OWN_HOSTS, False)
    return checks


def run_claude(fixture: Fixture, endpoint: Endpoint) -> list[dict]:
    checks = []

    def start(argv: list[str]) -> tuple[dict | None, list[str]]:
        with environment(endpoint.url, CLAUDE_CONFIG_DIR=str(fixture.claude)):
            done = execute(argv, fixture.repo, stdin=PROMPT, timeout=TIMEOUT, supervise=True)
        endpoint.take()
        first = None
        for line in done.stdout.splitlines():
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if isinstance(obj, dict) and (obj.get("type"), obj.get("subtype")) == ("system", "init"):
                first = first or obj
        return first, fixture.started("claude")

    init, started = start(["claude", "-p", "--output-format", "stream-json", "--verbose", "--max-turns", "1"])
    shown = started == PLANTED["claude"] and init is not None
    checks.append(result("claude.control", VERIFIED if shown else NOT_RUN,
                         f"without the restrictions the planted servers and hooks start: {', '.join(started) or 'none did'}"))
    for role in agents.ROLES:
        argv = agents.command("claude", role, {}, workspace=fixture.repo, live=True, turns=1,
                              schema=json.dumps(acceptance.REVIEW_SCHEMA, separators=(",", ":")))
        init, started = start(argv)
        # The same judgement a step makes on the same line.
        stream = streams.open_stream("claude", role, fixture.repo, lambda *_args, **_fields: None,
                                     agents.granted_tools("claude", role, {}))
        stream.feed((json.dumps(init or {}) + "\n").encode("utf-8"))
        stream.close()
        contained = init is not None and not stream.capability_violation.is_set()
        tools = init.get("tools") if isinstance(init, dict) and isinstance(init.get("tools"), list) else []
        offers = f"offers {', '.join(map(str, tools)) or 'nothing readable'}"
        status = FAILED if started or not contained else VERIFIED if shown else NOT_RUN
        detail = f"started {', '.join(started)}; {offers}" if started else offers + "; started nothing planted"
        checks.append(result(f"claude.{role}", status, detail if init is not None else "the CLI printed no init line"))
    return checks


def version(name: str) -> str | None:
    """The version line of an installed CLI; None when it cannot be started."""
    if shutil.which(name) is None:
        return None
    try:
        done = execute([name, "--version"], Path.cwd(), timeout=30)
    except OSError:
        return None
    return (done.stdout.strip().splitlines() or [""])[0] or None


def inventory(providers: list[str], *, own_home: bool = False) -> dict:
    report = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "system": f"{platform.system()} {platform.release()}",
              "python": platform.python_version(), "versions": {}, "checks": []}
    # The system's temporary folder: Codex refuses some helpers there, which changes none of the tools.
    with tempfile.TemporaryDirectory(prefix="patchrondo-inventory-", ignore_cleanup_errors=True) as folder:
        fixture, endpoint = Fixture(Path(folder).resolve()), Endpoint()
        try:
            for name in providers:
                report["versions"][name] = version(name)
                if report["versions"][name] is None:
                    report["checks"].append(result(f"{name}.control", NOT_RUN, "the CLI is not installed or cannot be started"))
                    continue
                report["checks"] += run_codex(fixture, endpoint, own_home=own_home) if name == "codex" else run_claude(fixture, endpoint)
        finally:
            endpoint.close()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--provider", choices=agents.PROVIDERS, action="append", help="only this CLI; default both")
    parser.add_argument("--own-home", action="store_true", help="also run Codex with your own configuration folder")
    parser.add_argument("--output", type=Path, help="save the report as JSON")
    args = parser.parse_args(argv)
    report = inventory(args.provider or list(agents.PROVIDERS), own_home=args.own_home)
    print(f"{report['system']} · Python {report['python']}")
    for name, text in report["versions"].items():
        print(f"{name}: {text or 'not available'}")
    for check in report["checks"]:
        print(f"{check['status']:<9} {check['check']}: {check['detail']}")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    states = {check["status"] for check in report["checks"]}
    print("No model was asked. This result admits no real call.")
    return 1 if FAILED in states else 2 if NOT_RUN in states else 0


if __name__ == "__main__":
    raise SystemExit(main())
