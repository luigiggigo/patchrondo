"""Browser end-to-end checks of the local interface. Scripted providers only.

Starts the real server in this process, drives it with a headless Chrome or
Edge, and checks the pages against the files on disk. Runs started from the
interface are real `patchrondo run` processes; their provider commands can only
reach a synthetic executable, and the driver refuses to start a run while a real
`claude` or `codex` is reachable from it. Nothing here uses plan quota.

Scenarios: first run and setup wizard; run with live updates; duplicate starts;
interface closed and reopened during a run; reconnection; quota recovery states;
two independent projects; a PatchRondo 0.1 home opened in place; responsive
layout, keyboard and accessibility basics; large logs and many tasks; live
activity of the agents while they run, across a disconnection and a reload;
starting a task with one description and one press, the test consent and a
guided repair of a preparation problem; choosing the model and the options of
each role on the Agents page and starting a task that really runs with them;
the criteria of a task from the preflight of the form to its evidence: a task
whose code is approved waits instead of going back to the developer, and the
user's decisions and checks complete it without another agent call; Stop
pressed on the page ends a real run's agent and everything it started.

    python tools/ui_e2e.py
    python tools/ui_e2e.py --only wizard --screenshots .test-tmp/shots

Needs a local Chromium-based browser (set PATCHRONDO_BROWSER to choose one).
Without one the check is skipped with exit status 0 and says so.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src"
sys.path.insert(0, str(SOURCE))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import browser  # noqa: E402
from patchrondo import activity, bundle, doctor, environment, history, picker, procinfo, runfiles  # noqa: E402
from patchrondo.commands import join_command  # noqa: E402
from patchrondo.core import config, create_task, initialize  # noqa: E402
from patchrondo.process import Result as browser_result  # noqa: E402
from patchrondo.storage import read_json, save_json  # noqa: E402
from patchrondo.ui import DashboardServer  # noqa: E402

SCENARIOS = ("wizard", "run", "live", "restart", "reconnect", "recovery", "projects", "legacy", "quality", "start", "agents", "criteria",
             "verification", "execution", "stop")
TEST_CODE = "from pathlib import Path; assert Path('feature.txt').read_text() == 'good'"

# Receives the provider name explicitly; it never searches PATH. Asked to stream, it prints its
# activity line by line while it "works", as the real CLIs do; otherwise one result at the end.
SYNTHETIC_CLI = r'''import json, pathlib, re, sys, time
root = pathlib.Path(__file__).parent
control = json.loads((root / "control.json").read_text(encoding="utf-8"))
provider, args = sys.argv[1], sys.argv[2:]
prompt = sys.stdin.read()
reviewer = ("--json-schema" in args) if provider == "claude" else ("--output-schema" in args)
role = "reviewer" if reviewer else "developer"
live = ("stream-json" in args) if provider == "claude" else ("--json" in args)
with (root / "calls.jsonl").open("a", encoding="utf-8") as stream:
    stream.write(json.dumps({"provider": provider, "role": role, "live": live, "cwd": str(pathlib.Path.cwd()), "args": args}) + "\n")
if live and control.get("stream") is False:
    # A CLI version without streaming output: it stops at its arguments, before any work.
    sys.stderr.write("error: unknown option '--verbose'\n" if provider == "claude" else "error: unexpected argument '--json' found\n")
    sys.exit(2)

def say(obj):
    if live:
        sys.stdout.write(json.dumps(obj) + "\n")
        sys.stdout.flush()

def message(text, item):
    with (root / "emitted.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"role": role, "text": text, "at": time.time()}) + "\n")
    if provider == "claude":
        say({"type": "assistant", "message": {"content": [{"type": "thinking", "thinking": "PRIVATE-REASONING step by step"},
                                                          {"type": "text", "text": text}]}})
    else:
        say({"type": "item.completed", "item": {"id": f"r{item}", "type": "reasoning", "text": "PRIVATE-REASONING summary"}})
        say({"type": "item.completed", "item": {"id": f"m{item}", "type": "agent_message", "text": text}})

seconds = control.get("review_seconds" if reviewer else "develop_seconds", 0)
count = max(1, control.get("messages", 3))
if control.get("family") and not reviewer:
    # A developer with a child that has a heartbeat grandchild, all working until the call ends (the `stop` scenario).
    import subprocess
    subprocess.Popen([sys.executable, str(root / "family.py"), "parent", str(root / "tree")])
if live:
    say({"type": "system", "subtype": "init", "model": "synthetic", "tools": args[args.index("--tools") + 1].split(","),
         "mcp_servers": []} if provider == "claude" else {"type": "thread.started", "thread_id": "synthetic"})
    for number in range(count):
        text = "Verdict: APPROVED" if reviewer and number == 0 else f"{role} step {number + 1} of {count}"
        if number % 5 == 1:
            text += "\nA second line with <img src=x onerror=alert(1)> and <b>markup</b> that must stay text."
        message(text, number)
        time.sleep(seconds / count)
else:
    time.sleep(seconds)
if control.get("mode") == "quota" and reviewer:
    limit = "Rate limit exceeded. Retry after 3600 seconds."
    if live and provider == "claude":
        say({"type": "result", "subtype": "success", "is_error": True, "result": limit})
    elif live:
        say({"type": "error", "message": limit})
        say({"type": "turn.failed", "error": {"message": limit}})
    else:
        print(limit, file=sys.stderr)
    sys.exit(1)
if reviewer:
    # As the review schema asks: an outcome for each criterion the prompt lists. A scenario may set the verdict, outcomes and issues.
    chosen = control.get("outcomes") or {}
    payload = {"verdict": control.get("verdict") or "APPROVED", "summary": "Synthetic review: the change matches the task.",
               "issues": control.get("issues") or [], "criteria": [{"id": name, "outcome": chosen.get(name, "SATISFIED"), "note": ""}
                                          for name in dict.fromkeys(re.findall(r'"id": "(AC-\d{2,4})"', prompt))]}
    text = json.dumps(payload)
elif "ROLE: TEST AUTHOR" in prompt:
    # Asked for tests: one test file, and a proposal that ends the answer as the prompt asks.
    pathlib.Path("test_feature.py").write_text("import unittest\nfrom pathlib import Path\n\n\nclass Feature(unittest.TestCase):\n"
                                               "    def test_good(self):\n        self.assertEqual(Path('feature.txt').read_text(), 'good')\n",
                                               encoding="utf-8")
    text = "## Tests\n\nAdded `test_feature.py`.\n\n" + json.dumps({"commands": [control.get("test_command", "python -B -m unittest")],
                                                                    "notes": "Checks that feature.txt holds good."})
else:
    target = str(pathlib.Path.cwd() / "feature.txt")
    if provider == "claude":
        say({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "toolu_1", "name": "Write",
                                                          "input": {"file_path": target, "content": "good"}}]}})
    pathlib.Path("feature.txt").write_text("good", encoding="utf-8")
    if provider == "claude":
        say({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "File created"}]}})
    else:
        say({"type": "item.completed", "item": {"id": "f1", "type": "file_change", "status": "completed",
                                                "changes": [{"path": target, "kind": "add"}]}})
    text = "## Changes\n\n- Created `feature.txt`\n\n## Suggested tests\n\n- Check its content"
if provider == "claude":
    final = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 2, "duration_ms": int(seconds * 1000)}
    final.update({"structured_output": payload, "result": ""} if reviewer else {"result": text})
    print(json.dumps(final), flush=True)
else:
    say({"type": "item.completed", "item": {"id": "final", "type": "agent_message", "text": text}})
    say({"type": "turn.completed", "usage": {"input_tokens": 10, "cached_input_tokens": 0, "output_tokens": 5, "reasoning_output_tokens": 0}})
    pathlib.Path(args[args.index("--output-last-message") + 1]).write_text(text, encoding="utf-8")
'''

# The real CLI entry point with provider commands routed to the synthetic executable only.
RUNNER = r'''
import os, shutil, sys
from pathlib import Path
from unittest.mock import patch
fixture, source = Path(sys.argv[1]), sys.argv[2]
sys.path.insert(0, source)
from patchrondo.cli import main
from patchrondo.process import execute
def synthetic(argv, cwd, **kwargs):
    if argv[0] not in {"claude", "codex"}:
        raise ValueError("Unexpected provider command")
    return execute([sys.executable, str(fixture / "synthetic.py"), *argv], cwd, **kwargs)
free = os.pathsep.join(d for d in os.environ.get("PATH", "").split(os.pathsep)
                       if d and not any(shutil.which(n, path=d) for n in ("claude", "codex")))
with patch.dict(os.environ, {"PATH": free}), patch("patchrondo.providers.execute", side_effect=synthetic):
    if any(shutil.which(n) for n in ("claude", "codex")):
        raise RuntimeError("A real provider CLI is still on PATH; refusing the synthetic run")
    raise SystemExit(main(sys.argv[3:]))
'''

# Process trees: every heartbeat writes a file every 50 ms and its PID to `beat.pid`, so a stopped tree is one whose
# heartbeat stops and the scenario can end whatever is left.
FAMILY = r'''import os, pathlib, subprocess, sys, time
mode, folder = sys.argv[1], pathlib.Path(sys.argv[2])
folder.mkdir(parents=True, exist_ok=True)
if mode == "beat":
    (folder / "beat.pid").write_text(str(os.getpid()))
    end = time.time() + 300
    while time.time() < end:
        (folder / "beat").write_text(repr(time.monotonic()))
        time.sleep(0.05)
elif mode == "parent":
    subprocess.Popen([sys.executable, __file__, "beat", str(folder)])
    time.sleep(300)
'''

PROVIDERS = {name: {"name": name, "label": spec["label"], "installed": True, "path": f"/synthetic/bin/{name}",
                    "version": "0.0.0 (synthetic)", "authenticated": True, "auth_method": "claude.ai" if name == "claude" else None,
                    "warning": None, "hint": None, "login_command": spec["login"], "docs": spec["docs"]}
             for name, spec in doctor.PROVIDERS.items()}


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True, timeout=60)
    return done.stdout.strip()


def make_repo(path: Path) -> Path:
    path.mkdir(parents=True)
    for args in (["init", "-q"], ["config", "user.name", "PatchRondo E2E"], ["config", "user.email", "e2e@example.invalid"],
                 ["config", "commit.gpgsign", "false"]):
        git(path, *args)
    (path / "README.md").write_text(f"# {path.name}\n", encoding="utf-8", newline="\n")
    (path / "src").mkdir()
    (path / "src" / "app.py").write_text("print('hello')\n", encoding="utf-8", newline="\n")
    git(path, "add", ".")
    git(path, "commit", "-qm", "base")
    return path.resolve()


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Env:
    """A temporary home, repositories, the server and the browser page."""

    def __init__(self, page: browser.Page, shots: Path | None):
        self.page, self.shots = page, shots
        self.root = Path(tempfile.mkdtemp(prefix="patchrondo-ui-")).resolve()
        self.home = self.root / "home"
        self.fixture = self.root / "fixture"
        self.fixture.mkdir()
        (self.fixture / "synthetic.py").write_text(SYNTHETIC_CLI, encoding="utf-8", newline="\n")
        (self.fixture / "family.py").write_text(FAMILY, encoding="utf-8", newline="\n")
        self.control(mode="ok")
        self.server: DashboardServer | None = None
        self.thread: threading.Thread | None = None
        self.checks: list[tuple[str, bool, str]] = []
        self.timings: dict[str, float] = {}

    # --- fixture --------------------------------------------------------------------

    def control(self, **values) -> None:
        current = {"mode": "ok", "develop_seconds": 0.6, "review_seconds": 0.6}
        file = self.fixture / "control.json"
        if file.exists():
            current.update(json.loads(file.read_text(encoding="utf-8")))
        current.update(values)
        file.write_text(json.dumps(current), encoding="utf-8")

    def calls(self) -> list[dict]:
        file = self.fixture / "calls.jsonl"
        return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()] if file.exists() else []

    def emitted(self) -> list[dict]:
        """Every message the scripted CLI printed, with the time it was printed."""
        file = self.fixture / "emitted.jsonl"
        return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()] if file.exists() else []

    def run_command(self, project, task_id: str, flags: list[str]) -> list[str]:
        return [sys.executable, "-c", RUNNER, str(self.fixture), str(SOURCE), "--home", str(project.home), "run", task_id, *flags]

    def start(self, home: Path | None = None, port: int = 0, token: str | None = None) -> DashboardServer:
        self.server = DashboardServer(home or self.home, port, run_command=self.run_command, token=token)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return self.server

    def stop(self):
        server, self.server = self.server, None
        server.shutdown()
        runs = server.close_runs(5)
        server.server_close()
        return runs

    def open(self, route: str = "") -> None:
        """Load the interface with a fresh session link, optionally at a route."""
        self.page.goto("about:blank")
        self.page.goto(self.server.url + (f"&route={route}" if route else ""))
        self.page.wait("Boolean(q('.shell') || q('.fatal'))", 15, "the interface to start")

    def go(self, route: str) -> None:
        self.page.js(f"(location.hash = {json.dumps('#/' + route)}, true)")
        time.sleep(0.15)

    def api(self, method: str, path: str, body: dict | None = None):
        """Call the API from the page, with its session token, and return [status, json]."""
        return self.page.js(f"""(async () => {{
            const response = await fetch({json.dumps(path)}, {{ method: {json.dumps(method)}, cache: "no-store",
              headers: {{ "X-PatchRondo-Token": sessionStorage.getItem("patchrondo.token"), "Content-Type": "application/json" }},
              {'body: ' + json.dumps(json.dumps(body)) + ',' if body is not None else ''} }});
            return [response.status, await response.json().catch(() => null)];
        }})()""")

    def projects(self) -> list[dict]:
        return read_json(self.home / "projects.json")["projects"]

    def project_home(self, name: str) -> Path:
        entry = next(item for item in self.projects() if item["name"] == name)
        home = Path(entry["home"])
        return home if home.is_absolute() else self.home / home

    # --- reporting ------------------------------------------------------------------

    def check(self, name: str, ok, detail: str = "") -> bool:
        ok = bool(ok)
        self.checks.append((name, ok, detail))
        print(f"{'ok      ' if ok else 'FAILED  '}{name}{f' ({detail})' if detail and not ok else ''}", flush=True)
        return ok

    def expect(self, name: str, expression: str, timeout: float = 10, detail: str | None = None) -> bool:
        """Wait until the page shows `expression`; on a timeout the check fails with `detail` (a page expression) or the page text."""
        try:
            self.page.wait(expression, timeout, name)
            return self.check(name, True)
        except browser.BrowserError:
            return self.check(name, False, self.page.js(detail or
                "location.hash + ' | ' + (q('.dialog') || q('.view') || document.body).innerText.replace(/\\s+/g, ' ').slice(0, 900)"))

    def clean_console(self, name: str, allow: tuple[str, ...] = ()) -> None:
        problems = [item for item in self.page.take_problems() if not any(text in item for text in allow)]
        self.check(f"{name}: no console errors, exceptions or CSP violations", not problems, "; ".join(problems)[:2500])

    def shot(self, name: str) -> None:
        if self.shots:
            time.sleep(0.3)
            self.page.screenshot(self.shots / f"{name}.png")

    def text(self) -> str:
        return self.page.js("document.body.innerText")

    def wait_state(self, path: Path, predicate, timeout: float = 30) -> dict:
        deadline = time.monotonic() + timeout
        while True:
            try:
                state = read_json(path / "state.json")
                if predicate(state):
                    return state
            except (OSError, ValueError):
                pass
            if time.monotonic() > deadline:
                raise TimeoutError(f"state of {path.name} did not reach the expected value")
            time.sleep(0.02)

    def new_task(self, title: str, run: bool = False) -> str:
        """Create a task through the New task page; returns its ID."""
        self.go("new")
        self.page.wait("Boolean(q('form.form'))", 8, "the new task form")
        self.page.fill("form.form input[type=text]", title)
        self.page.fill("form.form textarea", "Create feature.txt containing the word good.")
        self.page.click(text="Create and run…" if run else "Create task")
        self.page.wait("location.hash.startsWith('#/tasks/P-')", 15, "the task page")
        return self.page.js("location.hash.split('/')[3].split('?')[0]")

    def run_task(self, recovery: bool | None = None) -> None:
        """Press Run or Resume on the open task page and confirm."""
        self.page.wait("Boolean(byText('Run', '.task-head button') || byText('Resume', '.task-head button'))", 10, "the Run button")
        self.page.js("(byText('Run', '.task-head button') || byText('Resume', '.task-head button')).click()")
        self.page.wait("Boolean(q('.dialog'))", 5, "the run confirmation")
        if recovery is not None and self.page.js("q('.dialog .switch').checked") != recovery:
            self.page.click(".dialog .switch")
        self.page.js("q('.dialog .btn.primary').click()")
        self.page.wait("!q('.dialog')", 15, "the run to be accepted")


# --- scenarios ----------------------------------------------------------------------

def scenario_wizard(env: Env) -> None:
    """Fresh installation -> patchrondo -> wizard -> project -> task."""
    page = env.page
    alpha = make_repo(env.root / "alpha")
    env.check("the home does not exist before the first start", not env.home.exists())
    env.start()
    env.open()
    env.expect("first start opens the setup wizard", "Boolean(q('.wizard')) && location.hash === '#/welcome'")
    env.check("the session token is removed from the address bar", "token" not in page.js("location.href"))
    env.check("nothing is written before setup finishes", not (env.home / "projects.json").exists() and not (env.home / "settings.json").exists())
    env.shot("wizard-1-welcome")
    page.click(text="Get started")
    env.expect("Continue is disabled until a repository is chosen", "byText('Continue').disabled === true")
    page.fill(".wizard input.mono", str(env.root / "missing"))
    env.expect("a missing folder is rejected with a reason", "q('.repo-status').innerText.includes('does not exist')")
    page.fill(".wizard input.mono", str(alpha / "src"))
    env.expect("a sub-folder is rejected and the repository root is offered", "q('.repo-status').innerText.includes('repository root') && Boolean(byText('Use ', '.repo-status button'))")
    page.js("byText('Use ', '.repo-status button').click()")
    env.expect("the repository root validates", "Boolean(q('.repo-ok')) && byText('Continue').disabled === false")
    env.shot("wizard-2-project")
    page.click(text="Continue")
    env.expect("the agents step shows both CLIs without calling a model", "qa('.wizard .list-row .badge').length === 2")
    env.shot("wizard-3-agents")
    page.click(text="Continue")
    env.expect("tests are off by default in the wizard", "q('.wizard .switch').checked === false")
    page.click(".wizard .switch")
    page.click(text="Continue")
    env.expect("enabling tests without a command is refused", "q('.wizard .form-error').innerText.includes('at least one command')")
    page.fill(".wizard textarea", join_command([sys.executable, "-c", TEST_CODE]))
    page.click(text="Continue")
    env.expect("enabling tests without explicit trust is refused", "q('.wizard .form-error').innerText.includes('trust')")
    page.click(".wizard .check")
    env.shot("wizard-4-tests")
    page.click(text="Continue")
    env.expect("the last step explains plan usage", "q('.wizard').innerText.includes('use your own plan')")
    env.shot("wizard-5-usage")
    page.click(text="Finish setup")
    env.expect("setup ends on the new task page", "location.hash.startsWith('#/new') && Boolean(q('form.form'))", 15)
    projects = env.projects()
    env.check("one project is registered with its own state directory", len(projects) == 1 and projects[0]["name"] == "alpha"
              and projects[0]["home"].startswith("projects/P-"))
    cfg = config(env.project_home("alpha"))
    env.check("tests were saved enabled, trusted and as an argument array", cfg["tests"] == {
        "enabled": True, "trust_acknowledged": True, "commands": [[sys.executable, "-c", TEST_CODE]]}, str(cfg["tests"]))
    settings = read_json(env.home / "settings.json")
    env.check("setup is recorded and the project selected", settings["onboarding_completed"] and settings["selected_project"] == projects[0]["id"])
    env.check("no provider was called during setup", not env.calls())

    page.click(text="Create task")
    env.expect("an empty form shows field errors and focuses the first one", "qa('form.form .field-error').filter((e) => e.textContent).length === 2 && document.activeElement === q('form.form input[type=text]')")
    page.fill("form.form input[type=text]", "Add the feature file")
    page.fill("form.form textarea", "Create feature.txt containing the word good.")
    page.fill(".criteria input", "feature.txt exists")
    page.press("Enter")
    page.call("Input.insertText", {"text": "The tests pass"})
    env.expect("Enter adds an acceptance criterion", "qa('.criteria input').length === 2")
    env.shot("new-task")
    page.click(text="Create and run…")
    env.expect("Create and run asks for confirmation before any agent is called", "location.hash.startsWith('#/tasks/P-') && Boolean(q('.dialog')) && q('.dialog').innerText.includes('uses your plan quota')", 15)
    env.shot("run-confirmation")
    page.click(text="Cancel")
    task_id = page.js("location.hash.split('/')[3].split('?')[0]")
    home = env.project_home("alpha")
    state = read_json(home / "tasks" / task_id / "state.json")
    task_md = (home / "tasks" / task_id / "task.md").read_text(encoding="utf-8")
    env.check("the task exists on disk, ready, with its worktree and criteria", state["status"] == "ready" and Path(state["worktree"]).is_dir()
              and "- feature.txt exists" in task_md and "- The tests pass" in task_md)
    env.check("cancelling the confirmation called no provider", not env.calls())
    env.expect("the task page shows a ready task", "q('.task-head').innerText.includes('Ready') && Boolean(byText('Run', '.task-head button'))")
    env.shot("task-ready")
    env.clean_console("wizard")
    env.stop()


def scenario_run(env: Env) -> None:
    """Run from the interface with live updates; duplicate starts; every panel shows real data."""
    page = env.page
    if not (env.home / "projects.json").exists():
        scenario_wizard(env)
    env.start()
    env.open()
    env.control(mode="ok", develop_seconds=1.2, review_seconds=1.2)
    task_id = env.new_task("Live run")
    home = env.project_home("alpha")
    path = home / "tasks" / task_id
    before = len(env.calls())
    project_id = page.js("location.hash.split('/')[2]")

    # Two start requests at the same moment: one run, one refusal.
    statuses = page.js(f"""Promise.all([0, 1].map(() => fetch('/api/projects/{project_id}/tasks/{task_id}/run', {{ method: 'POST', body: '{{}}',
        headers: {{ 'X-PatchRondo-Token': sessionStorage.getItem('patchrondo.token'), 'Content-Type': 'application/json' }} }}).then((r) => r.status)))""")
    env.check("two simultaneous starts give one run and one refusal", sorted(statuses) == [202, 409], str(statuses))
    env.expect("the page shows Running without a reload", "q('.task-head').innerText.includes('Running')", 8)
    env.check("the backend verifies the running process", page.js("q('.facts').innerText").count("verified") >= 1, page.js("q('.facts').innerText"))
    env.check("a running task links to its live activity", page.js("Boolean(byText('Watch live', '.rondo-note a'))"))
    env.expect("Rondo accompanies the run", "q('.rondo-note').innerText.includes('developing') || q('.rondo-note').innerText.includes('tests') || q('.rondo-note').innerText.includes('reviewing')")
    third = env.api("POST", f"/api/projects/{project_id}/tasks/{task_id}/run", {})
    env.check("a start while running is refused", third[0] == 409, str(third))
    env.shot("task-running")
    page.click(text="Timeline", selector="[role=tab]")
    env.expect("the timeline shows development starting", "q('.timeline').innerText.includes('started development')", 8)
    env.expect("the timeline shows tests and review as they happen", "q('.timeline').innerText.includes('Tests passed') && q('.timeline').innerText.includes('started the review')", 20)
    done = env.wait_state(path, lambda s: s["status"] == "done")
    seen = time.monotonic()
    env.expect("the page shows Done without a reload", "q('.task-head').innerText.includes('Done')", 5)
    latency = time.monotonic() - seen
    env.timings["done_event_to_page_seconds"] = round(latency, 3)
    env.check("the final state reached the page within one second", latency < 1.0, f"{latency:.2f}s")
    env.check("exactly one developer and one reviewer call were made", [c["role"] for c in env.calls()[before:]] == ["developer", "reviewer"], str(env.calls()[before:]))
    events = [entry["event"] for entry in done["history"]]
    try:  # the header follows the live summary, the panels the detail fetched after it: let that fetch arrive
        page.wait(f"qa('.timeline .event-text').length === {len(events)}", 5, "the complete timeline")
    except browser.BrowserError:
        pass  # the check below reports what the page shows
    order = page.js("qa('.timeline .event-text').map((e) => e.textContent)")
    env.check("the timeline lists the persisted events in order", len(order) == len(events) and "Run started" in order[0] and order[-1] == "Task completed", str(order))
    env.expect("Rondo celebrates a completed task", "q('.rondo-note').innerText.includes('All patched up') && Boolean(q('.rondo-note .mood-hop'))")
    env.shot("task-done-activity")

    page.click(text="Logs", selector="[role=tab]")
    env.expect("the run log is shown", "q('.log-view').innerText.includes('run started from the dashboard')", 8)
    env.check("iteration transcripts are listed", page.js("qa('.log-select option').some((o) => o.value.includes('developer.reply.md'))"))
    page.js("(q('.log-select').value = qa('.log-select option').find((o) => o.value.includes('developer.reply.md')).value, q('.log-select').dispatchEvent(new Event('change')), true)")
    env.expect("another log file can be opened", "q('.log-view').innerText.includes('Created')", 8)
    page.click(text="Tests", selector="[role=tab]")
    env.expect("the Tests tab shows the passed command", "q('.tab-panel').innerText.includes('passed') && q('.tab-panel').innerText.includes('exit 0')")
    page.click(text="Review", selector="[role=tab]")
    env.expect("the Review tab shows the verdict", "q('.tab-panel').innerText.includes('Approved') && q('.tab-panel').innerText.includes('Synthetic review')")
    page.click(text="Files changed", selector="[role=tab]")
    env.expect("the Files tab shows the new file and its content", "q('.tab-panel').innerText.includes('feature.txt') && q('.tab-panel').innerText.includes('New files')", 10)
    env.shot("task-files")
    page.click(text="Handoff", selector="[role=tab]")
    env.expect("the Handoff tab renders the developer's Markdown", "Boolean(q('.tab-panel .md code')) && q('.tab-panel').innerText.includes('Suggested tests')")
    page.click(text="Report", selector="[role=tab]")
    env.expect("the Report tab shows the report", "q('.tab-panel').innerText.includes('How to apply the changes')")
    page.click(text="Advanced", selector="[role=tab]")
    env.expect("the Advanced tab keeps the raw state readable", "q('.tab-panel').innerText.includes('\"status\": \"done\"')")
    page.click(text="Overview", selector="[role=tab]")
    env.expect("a finished task offers no Run button", "!byText('Run', '.task-head button') && !byText('Resume', '.task-head button')")
    env.go("")
    env.expect("the dashboard counts the finished task", "q('.stat[href*=\"filter=done\"] .stat-value').textContent !== '0'")
    env.shot("home-with-tasks")
    env.clean_console("run", allow=("status of 409", "net::ERR"))  # the refused duplicate starts, and the page of a stopped server
    env.stop()


def scenario_restart(env: Env) -> None:
    """Task started -> interface closed -> interface reopened -> state recovered."""
    page = env.page
    if not (env.home / "projects.json").exists():
        scenario_wizard(env)
    env.start()
    env.open()
    env.control(mode="ok", develop_seconds=5, review_seconds=0.5)
    task_id = env.new_task("Survives a restart")
    path = env.project_home("alpha") / "tasks" / task_id
    before = len(env.calls())
    env.run_task()
    env.expect("the run is active before the interface closes", "q('.task-head').innerText.includes('Running')", 8)
    route = page.js("location.hash.slice(1)")
    runs = env.stop()
    env.check("closing reports the run that keeps going", len(runs.active) == 1 and runs.pending == 0, str(runs))
    env.expect("the open page says the connection is lost instead of inventing a state", "Boolean(q('.banner')) && q('.banner').innerText.toLowerCase().includes('last')", 12)
    env.check("the lost page still shows the last confirmed state", "Running" in page.js("q('.task-head').innerText"))
    env.shot("connection-lost")
    env.check("the run is still alive without the interface", runs.active[0].poll() is None and (path / ".run.lock").exists())
    env.start()
    env.open(route)
    env.expect("the reopened interface shows the task as running, verified", "q('.task-head').innerText.includes('Running') && q('.facts') && q('.facts').innerText.includes('Running, verified')", 12)
    env.expect("the reopened interface offers no second start", "!byText('Run', '.task-head button') && !byText('Resume', '.task-head button')")
    project_id = route.split("/")[2]
    refused = env.api("POST", f"/api/projects/{project_id}/tasks/{task_id}/run", {})
    env.check("a start from the reopened interface is refused", refused[0] == 409, str(refused))
    env.wait_state(path, lambda s: s["status"] == "done", 40)
    env.expect("the reopened interface follows the run to completion", "q('.task-head').innerText.includes('Done')", 8)
    env.check("the run made one developer and one reviewer call in total", [c["role"] for c in env.calls()[before:]] == ["developer", "reviewer"])
    runs.active[0].wait(20)
    env.clean_console("restart", allow=("Failed to load resource", "net::ERR", "Failed to fetch"))
    env.stop()


def scenario_reconnect(env: Env) -> None:
    """The server goes away and comes back at the same address: the page resynchronizes by itself."""
    page = env.page
    if not (env.home / "projects.json").exists():
        scenario_wizard(env)
    server = env.start()
    env.open()
    port, token = server.server_address[1], server.token
    env.expect("the page is live", "q('.side-foot').innerText.includes('Live')")
    epoch = page.js("fetch('/api/snapshot', { headers: { 'X-PatchRondo-Token': sessionStorage.getItem('patchrondo.token') } }).then((r) => r.json()).then((s) => s.epoch)")
    env.stop()
    env.expect("a banner reports the lost connection", "Boolean(q('.banner')) && (q('.side-foot').innerText.includes('Reconnecting') || q('.side-foot').innerText.includes('Offline'))", 15)
    # A change made while the page is disconnected must appear after it reconnects.
    home = env.project_home("alpha")
    task_id, _ = create_task(home, title="Created while offline", description="Made by the CLI", acceptance=[], developer="claude", reviewer="codex")
    env.start(port=port, token=token)
    env.expect("the page reconnects by itself", "!q('.banner') && q('.side-foot').innerText.includes('Live')", 20)
    fresh = env.api("GET", "/api/snapshot")[1]["epoch"]
    env.check("the new server lifetime forced a fresh snapshot", fresh != epoch)
    env.go("tasks")
    env.expect("the task created while disconnected is listed", f"q('.task-list').innerText.includes('Created while offline')", 8)
    # Events are numbered: a change now arrives through the stream, not through a reload.
    state = read_json(home / "tasks" / task_id / "state.json")
    save_json(home / "tasks" / task_id / "state.json", {**state, "title": "Renamed on disk"})
    started = time.monotonic()
    env.expect("a later change on disk reaches the list through the stream", "q('.task-list').innerText.includes('Renamed on disk')", 5)
    env.timings["disk_change_to_page_seconds"] = round(time.monotonic() - started, 3)
    env.check("a change on disk reached the page within one second", env.timings["disk_change_to_page_seconds"] < 1.0, str(env.timings["disk_change_to_page_seconds"]))
    env.clean_console("reconnect", allow=("Failed to load resource", "net::ERR", "Failed to fetch"))
    env.stop()


def scenario_recovery(env: Env) -> None:
    """Provider at its limit: the five recovery states are told apart from real process state."""
    page = env.page
    if not (env.home / "projects.json").exists():
        scenario_wizard(env)
    env.start()
    env.open()
    home = env.project_home("alpha")
    env.control(mode="quota", develop_seconds=0.3, review_seconds=0.3)

    # (5) Manual intervention: recovery off, the limit simply pauses the task.
    manual = env.new_task("Quota without recovery")
    env.run_task(recovery=False)
    state = env.wait_state(home / "tasks" / manual, lambda s: s["status"] == "paused")
    env.check("without recovery a usage limit pauses the task with no plan", state["last_error"]["kind"] == "quota" and state["recovery"] is None)
    env.expect("the page shows a paused task that needs a person", "q('.task-head').innerText.includes('Paused') && q('.task-overview').innerText.includes('Usage limit reached')", 8)
    env.check("no automatic retry is claimed", "Waiting to retry" not in env.text() and "Quota recovery" not in page.js("q('.task-overview').innerText"))
    env.shot("recovery-manual")

    # (2) A live process is waiting for the retry.
    waiting = env.new_task("Quota with recovery")
    path = home / "tasks" / waiting
    env.run_task(recovery=True)
    plan = env.wait_state(path, lambda s: s["status"] == "paused" and (s.get("recovery") or {}).get("status") == "scheduled")["recovery"]
    env.expect("the page shows a verified process waiting to retry", "q('.task-head').innerText.includes('Waiting to retry') && q('.task-overview').innerText.includes('A process is waiting')", 10)
    card = page.js("q('.task-overview').innerText")
    env.check("the plan shows provider, source, next attempt and retries", all(text in card for text in (
        "Codex", "Reset time stated by the provider", "Next attempt", "1 of 3 used", "Usage limit")), card[:600])
    env.check("the wait holds no task lock", not (path / ".run.lock").exists())
    env.check("a saved plan is described as not being a service", "not a running service" in card)
    env.shot("recovery-waiting")
    project_id = page.js("location.hash.split('/')[2]")
    duplicate = env.api("POST", f"/api/projects/{project_id}/tasks/{waiting}/run", {"auto_resume": True})
    env.check("a second automatic run is refused while one waits", duplicate[0] == 409, str(duplicate))

    # (3) The same plan with no process: nothing will retry. POSIX signals the waiting run; native Windows asks it through
    # its stop channel (Step 15B.2): it runs no call while it waits, so it can be stopped whether its task is recorded or not.
    page.click(text="Stop waiting")
    page.wait("Boolean(q('.dialog'))", 5, "the stop confirmation")
    page.js("q('.dialog .btn.danger').click()")
    env.expect("with no process the page says nothing is waiting", "q('.task-head').innerText.includes('nothing waiting') && q('.task-overview').innerText.includes('no process is waiting')", 45)
    after = read_json(path / "state.json")
    env.check("the plan is kept unchanged when the waiting process ends", after["recovery"] == plan and after["status"] == "paused")
    env.check("the persisted status alone does not show as waiting", "Waiting to retry" not in page.js("q('.task-head').innerText"))
    env.shot("recovery-plan-only")

    # (3b) The same plan with a recorded process that cannot be verified: not shown as waiting, not taken as gone.
    marker = path / "attached" / f"{os.getpid()}.json"
    save_json(marker, {"pid": os.getpid(), "start": None, "since": None, "auto_resume": True})  # no start token
    env.expect("a waiting process that cannot be verified is shown as unverified, not as waiting",
               "q('.task-head').innerText.includes('Retry planned · unverified') && !q('.task-head').innerText.includes('Waiting to retry')"
               " && q('.task-overview').innerText.includes('A recorded process cannot be verified')", 10)
    shown = page.js("q('.task-overview').innerText")
    # Step 15B.3: the folder of the marker, never its process number (the file in it names the process).
    env.check("the page names where the file a person has to settle is, without its process number",
              f"tasks/{waiting}/attached" in shown and f"{os.getpid()}.json" not in shown and "PID" not in shown)
    env.check("only a run without automatic recovery is offered", page.js("Boolean(byText('Run now', '.task-head button')) && !byText('Resume', '.task-head button')"))
    refused = env.api("POST", f"/api/projects/{project_id}/tasks/{waiting}/run", {"auto_resume": True})
    env.check("a second automatic run is refused beside a process that cannot be verified", refused[0] == 409, str(refused))
    kept = env.api("DELETE", f"/api/projects/{project_id}", {})
    env.check("the project cannot be removed while a recorded process is unverified",
              kept[0] == 409 and marker.exists() and any(p["id"] == project_id for p in env.projects()), str(kept))
    env.shot("recovery-unverified")
    marker.unlink()  # a person checked that the process is gone
    env.expect("once that is settled the page is back to a plan with nothing waiting",
               "q('.task-head').innerText.includes('nothing waiting') && Boolean(byText('Resume', '.task-head button'))", 10)
    page.js("byText('Resume', '.task-head button').click()")
    env.expect("resuming explains what the saved plan means for this run", "Boolean(q('.dialog')) && q('.dialog').innerText.includes('Automatic quota recovery')", 5)
    page.click(text="Cancel")

    # (4) Recovery ended: a reset beyond the wait budget is never brought forward.
    env.go(f"settings/{project_id}/recovery")
    env.expect("the recovery settings load", "qa('.settings-card input[type=number]').length === 5", 10)
    page.fill("input[aria-label='Max total wait']", "60")
    page.click(text="Save changes")
    env.expect("the recovery settings are saved", "byText('Save changes').disabled === true && !q('.btn.busy')", 8)
    env.check("the wait budget was written to the project configuration", config(home)["recovery"]["max_total_wait_seconds"] == 60)
    ended = env.new_task("Quota beyond the budget")
    env.run_task(recovery=True)
    stopped = env.wait_state(home / "tasks" / ended, lambda s: (s.get("recovery") or {}).get("status") == "stopped")
    env.check("the engine stopped recovery instead of retrying early", stopped["recovery"]["stop_reason"] == "reset_beyond_budget")
    env.expect("the page shows that recovery ended and why", "q('.task-head').innerText.includes('Recovery ended') && q('.task-overview').innerText.includes('beyond the total wait budget')", 10)
    env.shot("recovery-ended")
    calls = [c["role"] for c in env.calls() if waiting in c["cwd"]]
    env.check("no provider call was made for the task whose plan is not due", calls == ["developer", "reviewer"], str(calls))
    env.go("")
    env.expect("the dashboard lists these tasks as needing attention", "q('.stat[href*=\"filter=attention\"] .stat-value').textContent === '3'", 8)
    env.shot("home-attention")
    env.control(mode="ok")
    env.clean_console("recovery", allow=("status of 409", "net::ERR"))
    env.stop()


def scenario_first_commit(env: Env) -> None:
    """Inside the Add project form: a folder without Git gets a repository and a first commit, on request only."""
    page = env.page
    gamma = env.root / "work" / "gamma"
    gamma.mkdir(parents=True)
    (gamma / "app.py").write_text("print('gamma')\n", encoding="utf-8")
    (gamma / "debug.log").write_text("noise\n", encoding="utf-8")
    (gamma / ".gitignore").write_text("*.log\n", encoding="utf-8")
    # Git settings of this check alone, and Git refusing to guess an author: the page must ask for one.
    empty = env.root / "gitconfig-empty"
    empty.write_text("", encoding="utf-8")
    saved = {key: os.environ.get(key) for key in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM", "GIT_CONFIG_COUNT",
                                                    "GIT_CONFIG_KEY_0", "GIT_CONFIG_VALUE_0", "GIT_AUTHOR_NAME",
                                                    "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL", "EMAIL")}
    for key in saved:
        os.environ.pop(key, None)
    os.environ.update(GIT_CONFIG_GLOBAL=str(empty), GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_COUNT="1",
                      GIT_CONFIG_KEY_0="user.useConfigOnly", GIT_CONFIG_VALUE_0="true")
    try:
        page.fill(".dialog input.mono", str(gamma))
        env.expect("a folder without Git is reported with an offer to create the repository",
                   "q('.dialog .repo-status').innerText.includes('not inside a Git repository') && Boolean(byText('Create a Git repository here…'))", 8)
        page.click(text="Create a Git repository here…")
        env.expect("the files of the first commit are listed for review, without those .gitignore leaves out",
                   "Boolean(q('.first-commit-files')) && q('.first-commit-files').innerText.includes('app.py') && q('.first-commit-files').innerText.includes('.gitignore') && !q('.first-commit-files').innerText.includes('debug.log')", 10)
        env.check("reviewing the files wrote nothing in the folder", not (gamma / ".git").exists())
        env.check("without a Git identity the page asks for a name and an email",
                  page.js("Boolean(q('.first-commit input[type=email]')) && q('.first-commit').innerText.includes('Git does not know your name and email')"))
        env.check("the Add project button stays disabled meanwhile", page.js("byText('Add project', '.dialog button').disabled === true"))
        env.shot("add-project-first-commit")
        (gamma / "late.py").write_text("print('late')\n", encoding="utf-8")
        page.click(text="Create repository and commit")
        env.expect("a folder that changed after the review is refused and its files listed again",
                   "q('.first-commit').innerText.includes('The folder changed since you reviewed it') && q('.first-commit-files').innerText.includes('late.py')", 10)
        env.check("nothing was created for a folder that changed", not (gamma / ".git").exists())
        page.click(text="Create repository and commit")
        env.expect("an empty name is refused before anything is created",
                   "q('.first-commit .form-error').innerText.includes('Enter your name')", 8)
        env.check("nothing was created after the refusal", not (gamma / ".git").exists())
        page.fill(".first-commit input[type=text]", "Ada Tester")
        page.fill(".first-commit input[type=email]", "ada@example.invalid")
        page.click(text="Create repository and commit")
        env.expect("after the first commit the folder validates as a repository",
                   f"!q('.first-commit') && q('.dialog input.mono').value === {json.dumps(str(gamma))} && Boolean(q('.dialog .repo-ok'))", 15)
        log = subprocess.run(["git", "-C", str(gamma), "log", "--format=%s|%an|%ae"], capture_output=True, text=True, check=False)
        files = subprocess.run(["git", "-C", str(gamma), "ls-files"], capture_output=True, text=True, check=False)
        env.check("the commit holds the reviewed files with the typed author",
                  log.stdout.strip() == "Initial commit|Ada Tester|ada@example.invalid" and set(files.stdout.split()) == {".gitignore", "app.py", "late.py"},
                  f"{log.stdout!r} {files.stdout!r}")
        local = subprocess.run(["git", "-C", str(gamma), "config", "--local", "--get-regexp", "^user[.]"], capture_output=True, check=False)
        env.check("the typed name and email were not saved in Git's settings", local.returncode == 1 and empty.read_text(encoding="utf-8") == "")
    finally:
        for key, value in saved.items():
            os.environ.pop(key, None)
            if value is not None:
                os.environ[key] = value


def scenario_projects(env: Env) -> None:
    """Two projects with independent settings and tasks, managed entirely from the interface."""
    page = env.page
    if not (env.home / "projects.json").exists():
        scenario_wizard(env)
    beta = make_repo(env.root / "work" / "beta")
    env.start()
    env.open()
    alpha_home = env.project_home("alpha")
    alpha_before = digest(alpha_home / "config.json")
    env.go("projects")
    page.click(text="Add project")
    page.wait("Boolean(q('.dialog'))", 5, "the add project dialog")
    # The system's folder dialog, scripted: a child process that "chooses" beta after a second, longer than one
    # request of the page waits, so the page has to ask again. The typed path is where the dialog starts.
    started = []

    def scripted(initial):
        started.append(initial)
        return "windows", [sys.executable, "-c", "import json, sys, time; time.sleep(1.2); print(json.dumps({'status': 'picked', 'path': sys.argv[1]}))",
                           str(beta)]

    env.server.app.picker = picker.Picker(planner=scripted, wait_seconds=0.4)
    page.fill(".dialog input.mono", str(beta.parent))
    page.click(text="Browse…")
    env.expect("Browse opens the system's folder dialog and the page says so while it is open",
               "q('.dialog .picker-note').innerText.includes('folder dialog of your system is open')", 8)
    env.expect("the folder chosen in the system's dialog fills the field and validates",
               f"q('.dialog input.mono').value === {json.dumps(str(beta))} && Boolean(q('.dialog .repo-ok')) && !q('.dialog .picker-note').innerText", 10)
    env.check("the dialog started in the folder typed in the field", started == [str(beta.parent)], str(started))
    env.check("no folder list was shown while the system's dialog worked", page.js("!q('.dialog .browser-list')"))
    # Where the system has no dialog the page lists the folders itself.
    def headless(initial):
        raise picker.Unavailable("No graphical session was found")

    env.server.app.picker = picker.Picker(planner=headless)
    page.fill(".dialog input.mono", "")
    page.click(text="Browse…")
    page.wait("Boolean(q('.browser-list'))", 8, "the folder list")
    env.expect("without a system dialog the page says why and lists folders itself",
               "q('.dialog .picker-note').innerText.includes('No graphical session was found. Choose the folder from this list instead')", 8)
    scenario_first_commit(env)
    page.fill(".dialog input.mono", str(beta.parent))
    page.click(text="Browse…")
    page.click(text="Browse…")
    env.expect("the folder picker lists local folders and marks repositories", "Boolean(byText('beta', '.browser-list .menu-item')) && byText('beta', '.browser-list .menu-item').innerText.includes('Git repository')", 8)
    env.shot("add-project-browse")
    page.js("byText('beta', '.browser-list .menu-item').click()")
    page.wait("Boolean(byText('Use this repository'))", 8, "the repository to be recognized")
    page.click(text="Use this repository")
    env.expect("the picked repository validates", "Boolean(q('.dialog .repo-ok'))", 8)
    page.js("byText('Add project', '.dialog button').click()")
    env.expect("the second project appears and becomes the selected one", "!q('.dialog') && qa('.project').length === 2 && q('.project.selected').innerText.includes('beta')", 15)
    env.shot("projects")
    beta_home = env.project_home("beta")
    env.check("the new project starts with tests disabled and untrusted", config(beta_home)["tests"] == {"enabled": False, "trust_acknowledged": False, "commands": []})
    duplicate = env.api("POST", "/api/projects", {"path": str(beta)})
    env.check("registering the same repository twice is refused", duplicate[0] == 400 and "already registered" in duplicate[1]["error"], str(duplicate))
    inside = env.api("POST", "/api/projects/inspect", {"path": str(alpha_home)})
    env.check("a folder that is not a repository is reported, not registered", inside[1]["ok"] is False)

    beta_id = next(item["id"] for item in env.projects() if item["name"] == "beta")
    env.go(f"settings/{beta_id}/workflow")
    env.expect("the workflow settings load", "qa('.settings-card input[type=number]').length === 4", 10)
    page.fill("input[aria-label='Max iterations']", "99")
    page.click(text="Save changes")
    env.expect("an out-of-range value is rejected next to its field", "q('.settings-card').innerText.includes('Must be between 1 and 50')")
    page.fill("input[aria-label='Max iterations']", "3")
    page.click(text="Save changes")
    env.expect("a valid value is saved", "byText('Save changes').disabled === true && !q('.btn.busy')", 8)
    env.shot("settings-workflow")
    env.check("the setting changed for the second project only", config(beta_home)["workflow"]["max_iterations"] == 3
              and digest(alpha_home / "config.json") == alpha_before)
    env.go(f"settings/{beta_id}/tests")
    env.expect("the test settings load", "Boolean(q('.settings-card textarea'))", 10)
    page.click(".settings-card .switch")
    page.fill(".settings-card textarea", "python -m pytest -q")
    page.click(text="Save changes")
    env.expect("tests cannot be enabled without explicit trust", "q('.settings-card .form-error').innerText.includes('trust')")
    env.check("nothing was written without consent", config(beta_home)["tests"]["enabled"] is False)
    refused = env.api("PATCH", f"/api/projects/{beta_id}/config", {"tests": {"enabled": True, "trust_acknowledged": False, "commands": ["python -m pytest -q"]}})
    env.check("the backend refuses enabled tests without trust too", refused[0] == 400 and config(beta_home)["tests"]["enabled"] is False, str(refused))
    env.shot("settings-tests")
    env.go(f"settings/{beta_id}/workflow")
    env.expect("leaving a section with unsaved changes asks first", "Boolean(q('.dialog')) && q('.dialog').innerText.includes('Discard unsaved changes')", 5)
    page.js("q('.dialog .btn.danger').click()")
    env.expect("discarding moves on to the requested section", "!q('.dialog') && location.hash.endsWith('/workflow') && qa('.settings-card input[type=number]').length === 4", 8)

    task_id = env.new_task("Task in beta")
    env.check("the task was created in the second project's own directory", (beta_home / "tasks" / task_id / "state.json").is_file()
              and not (alpha_home / "tasks" / task_id).exists())
    state = read_json(beta_home / "tasks" / task_id / "state.json")
    env.check("its worktree belongs to the second repository", Path(state["worktree"]).is_relative_to(beta_home)
              and git(Path(state["worktree"]), "rev-parse", "--abbrev-ref", "HEAD") == f"patchrondo/{task_id}"
              and f"patchrondo/{task_id}" in git(beta, "branch", "--list", "patchrondo/*"))
    env.go("tasks")
    env.expect("with a project selected only its tasks are listed", "qa('.task-row').length === 1 && q('.task-list').innerText.includes('Task in beta')", 8)
    page.click(".switcher")
    page.js("byText('All projects', '.popover .menu-item').click()")
    env.expect("All projects lists the tasks of both", "qa('.task-row').length > 1 && q('.task-list').innerText.includes('alpha') && q('.task-list').innerText.includes('beta')", 8)
    env.shot("tasks-all-projects")
    alpha_id = next(item["id"] for item in env.projects() if item["name"] == "alpha")
    cross = env.api("GET", f"/api/projects/{alpha_id}/tasks/{task_id}")
    env.check("a task cannot be read through another project", cross[0] == 404, str(cross))

    env.go("projects")
    page.js("q('.project:not(.selected) .project-head .icon-btn, .project .project-head .icon-btn').click()")
    env.api("PATCH", f"/api/projects/{beta_id}", {"name": "beta renamed"})
    env.expect("a project can be renamed", "q('.projects').innerText.includes('beta renamed')", 8)
    page.press("Escape")
    removed = env.api("DELETE", f"/api/projects/{beta_id}", {})
    env.check("removing a project keeps its repository and state on disk", removed[0] == 200 and beta.is_dir() and (beta_home / "config.json").is_file()
              and (beta_home / "tasks" / task_id / "state.json").is_file() and len(env.projects()) == 1, str(removed))
    env.expect("the removed project leaves the list", "qa('.project').length === 1", 8)
    back = env.api("POST", "/api/projects/import", {"home": str(beta_home)})
    env.check("its state directory can be imported again with its task", back[0] == 201 and back[1]["tasks"] == 1, str(back))
    env.clean_console("projects", allow=("status of 400", "status of 404", "status of 409", "net::ERR"))  # the refusals this scenario provokes
    env.stop()


def scenario_legacy(env: Env) -> None:
    """A PatchRondo 0.1 home opens in the new interface in place, without losing or rewriting anything."""
    page = env.page
    legacy = env.root / "legacy-home"
    repo = make_repo(env.root / "legacy-repo")
    initialize(legacy, repo)
    cfg = read_json(legacy / "config.json")
    for section in ("rag", "recovery"):
        cfg.pop(section)  # a configuration written before these sections existed
    cfg["tests"] = {"enabled": True, "trust_acknowledged": True, "commands": [["python", "-m", "pytest", "-q"]]}
    save_json(legacy / "config.json", cfg)
    task_id, worktree = create_task(legacy, title="Legacy task", description="Created by 0.1", acceptance=["Still here"],
                                    developer="codex", reviewer="claude")
    path = legacy / "tasks" / task_id
    state = read_json(path / "state.json")
    for key in ("recovery", "overrides"):
        state.pop(key, None)  # fields 0.1 never wrote
    state.update(status="paused", phase="review", iteration=2, last_error={"kind": "timeout", "message": "Agent timed out"},
                 review={"verdict": "CHANGES_REQUESTED", "summary": "Needs a test", "issues": [{"severity": "medium", "path": "a.py", "description": "Add a test"}]},
                 history=[{"at": "2026-10-01T10:00:00+00:00", "event": "run_started", "iteration": 1, "previous_status": "ready"},
                          {"at": "2026-10-01T10:05:00+00:00", "event": "task_paused", "iteration": 2, "reason": "timeout"}])
    save_json(path / "state.json", state)
    (path / "handoff.md").write_text("# Handoff — iteration 2\n\nLegacy handoff\n", encoding="utf-8", newline="\n")
    (path / "report.md").write_text("# Report: Legacy task\n", encoding="utf-8", newline="\n")
    (path / "runs" / "iteration-001").mkdir(parents=True)
    (path / "runs" / "iteration-001" / "developer.stdout.log").write_text("legacy log line\n", encoding="utf-8", newline="\n")
    watched = [legacy / "config.json", path / "state.json", path / "task.md", path / "handoff.md", path / "report.md",
               path / "runs" / "iteration-001" / "developer.stdout.log"]
    before = {file: digest(file) for file in watched}
    listing = subprocess.run([sys.executable, "-m", "patchrondo", "--home", str(legacy), "list"], capture_output=True, text=True,
                             encoding="utf-8", env={**os.environ, "PYTHONPATH": str(SOURCE)}, timeout=60)
    env.check("the 0.1 command line still lists the task and writes no registry", task_id in listing.stdout and not (legacy / "projects.json").exists(), listing.stdout + listing.stderr)

    env.start(home=legacy)
    env.open()
    env.expect("a configured 0.1 home opens on the dashboard, not the wizard", "location.hash !== '#/welcome' && Boolean(q('.hero'))", 10)
    env.go("projects")
    env.expect("the 0.1 home is listed as a project, marked as such", "qa('.project').length === 1 && q('.project').innerText.includes('legacy-repo') && q('.project').innerText.includes('0.1 home')", 8)
    registry = read_json(legacy / "projects.json")
    env.check("it is registered in place, not moved", registry["projects"][0]["home"] == "." and registry["projects"][0]["origin"] == "legacy")
    env.go(f"tasks/{registry['projects'][0]['id']}/{task_id}")
    env.expect("the legacy task opens with its saved state", "q('.task-head').innerText.includes('Legacy task') && q('.task-head').innerText.includes('Paused') && q('.task-overview').innerText.includes('Agent timed out')", 10)
    env.shot("legacy-task")
    page.click(text="Review", selector="[role=tab]")
    env.expect("its review is shown", "q('.tab-panel').innerText.includes('Changes requested') && q('.tab-panel').innerText.includes('Add a test')")
    page.click(text="Handoff", selector="[role=tab]")
    env.expect("its handoff is shown", "q('.tab-panel').innerText.includes('Legacy handoff')")
    page.click(text="Logs", selector="[role=tab]")
    env.expect("its logs are shown", "q('.log-view').innerText.includes('legacy log line')", 8)
    page.click(text="Timeline", selector="[role=tab]")
    env.expect("its history is shown", "qa('.timeline .event').length === 2")
    env.go(f"settings/{registry['projects'][0]['id']}/rag")
    env.expect("a configuration without a retrieval section shows retrieval as off", "q('.settings-card .switch').checked === false", 10)
    env.go(f"settings/{registry['projects'][0]['id']}/tests")
    env.expect("previously enabled tests stay enabled", "q('.settings-card .switch').checked === true && q('.settings-card textarea').value.includes('pytest')", 10)
    env.check("opening the home rewrote none of its files", all(digest(file) == value for file, value in before.items()),
              ", ".join(file.name for file, value in before.items() if digest(file) != value))
    env.check("the worktree is where 0.1 created it", Path(worktree).is_dir() and read_json(path / "state.json")["worktree"] == str(worktree))
    status = subprocess.run([sys.executable, "-m", "patchrondo", "--home", str(legacy), "status", task_id], capture_output=True, text=True,
                            encoding="utf-8", env={**os.environ, "PYTHONPATH": str(SOURCE)}, timeout=60)
    env.check("the 0.1 command line still works on the home afterwards", status.returncode == 0 and json.loads(status.stdout)["title"] == "Legacy task", status.stderr)
    env.clean_console("legacy", allow=("net::ERR",))
    env.stop()


def scenario_quality(env: Env) -> None:
    """Responsive layout, keyboard, accessibility basics, large logs, many tasks, reduced motion."""
    page = env.page
    if not (env.home / "projects.json").exists():
        scenario_wizard(env)
    home = env.project_home("alpha")
    seed = read_json(next(home.glob("tasks/T-*/state.json")))
    now = time.time()
    for number in range(60):
        task_id = f"T-{number + 1:012x}"
        status, phase = (("done", "complete"), ("paused", "review"), ("ready", "develop"), ("blocked", "review"))[number % 4]
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(now - number * 600))
        save_json(home / "tasks" / task_id / "state.json", {**seed, "id": task_id, "title": f"Seeded task {number + 1} with a deliberately long title to test truncation in narrow layouts",
                  "status": status, "phase": phase, "iteration": 1 + number % 3, "updated_at": stamp, "created_at": stamp, "recovery": None,
                  "last_error": {"kind": "timeout", "message": "Agent timed out"} if status == "paused" else "max_iterations_reached" if status == "blocked" else None,
                  "history": [{"at": stamp, "event": "run_started", "iteration": 1, "previous_status": "ready"}]})
        (home / "tasks" / task_id / "task.md").write_text("# Seeded\n\n## Description\n\nSeeded.\n", encoding="utf-8", newline="\n")
    big = home / "tasks" / "T-000000000001"
    line = "2026-10-10 12:00:00 synthetic log line with some text to make it realistically long ✓\n"
    (big / "ui-run.log").write_text("FIRST LINE OF THE LOG\n" + line * 70000 + "LAST LINE OF THE LOG\n", encoding="utf-8", newline="\n")
    log_size = (big / "ui-run.log").stat().st_size
    (big / "runs" / "iteration-1").mkdir(parents=True)
    (big / "runs" / "iteration-1" / "developer.log").write_text("ONLY IN THE OTHER LOG\n", encoding="utf-8", newline="\n")
    # A task with recorded activity of every kind, for the layout and naming checks of the Live Activity view.
    seeded_live = "T-000000000003"
    writer = activity.Journal(home / "tasks" / seeded_live, iteration=1, role="developer", provider="codex")
    writer.emit("status", status="started")
    writer.emit("message", text="A message with a very long unbroken token " + "x" * 300 + "\nand a second line")
    writer.emit("tool", status="started", id="c1", name="shell", kind="command", summary="python -m pytest -q " + "tests/very/long/path/" * 12)
    writer.emit("tool", status="failed", id="c1", name="shell", kind="command", summary="python -m pytest -q", exit_code=1, output="1 failed\n" * 40)
    writer.emit("file", path="src/" + "deeply/nested/" * 14 + "module.py", change="update")
    writer.emit("status", status="plan", done=1, total=2, items=[{"text": "First", "completed": True}, {"text": "Second", "completed": False}])
    writer.emit("error", kind="quota", text="Usage limit reached. " + "y" * 400)
    writer.emit("completion", outcome="failed", kind="quota", seconds=12.5)
    writer.close()
    env.start()
    env.open()
    project_id = env.projects()[0]["id"]
    page.js("fetch('/api/settings', { method: 'PATCH', body: JSON.stringify({ selected_project: null }), headers: { 'X-PatchRondo-Token': sessionStorage.getItem('patchrondo.token'), 'Content-Type': 'application/json' } }).then((r) => r.status)")

    # Many tasks: navigation and filtering stay immediate.
    env.go("")
    page.wait("Boolean(q('.hero'))", 8, "the dashboard")
    elapsed = page.js("""(async () => { const start = performance.now(); location.hash = '#/tasks';
        while (qa('.task-row').length < 60) await new Promise((r) => requestAnimationFrame(r));
        await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))); return performance.now() - start; })()""")
    env.timings["navigate_to_60_tasks_ms"] = round(elapsed, 1)
    env.check("navigating to a list of 60+ tasks takes under 300 ms", elapsed < 300, f"{elapsed:.0f} ms")
    feedback = page.js("""(async () => { const button = byText('Done', '.task-filters [role=radio]'); const start = performance.now(); button.click();
        while (!qa('.task-row').length || qa('.task-row').some((row) => !row.innerText.includes('Done'))) await new Promise((r) => requestAnimationFrame(r));
        await new Promise((r) => requestAnimationFrame(r)); return performance.now() - start; })()""")
    env.timings["filter_click_to_paint_ms"] = round(feedback, 1)
    env.check("a filter click is reflected within 100 ms", feedback < 100, f"{feedback:.0f} ms")
    page.fill(".task-search input", "Seeded task 17 ")
    env.expect("typing filters the list", "qa('.task-row').length === 0 || qa('.task-row').every((row) => row.innerText.includes('Seeded task 17 '))")
    page.fill(".task-search input", "no such task anywhere")
    env.expect("an empty result explains itself and offers a way out", "q('.page').innerText.includes('Nothing matches') && Boolean(byText('Clear filters'))")
    page.click(text="Clear filters")
    env.expect("clearing filters restores the list", "qa('.task-row').length >= 60")
    env.shot("tasks-many")

    # A large log: only the end is loaded and drawn; earlier output on request.
    started = time.monotonic()
    env.go(f"tasks/{project_id}/T-000000000001/logs")
    env.expect("the end of a large log is shown", "Boolean(q('.log-view')) && q('.log-view').innerText.includes('LAST LINE OF THE LOG')", 10)
    env.timings["open_large_log_seconds"] = round(time.monotonic() - started, 3)
    drawn = page.js("q('.log-view').innerText.length")
    env.check(f"a {log_size // 1_000_000} MB log opens in under a second and draws only its tail", env.timings["open_large_log_seconds"] < 1.0 and drawn < 400_000
              and not page.js("q('.log-view').innerText.includes('FIRST LINE OF THE LOG')"), f"{env.timings['open_large_log_seconds']}s, {drawn} characters")
    blocked = page.js("""(async () => { let worst = 0, last = performance.now(); let running = true;
        const tick = () => { const now = performance.now(); worst = Math.max(worst, now - last); last = now; if (running) requestAnimationFrame(tick); };
        requestAnimationFrame(tick); byText('Load earlier output').click();
        const before = q('.log-view').innerText.length; while (q('.log-view').innerText.length === before) await new Promise((r) => setTimeout(r, 10));
        await new Promise((r) => setTimeout(r, 100)); running = false; return worst; })()""")
    env.timings["load_earlier_longest_frame_ms"] = round(blocked, 1)
    env.check("loading earlier output keeps frames under 200 ms", blocked < 200, f"{blocked:.0f} ms")
    with (big / "ui-run.log").open("a", encoding="utf-8", newline="\n") as stream:
        stream.write("APPENDED WHILE WATCHING\n")
    position = page.js("q('.log-view').scrollTop")
    env.expect("output appended to the file is loaded without reloading", "q('.log-view').textContent.includes('APPENDED WHILE WATCHING')", 6)
    env.check("a reader who scrolled up is not pulled to the end", page.js("q('.log-view').scrollTop") == position and page.js("q('.log-toolbar .switch').checked") is False)
    page.js("(q('.log-toolbar .switch').click(), true)")
    env.expect("turning Follow on jumps to the newest output", "q('.log-view').scrollHeight - q('.log-view').scrollTop - q('.log-view').clientHeight < 24")
    env.shot("task-logs-large")

    # Switching files while a request is unanswered: a late answer never reaches the view of another file.
    hold = """(() => { const real = window.fetch;
        window.fetch = (...args) => { window.fetch = real; const answer = real.apply(window, args);
          return new Promise((resolve, reject) => { window.releaseHeld = () => answer.then(resolve, reject); }); };
        %s; const held = window.fetch === real; window.fetch = real; return held; })()"""
    choose = "(q('.log-select').value = %s, q('.log-select').dispatchEvent(new Event('change')), true)"
    env.check("the request for earlier output is held back", page.js(hold % "byText('Load earlier output').click()"))
    page.js(choose % json.dumps("iteration-1/developer.log"))
    env.expect("another log file opens while that request is unanswered", "q('.log-view').textContent.includes('ONLY IN THE OTHER LOG')", 6)
    page.js("(window.releaseHeld(), new Promise((r) => setTimeout(() => r(true), 400)))")
    shown = page.js("[qa('.log-chunk').map((part) => part.textContent).join(''), q('.log-info').textContent, byText('Load earlier output') ? 'offered' : 'not offered']")
    env.check("a late answer for the previous file is not drawn into the file now shown",
              shown == ["ONLY IN THE OTHER LOG\n", "22 B", "not offered"], str(shown)[:300])
    env.check("the request that opens a log is held back", page.js(hold % (choose % json.dumps("run"))))
    with (big / "ui-run.log").open("a", encoding="utf-8", newline="\n") as stream:
        stream.write("APPENDED WHILE OPENING\n")
    time.sleep(3)
    shown = page.js("q('.log-view').textContent")
    env.check("nothing else is read into the view while a log is still opening", shown == "Loading…", f"{len(shown)} characters: {shown[:120]}")
    page.js("(window.releaseHeld(), true)")
    env.expect("the log then opens at its end and catches up", "q('.log-view').textContent.includes('APPENDED WHILE OPENING')", 8)
    drawn = page.js("q('.log-view').textContent.length")
    env.check("and still draws only its tail", drawn < 400_000 and not page.js("q('.log-view').textContent.includes('FIRST LINE OF THE LOG')"), f"{drawn} characters")
    before = page.js("q('.log-view').textContent.length")
    page.click(text="Load earlier output")
    env.expect("earlier output can be loaded again after the switch", f"q('.log-view').textContent.length > {before}", 6)

    # Keyboard and focus.
    env.go("")
    page.wait("Boolean(q('.hero'))", 8, "the dashboard")
    page.press("k", modifiers=2)
    env.expect("Ctrl+K opens the command palette", "Boolean(q('.palette')) && document.activeElement === q('.palette-input')")
    page.call("Input.insertText", {"text": "go to settings"})
    page.press("Enter")
    env.expect("the palette navigates with the keyboard", "location.hash.startsWith('#/settings') && !q('.palette')")
    env.go("projects")
    page.wait("Boolean(byText('Add project'))", 8, "the projects page")
    page.js("(byText('Add project', '.page-head button').focus(), byText('Add project', '.page-head button').click(), true)")
    page.wait("Boolean(q('.dialog'))", 5, "the dialog")
    env.check("a dialog takes the focus", page.js("q('.dialog').contains(document.activeElement)"))
    for _ in range(14):
        page.press("Tab")
    env.check("Tab stays inside an open dialog", page.js("q('.dialog').contains(document.activeElement)"))
    page.press("Escape")
    env.expect("Escape closes the dialog and returns the focus to its opener", "!q('.dialog') && document.activeElement === byText('Add project', '.page-head button')")
    env.go(f"tasks/{project_id}/T-000000000002")
    page.wait("Boolean(q('[role=tablist]'))", 8, "the task tabs")
    page.js("(q('[role=tab][aria-selected=true]').focus(), true)")
    page.press("ArrowRight")
    env.expect("arrow keys move between tabs", "q('[role=tab][aria-selected=true]').textContent.includes('Verification') && document.activeElement === q('[role=tab][aria-selected=true]')")

    # Accessible names, landmarks, responsive layout and themes on every page.
    routes = ["", "tasks", f"tasks/{project_id}/T-000000000002", f"tasks/{project_id}/T-000000000002/verification",
              f"tasks/{project_id}/T-000000000002/activity",
              f"tasks/{project_id}/T-000000000002/live", f"tasks/{project_id}/{seeded_live}/live", "new", "projects",
              "settings/global/general", "settings/global/agents", f"settings/{project_id}/workflow", f"settings/{project_id}/tests",
              f"settings/{project_id}/recovery", f"settings/{project_id}/rag", f"settings/{project_id}/advanced", "about", "welcome"]
    unnamed = """qa('button, a[href], input, select, textarea').filter(visible).filter((el) => {
        const label = el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') || el.textContent.trim() || el.getAttribute('title')
          || (el.id && q(`label[for="${el.id}"]`)?.textContent.trim()) || el.closest('label')?.textContent.trim() || el.getAttribute('placeholder');
        return !label; }).map((el) => el.outerHTML.slice(0, 120))"""
    overflow = """(() => { const view = q('.view') || document.documentElement; const wide = qa('.view *').filter(visible).filter((el) => {
        const box = el.getBoundingClientRect(); return box.right > innerWidth + 1 && !el.closest('.log-view, .diff-body, pre, .tabs, .task-filters, .settings-nav, .wizard-steps'); });
        return { page: document.documentElement.scrollWidth - innerWidth, view: view.scrollWidth - view.clientWidth, wide: wide.slice(0, 3).map((el) => el.className || el.tagName) }; })()"""
    failures, missing = [], []
    for width, height in ((1440, 900), (1024, 768), (820, 1180), (480, 860)):
        page.viewport(width, height)
        for route in routes:
            env.go(route)
            time.sleep(0.25)
            found = page.js(overflow)
            if found["page"] > 1 or found["view"] > 1 or found["wide"]:
                failures.append(f"{width}px #{route}: {found}")
            if width in (1440, 480):
                names = page.js(unnamed)
                if names:
                    missing.append(f"{width}px #{route}: {names[:2]}")
            if env.shots and route in ("", f"tasks/{project_id}/T-000000000002", f"tasks/{project_id}/{seeded_live}/live", "new",
                                       f"settings/{project_id}/tests", "projects"):
                env.shot(f"responsive-{width}-{(route or 'home').replace('/', '-')[:40]}")
    env.check("no page overflows horizontally from 1440 px down to 480 px", not failures, "; ".join(failures)[:700])
    env.check("every control has an accessible name", not missing, "; ".join(missing)[:700])
    page.viewport(480, 860)
    env.go("")
    env.expect("on a narrow window the sidebar becomes a drawer behind a menu button", "visible(q('.menu-btn')) && q('.sidebar').getBoundingClientRect().right <= 0")
    page.click(".menu-btn")
    env.expect("the menu button opens the navigation drawer", "q('.sidebar').getBoundingClientRect().left === 0")
    page.js("byText('Tasks', '.sidebar .nav-item').click()")
    env.expect("choosing a destination closes the drawer", "location.hash.startsWith('#/tasks') && q('.sidebar').getBoundingClientRect().right <= 0")
    page.viewport(1440, 900)
    env.go("")
    page.wait("Boolean(q('.hero'))", 8, "the dashboard")
    landmarks = page.js("[Boolean(q('main#main')), Boolean(q('nav[aria-label]')), Boolean(q('.skip-link')), qa('img').every((img) => img.hasAttribute('alt')), document.documentElement.lang === 'en', qa('h1').filter(visible).length === 1]")
    env.check("landmarks, a skip link, image alternatives, the language and one heading are present", all(landmarks), str(landmarks))
    page.click(".collapse-btn")
    env.expect("the sidebar collapses to a rail and keeps its names for assistive technology", "q('.shell').classList.contains('collapsed') && q('.sidebar').getBoundingClientRect().width < 80 && qa('.sidebar .nav-item').every((item) => item.textContent.trim())")
    page.click(".collapse-btn")
    page.js("(byText('Switch theme', '.icon-btn') || q('.side-tools .icon-btn')).click()")
    env.expect("the light theme can be switched on", "document.documentElement.dataset.theme === 'light'", 5)
    contrast = page.js("""(() => { const lum = (c) => { const v = c.match(/[\\d.]+/g).slice(0, 3).map((n) => n / 255).map((n) => n <= .03928 ? n / 12.92 : ((n + .055) / 1.055) ** 2.4); return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]; };
        const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m); return (x + .05) / (y + .05); };
        const body = getComputedStyle(document.body); const muted = getComputedStyle(q('.stat-hint'));
        return [ratio(body.color, body.backgroundColor), ratio(muted.color, getComputedStyle(q('.stat')).backgroundColor)]; })()""")
    env.check("light theme text contrast meets WCAG AA", contrast[0] >= 7 and contrast[1] >= 4.5, str(contrast))
    env.shot("home-light")
    page.js("q('.side-tools .icon-btn').click()")
    env.expect("and back to the dark theme", "document.documentElement.dataset.theme === 'dark'", 5)
    contrast = page.js("""(() => { const lum = (c) => { const v = c.match(/[\\d.]+/g).slice(0, 3).map((n) => n / 255).map((n) => n <= .03928 ? n / 12.92 : ((n + .055) / 1.055) ** 2.4); return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]; };
        const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m); return (x + .05) / (y + .05); };
        const body = getComputedStyle(document.body); const muted = getComputedStyle(q('.stat-hint'));
        return [ratio(body.color, body.backgroundColor), ratio(muted.color, getComputedStyle(q('.stat')).backgroundColor)]; })()""")
    env.check("dark theme text contrast meets WCAG AA", contrast[0] >= 7 and contrast[1] >= 4.5, str(contrast))
    page.reduced_motion(True)
    env.go("about")
    time.sleep(0.3)
    still = page.js("qa('.rondo, .dot.live, .rondo-face').every((el) => parseFloat(getComputedStyle(el).animationDuration) < 0.01)")
    env.check("animations are switched off when reduced motion is requested", still)
    page.reduced_motion(False)

    # Errors are shown, not swallowed.
    env.go(f"tasks/{project_id}/T-ffffffffffff")
    env.expect("an unknown task explains itself", "q('.view').innerText.includes('does not exist')", 8)
    env.go("nowhere")
    env.expect("an unknown address has its own page", "q('.view').innerText.includes('Page not found')")
    bad = env.api("POST", f"/api/projects/{project_id}/tasks", {"title": "x", "description": "y", "developer": "gpt", "reviewer": "codex"})
    env.check("invalid input is rejected with a uniform error", bad[0] == 400 and bad[1]["code"] == "invalid" and "claude, codex" in bad[1]["error"], str(bad))
    env.clean_console("quality", allow=("status of 400", "status of 404", "net::ERR"))
    env.stop()


def scenario_live(env: Env) -> None:
    """Live Activity: agent output on the page while the agent runs; disconnect, reconnect, reload, fallback."""
    page = env.page
    if not (env.home / "projects.json").exists():
        scenario_wizard(env)
    server = env.start()
    env.open()
    port, token = server.server_address[1], server.token
    env.control(mode="ok", develop_seconds=20, review_seconds=5, messages=60, stream=True)
    task_id = env.new_task("Watched live")
    home = env.project_home("alpha")
    path = home / "tasks" / task_id
    project_id = page.js("location.hash.split('/')[2]")
    route = f"tasks/{project_id}/{task_id}/live"
    before = len(env.calls())

    def journal(kind: str | None = None, role: str | None = None) -> list[dict]:
        file = path / "activity.jsonl"
        if not file.exists():
            return []
        events = [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()[1:]]
        return [event for event in events if (kind is None or event["type"] == kind) and (role is None or event["role"] == role)]

    shown = "qa('.act-row[data-kind=message] .act-text').map((e) => e.textContent)"
    page.click(text="Live Activity", selector="[role=tab]")
    env.expect("the Live Activity tab says that nothing was recorded yet", "Boolean(q('.act-view')) && q('.tab-panel').innerText.includes('No live activity recorded yet')", 8)
    env.check("no activity is shown before any exists", page.js("qa('.act-row').length") == 0 and not (path / "activity.jsonl").exists())
    env.expect("Rondo is idle while nothing runs", "Boolean(q('.act-now .rondo-face')) && !q('.act-now .mood-bob')")
    # When each row first appears on the page, on the same clock the scripted CLI stamps its output with.
    page.js("""(window.liveSeen = {}, new MutationObserver(() => { for (const el of qa('.act-row[data-kind=message] .act-text'))
        if (!(el.textContent in window.liveSeen)) window.liveSeen[el.textContent] = Date.now(); }).observe(q('.act-list'), { childList: true, subtree: true }), true)""")
    env.run_task()
    env.expect("the first agent message appears on the page", "qa('.act-row[data-kind=message]').length >= 1", 12)
    state = read_json(path / "state.json")
    env.check("and the agent process was still running when it did", state["status"] == "running" and state["phase"] == "develop"
              and not (path / "handoff.md").exists()
              and any(file.name == "developer.active-process.json" for file in runfiles.process_files(path / "runs")),
              json.dumps(state)[:300])
    env.expect("the view names the agent, its role and the iteration", "q('.act-now-who').innerText.includes('Claude · developer · iteration 1 of ')", 8)
    env.expect("and says what it is doing, from the latest event", "q('.act-now-doing').innerText.trim().length > 0 && !q('.act-now-doing').innerText.includes('Nothing has been recorded')")
    first = page.js("q('.act-clock') ? q('.act-clock').textContent : ''")
    time.sleep(1.4)
    second = page.js("q('.act-clock') ? q('.act-clock').textContent : ''")
    env.check("the elapsed time of the step advances", "elapsed" in first and first != second, f"{first!r} -> {second!r}")
    env.expect("Rondo shows the working mood of a verified running task", "Boolean(q('.act-now .rondo-face.mood-bob')) && q('.act-now img').getAttribute('src') === '/assets/rondo-head.webp'")
    env.expect("the connection of the view is shown as live", "q('.log-toolbar .badge').textContent.includes('Live')")
    env.shot("live-running")

    # Rows are added one by one: an existing row, an opened detail and the focus are left alone.
    env.expect("a long message offers its full text", "Boolean(q('.act-more'))", 8)
    page.js("(qa('.act-row')[0].dataset.mark = 'kept', q('.act-more').open = true, q('.act-more').dataset.mark = 'opened', q('.act-filter').focus(), true)")
    count = page.js("qa('.act-row').length")
    env.expect("more rows arrive", f"qa('.act-row').length >= {count + 4}", 8)
    env.check("rows already on the page were not rebuilt", page.js("qa('.act-row')[0].dataset.mark === 'kept' && q('.act-more[data-mark=opened]').open === true"))
    env.check("the keyboard focus stayed where it was", page.js("document.activeElement === q('.act-filter')"))
    env.check("agent text is inserted as text, never as markup", page.js("!q('.act-view img') && !q('.act-view b') && q('.act-view').textContent.includes('<img src=x onerror=')"))

    # Following the newest row, and not following.
    env.expect("the list grows beyond its window", "q('.act-view').scrollHeight > q('.act-view').clientHeight + 120", 10)
    env.expect("with Follow on the newest row stays in sight", "q('.act-view').scrollHeight - q('.act-view').scrollTop - q('.act-view').clientHeight < 40", 4)
    page.js("(q('.act-view').scrollTop = 0, true)")
    env.expect("scrolling up turns Follow off", "q('.log-toolbar .switch').checked === false", 4)
    count = page.js("qa('.act-row').length")
    env.expect("rows keep arriving", f"qa('.act-row').length >= {count + 3}", 8)
    env.check("a reader who scrolled up is not pulled down", page.js("q('.act-view').scrollTop") == 0)
    page.js("(q('.log-toolbar .switch').click(), true)")
    env.expect("turning Follow on returns to the newest row", "q('.act-view').scrollHeight - q('.act-view').scrollTop - q('.act-view').clientHeight < 40", 4)

    # The interface goes away in the middle of the run and comes back.
    stopped_at = time.time()
    runs = env.stop()
    env.check("the run continues without the interface", len(runs.active) == 1 and runs.active[0].poll() is None)
    env.expect("the view says that it lost its connection", "['Reconnecting', 'Offline'].some((word) => q('.log-toolbar .badge').textContent.includes(word))", 15)
    on_page = len(page.js(shown))
    recorded = len(journal("message", "developer"))
    deadline = time.monotonic() + 10
    while len(journal("message", "developer")) < recorded + 4 and time.monotonic() < deadline:
        time.sleep(0.05)
    env.check("the agent keeps working and its activity keeps being recorded", len(journal("message", "developer")) >= recorded + 4)
    env.check("while disconnected the page adds nothing of its own", len(page.js(shown)) == on_page, f"{len(page.js(shown))} rows, {on_page} before")
    env.start(port=port, token=token)
    env.expect("after the interface is back the view is live again", "q('.log-toolbar .badge').textContent.includes('Live')", 20)
    env.expect("and catches up with what was recorded meanwhile", f"qa('.act-row[data-kind=message]').length >= {recorded + 4}", 10)

    # The reviewer says APPROVED while it works: that is not a verdict.
    env.wait_state(path, lambda s: s["phase"] == "review" and any(e["event"] == "review_started" for e in s["history"]), 40)
    env.expect("the reviewer's activity appears while it works", "q('.act-now-who').innerText.includes('Codex · reviewer')", 10)
    env.expect("its early answer is shown as withheld", "q('.act-view').innerText.includes('counts only after PatchRondo has validated')", 10)
    state = read_json(path / "state.json")
    during = page.js("[q('.act-view').innerText.includes('APPROVED'), q('.task-head').innerText.includes('Done'), q('.workflow').innerText]")
    env.check("nothing on the page or on disk says approved while the reviewer is still running", state["status"] == "running" and state["review"] is None
              and during[0] is False and during[1] is False, f"{state['status']} {state['review']} {during}")
    done = env.wait_state(path, lambda s: s["status"] == "done", 40)
    env.expect("the page then shows the verified result", "q('.task-head').innerText.includes('Done')", 8)
    env.check("the task ended as it does without live activity", done["review"]["verdict"] == "APPROVED" and [t["status"] for t in done["tests"]] == ["passed"]
              and "Created `feature.txt`" in (path / "handoff.md").read_text(encoding="utf-8"))
    env.check("one developer and one reviewer call were made", [c["role"] for c in env.calls()[before:]] == ["developer", "reviewer"], str(env.calls()[before:]))
    expected = [event["text"].split("\n")[0] for event in journal("message")]
    try:
        page.wait(f"{shown}.length === {len(expected)}", 10, "every recorded message")
    except browser.BrowserError:
        pass  # the check below reports what the page shows
    env.check("every recorded message is on the page once, in order, across the disconnection", page.js(shown) == expected,
              f"page {len(page.js(shown))}, journal {len(expected)}")
    text = page.js("q('.act-view').textContent")  # rows scrolled out of view are skipped by layout, not removed
    words = ("Write · feature.txt", "Wrote feature.txt", "passed · exit 0", "Development step returned", "Test run finished",
             "Review step returned")
    env.check("tool use, file changes, tests and the end of each step are shown", all(word in text for word in words),
              "missing: " + ", ".join(word for word in words if word not in text))
    env.expect("a finished task shows no step as running", "!q('.act-row .badge.tone-accent') && q('.act-now-who').innerText.includes('No step is running')")
    env.expect("Rondo celebrates only now", "Boolean(q('.act-now .rondo-face.mood-hop'))")
    env.shot("live-done")

    # Timeliness, for the messages printed while the page was connected.
    emitted = {entry["text"].split("\n")[0]: entry["at"] for entry in env.emitted() if entry["at"] < stopped_at - 0.5}
    seen = page.js("window.liveSeen")
    delays = [seen[name] / 1000 - at for name, at in emitted.items() if name in seen]
    env.timings["live_event_to_page_seconds_max"] = round(max(delays), 3) if delays else None
    env.check("activity reached the page within a second of being printed", len(delays) >= 8 and max(delays) < 1.0,
              f"{len(delays)} measured, max {max(delays) if delays else None}")

    # Nothing private anywhere: not on the page, not in the journal, not in the saved transcripts.
    # Flat while execution is off (this scenario), one folder per attempt when it is on.
    files = [path / "activity.jsonl", *path.glob("runs/iteration-*/*.stdout.log"),
             *path.glob("runs/iteration-*/*/attempt-*/*.stdout.log")]
    env.check("internal reasoning is neither shown nor saved", "PRIVATE-REASONING" not in page.js("document.body.textContent")
              and all("PRIVATE-REASONING" not in file.read_text(encoding="utf-8") for file in files) and len(files) == 3)

    # Filters hide rows without rebuilding them; the full logs stay one click away.
    page.js("(q('.act-filter').value = 'message', q('.act-filter').dispatchEvent(new Event('change')), true)")
    env.check("a filter shows one kind of row", page.js("qa('.act-row').filter(visible).length > 0 && qa('.act-row').filter(visible).every((row) => row.dataset.kind === 'message') && qa('.act-row')[0].dataset.mark === 'kept'"))
    page.js("(q('.act-filter').value = 'all', q('.act-filter').dispatchEvent(new Event('change')), true)")
    page.reduced_motion(True)
    time.sleep(0.2)
    env.check("motion in the view stops under reduced motion", page.js("qa('.act-now .rondo-face, .log-toolbar .dot').every((el) => parseFloat(getComputedStyle(el).animationDuration) < 0.01)"))
    page.reduced_motion(False)

    # A new page, as after restarting the interface: the earlier activity is there, once.
    env.open(route)
    env.expect("after reopening, the recorded activity is shown again", f"{shown}.length === {len(expected)}", 12)
    env.check("in the same order and without duplicates", page.js(shown) == expected)
    env.expect("and the view is ready for new events", "q('.log-toolbar .badge').textContent.includes('Live')", 8)
    page.click(text="Full logs")
    env.expect("the full logs are one click away", "location.hash.endsWith('/logs') && Boolean(q('.log-view'))", 8)
    env.check("the transcript of each step is listed there", page.js("qa('.log-select option').some((o) => o.value.includes('developer.stdout.log'))"))

    # A long journal: only its end is loaded; earlier pages on request.
    long_id, _ = create_task(home, title="Long journal", description="Seeded", acceptance=[], developer="claude", reviewer="codex")
    writer = activity.Journal(home / "tasks" / long_id, iteration=1, role="developer", provider="claude")
    writer.emit("status", status="started")
    for index in range(700):
        writer.emit("message", text=f"seeded message {index}")
    writer.close()
    env.go(f"tasks/{project_id}/{long_id}/live")
    env.expect("a long journal opens at its end", "qa('.act-row').length > 0 && q('.act-view').innerText.includes('seeded message 699')", 10)
    loaded = page.js("qa('.act-row').length")
    env.check("only the end of a long journal is loaded", loaded <= 210 and page.js("!q('.act-view').innerText.includes('seeded message 0\\n')"), str(loaded))
    env.check("no step is claimed to be running for a task that is not", page.js("q('.act-now-doing').innerText.includes('has no recorded end') && !q('.act-now .mood-bob')"))
    page.click(text="Load earlier activity")
    env.expect("earlier activity is loaded on request", f"qa('.act-row').length > {loaded}", 8)
    for _ in range(6):
        if page.js("!byText('Load earlier activity')"):
            break
        page.click(text="Load earlier activity")
        time.sleep(0.4)
    rows = page.js(shown)
    env.check("the whole journal can be paged through, in order and once", rows == [f"seeded message {index}" for index in range(700)], f"{len(rows)} rows")

    # A CLI that does not accept the streaming options: the run works, and the view says why it is silent.
    env.control(mode="ok", develop_seconds=0.4, review_seconds=0.4, messages=3, stream=False)
    silent = env.new_task("No stream")
    before = len(env.calls())
    env.run_task()
    quiet = env.wait_state(home / "tasks" / silent, lambda s: s["status"] == "done", 40)
    env.check("without streaming the task still completes", quiet["review"]["verdict"] == "APPROVED")
    page.click(text="Live Activity", selector="[role=tab]")
    env.expect("the view says that this CLI gave no live activity", "q('.act-view').innerText.includes('did not accept the options for live activity')", 10)
    env.check("and shows no agent activity that was not recorded", page.js("qa('.act-row[data-kind=message], .act-row[data-kind=tool]').length") == 0)
    env.check("the refused start made no model call of its own", [(c["role"], c["live"]) for c in env.calls()[before:]] == [
        ("developer", True), ("developer", False), ("reviewer", True), ("reviewer", False)], str(env.calls()[before:]))
    env.control(mode="ok", stream=True, messages=3)
    env.clean_console("live", allow=("Failed to load resource", "net::ERR", "Failed to fetch"))
    runs.active[0].wait(20)
    env.stop()


class ScriptedLists:
    """Stands in for the access control lists: unreadable folders that a repair fixes, or does not."""
    AVAILABLE = True

    def __init__(self):
        self.status, self.fixable, self.repairs = "missing", False, 0

    def inspect(self, home, worktree, sid=None):
        return {"status": self.status, "reason": None, "sid": "S-1-5-21-0-0-0-1001", "folders": [
            {"path": str(Path(home) / "worktrees"), "role": "container", "access": self.status, "protected": True,
             "sddl": f"D:P({self.status})", "owner": None}]}

    def repair(self, home, worktree, sid=None):
        self.repairs += 1
        change = {"path": str(Path(home) / "worktrees"), "role": "container", "previous_sddl": "D:P(missing)",
                  "previous_protected": True, "added": "allow the current user read+execute"}
        if not self.fixable:
            return {"changed": [change], "restored": True, "error": "[WinError 5] Access is denied", "status": "missing"}
        self.status = "granted"
        return {"changed": [change], "restored": False, "error": None, "status": "granted"}


class NoSandbox:
    """The sandbox self-check is not available to this driver: it would start a real CLI."""

    def identity(self):
        return None

    def unavailable(self, cwd):
        return "Not probed by the browser check"


def scenario_start(env: Env) -> None:
    """One description and one press start a task; preparation, the test consent and a guided repair on the page."""
    page = env.page
    repo = make_repo(env.root / "zero")
    env.start()
    env.open()
    page.take_problems()  # what the page of the previous, stopped server logged while it was being replaced
    status, project = env.api("POST", "/api/projects", {"path": str(repo), "name": "zero"})
    env.check("a new project starts with tests disabled and untrusted", status == 201 and project["config"]["tests_enabled"] is False
              and project["config"]["trust_acknowledged"] is False, str(project))
    env.api("PATCH", "/api/settings", {"selected_project": project["id"], "onboarding_completed": True})
    home = Path(project["home"])
    env.go("")
    env.expect("the dashboard offers one box and one button to start", "Boolean(q('.composer textarea')) && Boolean(byText('Start task', '.composer button'))")
    env.expect("the roles default to Claude developing and Codex reviewing", "qa('.composer .role-select').map((s) => s.value).join() === 'claude,codex'")
    env.expect("the environment indicator says the computer is ready", "q('.composer-status').innerText.includes('Ready')")
    env.check("advanced options are one link away, not in the way", page.js("Boolean(byText('More options', '.composer a')) && !q('.composer details')"))
    env.shot("home-start")
    before = len(env.calls())
    page.click(text="Start task", selector=".composer button")
    env.expect("an empty description is refused on the page", "q('.composer .form-error').innerText.includes('Describe')")
    env.check("nothing was created for it", not list((home / "tasks").glob("T-*")))
    env.control(mode="ok", develop_seconds=1.0, review_seconds=0.6)
    page.fill(".composer textarea", "Create feature.txt containing the word good.")
    page.js("(byText('Start task', '.composer button').click(), byText('Start task', '.composer button').click(), true)")  # a double press
    env.expect("one press opens the task and starts it, with no further dialog", "location.hash.startsWith('#/tasks/P-') && !q('.dialog')", 15)
    task_id = page.js("location.hash.split('/')[3].split('?')[0]")
    path = home / "tasks" / task_id
    env.check("a double press created one task", [item.name for item in (home / "tasks").glob("T-*")] == [task_id])
    env.expect("the workflow starts with the preparation PatchRondo does itself", "qa('.workflow-label')[0].textContent === 'Prepare' && qa('.workflow-label').length === 6")
    env.expect("the page shows the run without a reload", "q('.task-head').innerText.includes('Running') || q('.task-head').innerText.includes('Paused')", 15)
    paused = env.wait_state(path, lambda s: s["status"] == "paused", 60)
    env.check("the task was developed, then stopped at the test consent before any review",
              paused["last_error"]["kind"] == "tests_disabled" and [c["role"] for c in env.calls()[before:]] == ["developer"],
              f"{paused['last_error']} {env.calls()[before:]}")
    env.check("the environment check of the run is saved as ready", paused["environment"]["status"] == "ready", str(paused["environment"]))
    env.check("starting did not enable or trust the tests", config(home)["tests"] == {"enabled": False, "trust_acknowledged": False, "commands": []},
              str(config(home)["tests"]))
    env.expect("the preparation step is shown as done", "qa('.workflow-step')[0].classList.contains('done')", 8)
    env.expect("the page asks for the test consent in plain words", "Boolean(q('.consent')) && q('.consent').innerText.includes('Allow this project') && q('.consent').innerText.includes('never starts them by itself')", 8)
    env.expect("Rondo says why it waits", "q('.rondo-note').innerText.includes('never run them without your say-so')")
    env.shot("task-consent")
    # No tests yet: the developer is asked to write them, after a confirmation, and nothing is enabled by it.
    proposed = join_command([sys.executable, "-B", "-m", "unittest"])
    env.control(test_command=proposed)
    page.click(text="Ask Claude to write tests")
    env.expect("asking for tests says it is a real call before anything starts",
               "Boolean(q('.dialog')) && q('.dialog').innerText.includes('uses your plan') && q('.dialog').innerText.includes('Nothing runs')", 5)
    env.check("nothing was called before the confirmation", [c["role"] for c in env.calls()[before:]] == ["developer"])
    page.click(text="Write tests", selector=".dialog button")
    drafted = env.wait_state(path, lambda s: (s.get("test_draft") or {}).get("status") in {"completed", "failed"}, 60)
    env.check("the developer wrote tests while the task kept waiting for the consent",
              drafted["test_draft"]["status"] == "completed" and drafted["test_draft"]["files"] == ["test_feature.py"]
              and drafted["status"] == "paused" and drafted["last_error"]["kind"] == "tests_disabled", str(drafted.get("test_draft")))
    env.check("writing tests enabled nothing", config(home)["tests"] == {"enabled": False, "trust_acknowledged": False, "commands": []})
    env.expect("the consent card shows what was written and puts the proposed command in the field",
               f"Boolean(q('.consent .test-draft')) && q('.consent .test-draft').innerText.includes('test_feature.py') && q('.consent textarea').value === {json.dumps(proposed)}", 15)
    env.shot("task-consent-drafted")
    page.fill(".consent textarea", join_command([sys.executable, "-c", TEST_CODE]) + "\n" + proposed)
    page.click(text="Allow tests and resume")
    env.expect("the consent is refused without the explicit tick", "q('.consent .form-error').innerText.includes('Tick the box')")
    env.check("and nothing was enabled by that press", config(home)["tests"]["enabled"] is False)
    page.click(".consent input[type=checkbox]")
    page.click(text="Allow tests and resume")
    done = env.wait_state(path, lambda s: s["status"] == "done", 60)
    env.check("the explicit consent saved the typed commands, enabled and trusted",
              config(home)["tests"] == {"enabled": True, "trust_acknowledged": True,
                                        "commands": [[sys.executable, "-c", TEST_CODE], [sys.executable, "-B", "-m", "unittest"]]}, str(config(home)["tests"]))
    env.check("the resumed run ran the tests, the written ones included, and finished", [test["status"] for test in done["tests"]] == ["passed", "passed"],
              str(done["tests"]))
    env.check("the developer was called again only to write tests, and the reviewer once after the consent",
              [c["role"] for c in env.calls()[before:]] == ["developer", "developer", "reviewer"], str(env.calls()[before:]))
    env.expect("the page shows Done without a reload", "q('.task-head').innerText.includes('Done') && qa('.workflow-step').every((step) => step.classList.contains('done'))", 10)
    env.shot("task-started-done")
    # The written tests belong to that task's copy: the next tasks of this project run the first command only
    # (`unittest` with no test to find fails on Python 3.12 and later).
    env.api("PATCH", f"/api/projects/{project['id']}/config",
            {"tests": {"enabled": True, "trust_acknowledged": True, "commands": [join_command([sys.executable, "-c", TEST_CODE])]}})

    # A problem found while preparing: one sentence, one button, and the details only on request.
    lists = ScriptedLists()
    env.server.app.environment = environment.Manager(sandbox=NoSandbox(), check_cli=lambda name, cwd=None: PROVIDERS[name], acl=lists)
    # This manager has only fixture dependencies and exercises the ACL repair card.
    env.server.app.environment._isolation = lambda _provider: None
    status, created = env.api("POST", f"/api/projects/{project['id']}/tasks", {
        "title": "Needs a repair", "description": "Create feature.txt containing the word good.", "developer": "claude", "reviewer": "codex"})
    second = home / "tasks" / created["id"]
    state = read_json(second / "state.json")
    state.update(status="paused", last_error={"kind": "sandbox_access_denied", "source": "environment", "provider": "codex",
                                              "message": "Codex cannot read the copy of the project prepared for this task.",
                                              "at": state["created_at"]},
                 environment={"version": 1, "status": "repairable", "checked_at": state["created_at"], "live": True, "signature": None,
                              "error_kind": "sandbox_access_denied", "cause": "acl_missing_read", "provider": "codex", "repair": "acl",
                              "message": "Codex cannot read the copy of the project prepared for this task.",
                              "repair_available": True, "repair_applied": False, "requires_user_action": True, "attempts": 1,
                              "checks": [{"id": "acl.worktree", "stage": "sandbox", "status": "failed", "label": "The task folder is readable by the reviewer",
                                          "detail": "container: missing. No access entry lets the reviewer's restricted token read these folders"}],
                              "repairs": [{"repair": "acl", "at": state["created_at"], "outcome": "rolled_back", "restored": True,
                                           "error": "[WinError 5] Access is denied", "changed": []}]})
    save_json(second / "state.json", state)
    calls = len(env.calls())
    env.go(f"tasks/{project['id']}/{created['id']}")
    env.expect("a preparation problem is explained in plain words", "Boolean(q('.callout')) && q('.task-overview').innerText.includes('Codex cannot read the project yet')", 10)
    env.expect("exactly one action is offered for it", "Boolean(byText('Repair automatically', '.callout button')) && qa('.callout button.primary').length === 1")
    shown = page.js("q('.task-overview .stack').innerText + q('.rondo-note').innerText")
    env.check("no system error, command or permission jargon is on the main screen",
              not any(word in shown for word in ("WinError", "PermissionError", "icacls", "PowerShell", "SDDL", "Traceback", "restricted token")), shown[:600])
    env.check("the details are there, closed", page.js("Boolean(q('details.technical')) && q('details.technical').open === false"))
    env.expect("the workflow shows the task held at preparation", "qa('.workflow-step')[0].classList.contains('paused') && qa('.workflow-step')[1].classList.contains('pending')")
    env.shot("task-repair")
    page.click(text="Repair automatically")
    env.expect("a repair that does not work says so and keeps the action", "qa('.toast').some((t) => t.innerText.includes('did not work')) && Boolean(byText('Repair automatically', '.callout button'))", 15)
    saved = read_json(second / "state.json")
    env.check("the button really ran the repair and the check, and the task stayed recoverable",
              lists.repairs == 1 and saved["status"] == "paused" and saved["environment"]["status"] == "repairable"
              and [entry["event"] for entry in saved["history"]][-2:] == ["environment_repaired", "environment_blocked"], str(saved["history"]))
    env.check("no agent was called for the check or the repair", len(env.calls()) == calls)
    page.click("details.technical summary")
    env.expect("the technical details name the failed check on request", "q('details.technical').open && q('details.technical').innerText.includes('acl.worktree')")
    lists.fixable = True
    page.click(text="Repair automatically")
    finished = env.wait_state(second, lambda s: s["status"] == "done", 60)
    env.check("the repair succeeded, was checked again and the task resumed by itself",
              lists.repairs == 2 and "environment_repaired" in [entry["event"] for entry in finished["history"]]
              and [c["role"] for c in env.calls()[calls:]] == ["developer", "reviewer"], str(env.calls()[calls:]))
    env.expect("the page follows to Done", "q('.task-head').innerText.includes('Done')", 10)
    env.clean_console("start")
    env.stop()


def scenario_agents(env: Env) -> None:
    """Choose model and options for each role on the Agents page; a task started afterwards really runs with them."""
    page = env.page
    repo = make_repo(env.root / "tuned")
    # What the scripted CLIs "offer": options from their help and, for Codex, a model catalog. `--profile` is left out,
    # as in a CLI version that does not have it.
    offered = {"claude": {"flags": ["--model", "--effort", "--fallback-model", "--permission-mode", "--tools", "--allowedTools", "--disallowedTools",
                                    "--add-dir", "--mcp-config", "--max-budget-usd", "--append-system-prompt", "--no-session-persistence", "--output-format"]},
               "codex": {"flags": ["--model", "--config", "--sandbox", "--ask-for-approval", "--add-dir", "--ephemeral", "--json", "--ignore-user-config"],
                         "models_source": "cli", "profiles": [], "models": [
                             {"id": "gpt-test-large", "label": "Test Large", "description": "Scripted catalog entry", "efforts": ["low", "medium", "high"], "default_effort": "medium"},
                             {"id": "gpt-test-small", "label": "Test Small", "description": "Scripted catalog entry", "efforts": ["low", "medium"], "default_effort": "low"}]}}
    statuses = {name: {**status, "capabilities": offered[name]} for name, status in PROVIDERS.items()}
    card = lambda index, selector: f"qa('.agent-card')[{index}].querySelector({json.dumps(selector)})"  # noqa: E731

    def choose(index: int, key: str, value: str) -> None:
        page.js(f"(() => {{ const el = {card(index, f'[data-key={key}]')}; el.value = {json.dumps(value)}; "
                "el.dispatchEvent(new Event('change', { bubbles: true })); return true; })()")

    def typed(index: int, key: str, value: str) -> None:
        page.js(f"(() => {{ const el = {card(index, f'[data-key={key}]')}; el.value = {json.dumps(value)}; "
                "el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); return true; })()")

    def press(index: int, text: str) -> None:
        page.js(f"(() => {{ const el = qa('button, summary', qa('.agent-card')[{index}]).find((b) => b.textContent.trim().startsWith({json.dumps(text)})); "
                "el.scrollIntoView({ block: 'center' }); el.click(); return true; })()")

    with patch("patchrondo.app.doctor.check_all", return_value=statuses):
        env.start()
        env.open()
        page.take_problems()
        status, project = env.api("POST", "/api/projects", {"path": str(repo), "name": "tuned"})
        env.api("PATCH", "/api/settings", {"selected_project": project["id"], "onboarding_completed": True})
        env.api("PATCH", f"/api/projects/{project['id']}/config", {"tests": {
            "enabled": True, "trust_acknowledged": True, "commands": [join_command([sys.executable, "-c", TEST_CODE])]}})
        home = Path(project["home"])
        store = env.home / "agents.json"
        earlier = len(env.calls())  # calls of the scenarios that ran before this one
        env.go("agents")
        env.expect("the Agents page shows one card for the developer and one for the reviewer",
                   "qa('.agent-card').length === 2 && qa('.agent-card h2').map((h) => h.textContent).join() === 'Developer,Reviewer'", 15)
        env.expect("it is a destination of the main navigation", "q('.nav-item[aria-current=page]').textContent.includes('Agents')")
        env.expect("each card shows the state of its CLI and what was read from it",
                   "qa('.agent-card .card-head .badge').every((b) => b.textContent.includes('Ready')) && q('.agent-cli').innerText.includes('options read from its help')", 15)
        env.expect("Rondo explains the page without being in the way", "q('.rondo-note').innerText.includes('Each role keeps its own model')")
        env.check("the basic choices are on the card and everything else is folded away",
                  page.js("qa('.agent-card')[0].querySelectorAll('.agent-row').length === 4 && !qa('.agent-advanced').some((d) => d.open)"))
        env.check("out of the box nothing is passed: the commands are the ones PatchRondo always ran",
                  page.js("q('.agent-command').textContent.includes('--permission-mode dontAsk') && !q('.agent-command').textContent.includes('--model')")
                  and not store.exists())
        env.shot("agents-default")

        # Developer: a preset, then a test of the form before anything is saved.
        preset = card(0, "[aria-label='Developer preset']")
        page.js(f"({preset}.querySelectorAll('[role=radio]')[3].click(), true)")  # Max quality
        env.expect("a preset fills in the model and the effort of that card only",
                   f"{card(0, '[data-key=model]')}.value === 'opus' && {card(0, '[data-key=effort]')}.value === 'high' && {card(1, '[data-key=model]')}.value === '@default'")
        env.expect("a model that is only documented is marked as not verified", f"qa('.agent-card')[0].innerText.includes('Not verified for your account')")
        env.expect("unsaved changes are said, and Apply is there", f"!{card(0, '[data-key=apply]')}.disabled && q('.rondo-note').innerText.includes('not applied yet')")
        press(0, "Test configuration")
        env.expect("Test configuration checks the form without saving it",
                   "Boolean(q('.agent-tests')) && q('.agent-tests').innerText.includes('Nothing would stop this configuration') "
                   "&& q('.agent-tests').innerText.includes('No model was called') && q('.agent-command').textContent.includes('--model opus --effort high')", 10)
        env.check("nothing was saved or started by the test", not store.exists() and len(env.calls()) == earlier)
        env.expect("the unverified model comes with the offer of a test call", "Boolean(q('.agent-tests [data-key=verify]'))")
        asked = []

        def answer(argv, cwd, **kwargs):
            asked.append(argv)
            return browser_result(0, json.dumps({"type": "result", "result": "OK"}), "")
        with patch("patchrondo.providers.execute", side_effect=answer):
            page.click(".agent-tests [data-key=verify]")
            env.expect("a real call is made only after an explicit confirmation", "Boolean(q('.dialog')) && q('.dialog').innerText.includes('uses a little of your plan')")
            env.check("nothing was called before the confirmation", not asked)
            page.js("q('.dialog .btn.primary').click()")
            env.expect("the answer of the test call is shown and remembered", f"qa('.agent-card')[0].innerText.includes('Answered a test call')", 15)
        env.check("the test call asked the chosen model for one word, with no writing tool",
                  len(asked) == 1 and asked[0][-4:] == ["--model", "opus", "--effort", "high"] and "Edit" not in " ".join(asked[0]), str(asked))
        press(0, "Apply")
        env.expect("Apply saves the developer's choices as global preferences", f"qa('.agent-card')[0].querySelector('.chip.src-global') !== null && {card(0, '[data-key=apply]')}.disabled", 10)
        env.check("they are in the workspace's agents.json and nowhere in a CLI's own files",
                  read_json(store)["settings"] == {"developer": {"claude": {"model": "opus", "effort": "high"}}}, str(read_json(store)))

        # Reviewer: a model of the CLI's catalog, the levels it offers, and what cannot be changed.
        choose(1, "model", "gpt-test-small")
        env.expect("a level the model does not offer is disabled and says why",
                   f"[...{card(1, '[data-key=effort]')}.options].some((o) => o.value === 'high' && o.disabled && o.textContent.includes('not offered by gpt-test-small'))")
        choose(1, "effort", "low")
        press(1, "Advanced")
        page.js(f"(qa('.agent-card')[1].querySelectorAll('.agent-section > summary').forEach((s) => s.click()), true)")
        env.expect("advanced settings are grouped by category with a description each",
                   "qa('.agent-card')[1].querySelectorAll('.agent-section').length >= 5 && qa('.agent-card')[1].querySelectorAll('.agent-field .field-hint').length >= 8")
        env.expect("the reviewer's sandbox stays read-only, and the page says why",
                   f"{card(1, '[data-field=sandbox] select')}.value === 'read-only' && [...{card(1, '[data-field=sandbox] select')}.options].filter((o) => o.disabled).length === 2 "
                   f"&& {card(1, '[data-field=sandbox]')}.innerText.includes('read-only by design')")
        env.expect("what the reviewer cannot have is disabled with its reason, not hidden",
                   f"{card(1, '[data-field=extra_args] textarea')}.disabled && {card(1, '[data-field=extra_args] .agent-why')}.innerText.includes('fixed')")
        env.expect("an option the installed CLI does not list is disabled with its reason",
                   f"{card(1, '[data-field=profile] input')}.disabled && {card(1, '[data-field=profile] .agent-why')}.innerText.includes('does not list --profile')")
        env.shot("agents-advanced")
        press(1, "Apply")
        env.expect("the reviewer's choices are applied", f"{card(1, '[data-key=apply]')}.disabled && {card(1, '[data-key=model]')}.value === 'gpt-test-small'", 10)

        # A wider permission needs the explicit tick; without it nothing is written.
        press(0, "Advanced")
        page.js(f"(qa('.agent-card')[0].querySelectorAll('.agent-section > summary').forEach((s) => s.click()), true)")
        typed(0, "tools", "Read\nEdit\nWrite\nBash")
        env.expect("a tool that runs commands asks for an informed consent", f"Boolean({card(0, '.agent-consent')}) && {card(0, '.agent-consent')}.innerText.includes('unsandboxed')")
        before = store.read_bytes()
        press(0, "Apply")
        env.expect("without the tick it is refused on the page", f"{card(0, '.settings-foot .form-error')}.innerText.includes('Tick')")
        env.check("and nothing was written", store.read_bytes() == before)
        refused, answer_ = env.api("PATCH", "/api/agents", {"role": "developer", "blocks": {"claude": {"tools": ["Read", "Bash"]}}})
        env.check("the backend refuses it too, whatever the page sends", refused == 400 and "risk_acknowledged" in answer_["error"], str(answer_))
        press(0, "Discard")
        env.expect("Discard goes back to what is saved", f"!{card(0, '.agent-consent')} && {card(0, '[data-key=apply]')}.disabled")

        # The project overrides one value; the page shows where each value comes from.
        page.js(f"(() => {{ const s = q('.scope select'); s.value = {json.dumps(project['id'])}; s.dispatchEvent(new Event('change', {{ bubbles: true }})); return true; }})()")
        env.expect("the project level has its own address", f"location.hash === '#/agents/{project['id']}' && qa('.agent-card').length === 2", 10)
        env.expect("it opens with the global values inherited", f"{card(0, '[data-key=model]')}.value === '@inherit'", 10)
        env.expect("and names what is inherited", f"{card(0, '[data-key=model]')}.selectedOptions[0].textContent.includes('opus')", 5)
        choose(0, "effort", "low")
        press(0, "Apply")
        env.expect("the origin of each value is visible: effort from the project, model from the global preferences",
                   f"{card(0, '[data-key=apply]')}.disabled && {card(0, '.agent-row:nth-child(4) .chip')}.textContent === 'Project' "
                   f"&& {card(0, '.agent-row:nth-child(3) .chip')}.textContent === 'Global'", 10)
        env.check("the override is in the project's own configuration", config(home).get("agent_settings") == {"developer": {"claude": {"effort": "low"}}},
                  str(config(home).get("agent_settings")))
        env.shot("agents-project")

        # Start a task: the CLIs are started with what was chosen.
        env.go("")
        page.wait("Boolean(q('.composer textarea'))", 10, "the composer")
        env.control(mode="ok", develop_seconds=0.6, review_seconds=0.4)
        before_calls = len(env.calls())
        page.fill(".composer textarea", "Create feature.txt containing the word good.")
        page.click(text="Start task", selector=".composer button")
        page.wait("location.hash.startsWith('#/tasks/P-')", 15, "the task page")
        task_id = page.js("location.hash.split('/')[3].split('?')[0]")
        path = home / "tasks" / task_id
        done = env.wait_state(path, lambda s: s["status"] == "done", 90)
        calls = {call["role"]: call["args"] for call in env.calls()[before_calls:]}
        developer, reviewer = calls.get("developer", []), calls.get("reviewer", [])
        env.check("the developer was started with the model of the global level and the effort of the project",
                  developer[-4:] == ["--model", "opus", "--effort", "low"] and "--restricted" in developer, str(developer))
        env.check("the reviewer was started with its own model and effort, read-only",
                  reviewer[reviewer.index("--model") + 1] == "gpt-test-small" and 'model_reasoning_effort="low"' in reviewer
                  and reviewer[reviewer.index("--sandbox") + 1] == "read-only", str(reviewer))
        env.check("what each step was started with is saved with the task, with the level of each value",
                  done["agent_runs"]["001:developer"]["values"] == {"model": "opus", "effort": "low"}
                  and done["agent_runs"]["001:developer"]["sources"] == {"model": "global", "effort": "project"}
                  and done["agent_runs"]["001:reviewer"]["values"] == {"model": "gpt-test-small", "effort": "low"}, str(done.get("agent_runs")))
        env.expect("the task page names the model and effort each role used", "q('.task-head').innerText.includes('opus · effort low') && q('.task-head').innerText.includes('gpt-test-small · effort low')", 15)
        env.expect("so do the details of the task", "q('.facts').innerText.includes('Claude · opus · effort low')", 10)
        env.go(f"tasks/{project['id']}/{task_id}/live")
        env.expect("the live activity shows provider, model and effort at the start of each attempt",
                   "qa('.act-row').some((r) => r.innerText.includes('Claude started as developer') && r.innerText.includes('opus · effort low')) "
                   "&& qa('.act-row').some((r) => r.innerText.includes('Codex started as reviewer') && r.innerText.includes('gpt-test-small'))", 15)
        env.go(f"tasks/{project['id']}/{task_id}/logs")
        env.expect("the command of each step is in its logs", "qa('.log-select option').some((o) => o.value.includes('developer.command.txt'))", 10)

        # Presets of your own, and the page on a phone.
        env.go("agents")
        page.wait("qa('.agent-card').length === 2", 10, "the Agents page")
        press(0, "Advanced") if not page.js("qa('.agent-advanced')[0].open") else None
        press(0, "Save as preset")
        page.wait("Boolean(q('.dialog input'))", 5, "the preset name")
        page.fill(".dialog input", "Deep work")
        page.js("q('.dialog .btn.primary').click()")
        env.expect("a preset of your own is saved and listed", "qa('.preset-row').some((r) => r.innerText.includes('Deep work') && r.innerText.includes('opus'))", 10)
        env.check("it holds the model and effort, never a permission", read_json(store)["presets"][0]["values"] == {"claude": {"model": "opus", "effort": "high"}},
                  str(read_json(store)["presets"]))
        page.js("(qa('.preset-row').find((r) => r.innerText.includes('Deep work')).querySelector('.icon-btn').click(), true)")
        page.click(text="Duplicate…")
        page.wait("Boolean(q('.dialog input'))", 5, "the copy's name")
        page.js("q('.dialog .btn.primary').click()")
        env.expect("it can be duplicated", "qa('.preset-row').some((r) => r.innerText.includes('Deep work copy'))", 10)
        page.js("(qa('.preset-row').find((r) => r.innerText.includes('Deep work copy')).querySelector('.icon-btn').click(), true)")
        page.click(text="Delete…")
        page.js("q('.dialog .btn.danger').click()")
        env.expect("and deleted", "!qa('.preset-row').some((r) => r.innerText.includes('Deep work copy')) && qa('.preset-row').length === 5", 10)
        page.viewport(420, 860)
        env.expect("on a narrow screen the cards stack and nothing overflows sideways",
                   "document.documentElement.scrollWidth <= window.innerWidth + 1 && qa('.agent-card')[0].getBoundingClientRect().bottom <= qa('.agent-card')[1].getBoundingClientRect().top + 1", 8)
        env.check("every control of the cards has a name for assistive technology",
                  page.js("qa('.agent-card select, .agent-card input, .agent-card textarea').every((c) => c.getAttribute('aria-label') || c.labels?.length)"))
        env.shot("agents-narrow")
        page.viewport(1440, 900)
        env.clean_console("agents", allow=("status of 400",))  # the refusal this scenario provokes
        env.stop()


def scenario_criteria(env: Env) -> None:
    """Criteria from the preflight to their evidence: approved code waits for what agents cannot do, and a person completes it."""
    page = env.page
    repo = make_repo(env.root / "release")
    env.start()
    env.open()
    page.take_problems()  # what the page of the previous, stopped server logged while it was being replaced
    status, project = env.api("POST", "/api/projects", {"path": str(repo), "name": "release"})
    env.api("PATCH", f"/api/projects/{project['id']}/config", {"tests": {
        "enabled": True, "trust_acknowledged": True, "commands": [join_command([sys.executable, "-c", TEST_CODE])]}})
    env.api("PATCH", "/api/settings", {"selected_project": project["id"], "onboarding_completed": True})
    home = Path(project["home"])
    hostile = "[manual] The <b>label</b> <img src=x onerror=alert(1)> reads well"
    wanted = ["feature.txt contains the word good", "The test suite passes", "Verified inside Mod Organizer 2", "Open a pull request", hostile]

    def card(number: int) -> str:
        return f"qa('details.criterion')[{number - 1}]"

    def press(number: int, label: str) -> None:
        # The buttons of a card are disabled while the task's lock is held, also by the action just taken on another
        # criterion, until the page hears that it was released. A person waits for that too.
        found = (f"[...({card(number)} || document.createElement('div')).querySelectorAll('button')]"
                 f".find((b) => b.textContent.includes({json.dumps(label)}) && !b.disabled)")
        page.wait(f"Boolean({found})", 10, f"{label} on criterion {number}")
        page.js(f"({found}.click(), true)")

    # The form says, before the task exists, what each criterion will take and who can give it. It takes the project named
    # in its address only once the page knows that project: until then it falls back to its draft's project, here the one
    # of the previous scenario. Wait for the project registered above to reach the page first.
    page.wait("Boolean(q('.switcher-text')) && q('.switcher-text').innerText.startsWith('release')", 10, "the page to know the project")
    env.go(f"new?project={project['id']}")
    page.wait("Boolean(q('form.form'))", 8, "the new task form")
    page.fill("form.form input[type=text]", "Release 1.0")
    page.fill("form.form textarea", "Create feature.txt containing the word good.")
    for number, criterion in enumerate(wanted, 1):
        if number > 1:
            page.click(text="Add criterion")
        page.fill(f".criteria .input-row:nth-child({number}) input", criterion)
    env.expect("the form shows a preflight of the criteria as they are typed",
               "Boolean(q('.preflight')) && q('.preflight').innerText.includes('Preflight · 5 criteria') && qa('.preflight-row').length === 5", 10)
    shown = page.js("q('.preflight').innerText")
    env.check("the preflight tells apart what is automatic, what needs the user and what needs a decision",
              all(part in shown for part in ("2 · Automatic", "2 · Needs a check by you", "1 · Needs your authorization", "verified by PatchRondo",
                                             "verified by You")), shown[:900])
    env.check("it promises nothing it cannot do, and does not stop the task", "Nothing here stops the task from being created" in shown)
    env.shot("new-task-preflight")
    before = len(env.calls())
    page.click(text="Create task")
    page.wait("location.hash.startsWith('#/tasks/P-')", 15, "the task page")
    task_id = page.js("location.hash.split('/')[3].split('?')[0]")
    path = home / "tasks" / task_id
    created = read_json(path / "state.json")
    env.check("the task was created with its criteria classified and nothing verified",
              [(item["id"], item["status"], item["verifier"]) for item in created["acceptance"]["criteria"]] == [
                  ("AC-01", "PENDING", "reviewer"), ("AC-02", "PENDING", "runtime"), ("AC-03", "AWAITING_MANUAL_VALIDATION", "user"),
                  ("AC-04", "AWAITING_AUTHORIZATION", "user"), ("AC-05", "AWAITING_MANUAL_VALIDATION", "user")] and len(env.calls()) == before,
              str(created["acceptance"]["criteria"])[:600])
    env.expect("the workflow has a Validate step before Complete", "qa('.workflow-label').map((e) => e.textContent).join() === 'Prepare,Develop,Test,Review,Validate,Complete'")
    page.click(text="Criteria and checks", selector="[role=tab]")
    env.expect("the task has a section for its criteria", "qa('details.criterion').length === 5 && q('.criteria-panel').innerText.includes('0 of 5 required criteria verified')", 8)
    env.check("a criterion written by a person stays text", page.js("!q('.criteria-panel img') && !q('.criteria-panel b') && q('.criteria-panel').innerText.includes('<img src=x onerror=alert(1)>')"))
    env.check("who can do what is one click away, closed until asked for",
              page.js("Boolean(q('.criteria-panel details.advanced')) && q('.criteria-panel details.advanced').open === false"))
    page.click(".criteria-panel details.advanced summary")
    env.expect("it lists every executor of the task", "q('.criteria-panel details.advanced').open && qa('.capabilities > .stack').length === 4", 5)
    able = page.js("q('.capabilities').innerText")
    env.check("capabilities belong to each executor: the developer has no shell, PatchRondo runs the tests",
              "Claude · developer" in able and "No tool that runs commands is among its tools" in able and "Run the project's test commands" in able
              and "PatchRondo never downloads anything" in able, able[:900])

    # The run: developed, tested by PatchRondo, reviewed once. Then it waits; nothing goes back to the developer, not even
    # the change to the code the reviewer asks for the check inside Mod Organizer 2, which no change to the files can satisfy.
    env.control(mode="ok", develop_seconds=0.6, review_seconds=0.6, verdict="CHANGES_REQUESTED", outcomes={"AC-03": "CODE_CHANGES_REQUIRED"},
                issues=[{"severity": "medium", "path": "", "description": "It has to be tried inside Mod Organizer 2", "kind": "MANUAL_ACTION_REQUIRED",
                         "finding_id": "", "criterion_id": "AC-03"}])
    page.click(text="Overview", selector="[role=tab]")
    env.run_task()
    paused = env.wait_state(path, lambda s: s["status"] == "paused", 90)
    roles = [call["role"] for call in env.calls()[before:]]
    env.check("the code was approved and the task waits at Validate after one developer and one reviewer call",
              (paused["phase"], paused["iteration"], paused["last_error"]["kind"], roles) == ("validate", 1, "awaiting_authorization", ["developer", "reviewer"])
              and paused["acceptance"]["results"] == ["CODE_APPROVED", "AWAITING_AUTHORIZATION"], f"{paused['phase']} {paused['last_error']} {roles}")
    env.expect("the page says the code is approved and why the task waits", "q('.task-overview').innerText.includes('The code is approved; some criteria need your authorization')", 10)
    env.expect("the workflow shows the task waiting at Validate, not sent back to Develop",
               "qa('.workflow-step')[4].classList.contains('paused') && qa('.workflow-step')[4].innerText.includes('waiting for you') && qa('.workflow-step')[1].classList.contains('done')")
    env.expect("Rondo says it in plain words", "q('.rondo-note').innerText.includes('The code is approved')")
    env.shot("task-awaiting")
    env.control(verdict="APPROVED", outcomes={}, issues=[])
    review = paused["review"]
    env.check("the change asked for a check only a person can do is recorded, refused and settled as an approval",
              (review.get("reported_verdict"), review["verdict"], review.get("refused_changes")) == ("CHANGES_REQUESTED", "APPROVED", ["AC-03"]),
              str({key: review.get(key) for key in ("verdict", "reported_verdict", "refused_changes")}))
    page.click(text="Review", selector="[role=tab]")
    env.expect("the Review tab says that change was not sent to the developer",
               "q('.tab-panel').innerText.includes('The reviewer answered “changes requested”') "
               "&& q('.tab-panel').innerText.includes('It asked for a change to the code for AC-03, which no change to the files can satisfy')", 8)
    env.expect("each issue shows the finding PatchRondo recorded it under",
               "q('.tab-panel').innerText.includes('It has to be tried inside Mod Organizer 2') && q('.finding-ref').innerText === 'RF-001 · first reported here'", 8)
    page.click(text="Overview", selector="[role=tab]")
    env.expect("the overview is back", "Boolean(byText('Open criteria and checks'))", 8)
    page.click(text="Open criteria and checks")
    env.expect("code approval and the task as a whole are shown apart",
               "qa('.criteria-stat')[0].innerText.includes('Approved') && qa('.criteria-stat')[1].innerText.includes('Waiting for your authorization')", 8)
    env.expect("two of five criteria are verified, each by who can verify it",
               f"q('.criteria-progress').innerText.includes('2 of 5 required criteria verified') && {card(1)}.innerText.includes('Verified') && {card(2)}.innerText.includes('Verified')")
    page.js(f"({card(2)}.open = true, true)")
    env.expect("the evidence of the tests is the command PatchRondo ran, with its exit code",
               f"{card(2)}.innerText.includes('Command run by PatchRondo') && {card(2)}.innerText.includes('exit 0') && {card(2)}.innerText.includes('PatchRondo ·')")
    env.check("the blocked criteria say why and what to do, opened without a click",
              page.js(f"{card(3)}.open && {card(4)}.open && {card(3)}.innerText.includes('neither the agents nor PatchRondo can do') "
                      f"&& {card(4)}.innerText.includes('never done by the agents or by PatchRondo')"), page.js(f"{card(4)}.innerText")[:500])
    env.check("no action is offered that the backend would refuse",
              page.js(f"![...{card(1)}.querySelectorAll('button')].length && ![...{card(4)}.querySelectorAll('button')].some((b) => b.textContent.includes('Attach'))"))
    env.shot("task-criteria")

    # Resume while nothing changed: no event, no provider.
    env.api("POST", f"/api/projects/{project['id']}/tasks/{task_id}/run", {})
    time.sleep(2.5)
    again = read_json(path / "state.json")
    env.check("resuming a task that waits calls nobody and changes nothing",
              again["history"] == paused["history"] and len(env.calls()) == before + 2, str(again["history"][-2:]))

    # A decision is the user's, explicit, and runs nothing either way.
    press(4, "Authorize or decline")
    env.expect("the authorization dialog says what authorizing means", "Boolean(q('.dialog')) && q('.dialog').innerText.includes('you take the operation on yourself')")
    page.click(text="Do not authorize", selector=".dialog button")
    env.expect("a refusal is recorded and shown, and the criterion stays open", f"!q('.dialog') && {card(4)}.innerText.includes('You did not authorize this operation')", 10)
    press(4, "Change your decision")
    page.click(text="I authorize it", selector=".dialog button")
    env.expect("after the authorization the criterion waits for its evidence, not for an agent",
               f"!q('.dialog') && {card(4)}.innerText.includes('Needs a check by you') && [...{card(4)}.querySelectorAll('button')].some((b) => b.textContent.includes('Attach evidence'))", 10)
    decided = read_json(path / "state.json")
    env.check("both decisions are on record, nothing was run for them and the pause says what is still open",
              [entry["decision"] for entry in decided["history"] if entry["event"] == "authorization_decided"] == ["denied", "granted"]
              and decided["last_error"]["kind"] == "awaiting_validation" and len(env.calls()) == before + 2, str(decided["last_error"]))

    # Evidence: a statement alone is refused; with where the proof is, it is recorded as the user's.
    press(4, "Attach evidence")
    page.fill(".dialog textarea", "Opened the pull request from the task branch")
    page.click(text="Attach evidence", selector=".dialog button")
    env.expect("a statement alone is not accepted as evidence", "Boolean(q('.dialog .form-error')) && q('.dialog .form-error').innerText.includes('statement alone is not evidence')", 10)
    page.fill(".dialog input[type=text]", "https://example.invalid/pull/7 <script>alert(1)</script>")
    page.click(text="Attach evidence", selector=".dialog button")
    env.expect("with a reference the check is recorded and the criterion verified", f"!q('.dialog') && {card(4)}.innerText.includes('Verified')", 10)
    for number, words in ((3, "Loaded the mod in Mod Organizer 2 and played ten minutes"), (5, "Read every label on a phone")):
        page.js(f"({card(number)}.open = true, true)")
        press(number, "Attach evidence")
        page.fill(".dialog textarea", words)
        page.fill(".dialog input[type=text]", "session notes of October 13")
        page.click(text="Attach evidence", selector=".dialog button")
        page.wait("!q('.dialog')", 10, "the evidence to be recorded")
    done = env.wait_state(path, lambda s: s["status"] == "done", 60)
    env.check("the last evidence completed the task without another agent call",
              done["phase"] == "complete" and done["acceptance"]["results"] == ["CODE_APPROVED", "RELEASE_READY"] and len(env.calls()) == before + 2,
              f"{done['acceptance']['results']} {[call['role'] for call in env.calls()[before:]]}")
    env.expect("the page follows to Done with every required criterion verified",
               "q('.task-head').innerText.includes('Done') && q('.criteria-progress').innerText.includes('5 of 5 required criteria verified')", 10)
    page.js(f"({card(4)}.open = true, true)")
    env.check("text a person typed as evidence stays text", page.js("!q('.criteria-panel script') && q('.criteria-panel').innerText.includes('<script>alert(1)</script>')"))
    ledger = [json.loads(line) for line in (path / "evidence.jsonl").read_text(encoding="utf-8").splitlines()]
    env.check("the ledger holds the command, the review, the decisions and the checks, chained",
              [entry["kind"] for entry in ledger] == ["command", "review", "authorization", "authorization", "manual", "manual", "manual"]
              and all(entry["prev"] == (ledger[index - 1]["hash"] if index else "") for index, entry in enumerate(ledger)), str([entry["kind"] for entry in ledger]))
    page.js(f"({card(2)}.open = true, true)")
    press(2, "Open log")
    env.expect("evidence opens the log it refers to", "q('[role=tab][aria-selected=true]').innerText.includes('Logs') && q('.log-select').value.endsWith('test-01.log')", 10)
    env.shot("task-criteria-done")

    # A list an event was saved with only in part, and an entry that is not an event: neither is shown as more than it is.
    saved = read_json(path / "state.json")
    history.append(saved, "tests_completed", statuses=["passed"] * 150)  # 100 statuses kept, and `truncated` says 150
    # What a step started with and what its call used, as reported: a cost nobody reported is not shown, never as zero.
    history.append(saved, "development_started", provider="claude", cli_version="2.1.295",
                   retrieved=[{"path": "a.py", "lines": "1-9", "digest": "0" * 12}] * 2)
    history.append(saved, "development_completed", agent="claude", call={
        "role": "developer", "turns": 3, "tokens": 1160, "effective_model": "a-model", "cost_usd": 0.02, "cost_basis": "cli_estimate"})
    history.append(saved, "review_completed", verdict="APPROVED", call={"role": "reviewer", "tokens": 15, "cost_usd": 0})
    history.append(saved, "attempt_ended", attempt="CX-0099", outcome="COMPLETED", termination="exited", tokens=0)  # saved by an earlier version
    saved["history"].append("not an event")
    save_json(path / "state.json", saved)
    page.click(text="Timeline", selector="[role=tab]")
    env.expect("an event saved in part never reads as passed tests, and says how long its list was",
               "qa('.timeline .event').some((e) => e.innerText.includes('Tests completed') && e.innerText.includes('statuses (150 in all)'))"
               " && q('.history-odd').innerText.includes('1 entry of the saved history is not an event')", 10)
    env.expect("the timeline says what a step started with and what its call used",
               "qa('.timeline .event').some((e) => e.innerText.includes('CLI 2.1.295 · 2 excerpts of the project given'))"
               " && qa('.timeline .event').some((e) => e.innerText.includes('a-model · 3 turns · 1,160 tokens · about $0.0200, estimated by the CLI'))", 10)
    env.check("a cost that was not reported is not shown as zero",
              page.js("qa('.timeline .event').some((e) => e.innerText.includes('15 tokens')) && !q('.timeline').innerText.includes('$0.0000')"))
    env.check("a token count of zero saved by an earlier version is not shown as a count",
              page.js("qa('.timeline .event').some((e) => e.innerText.includes('CX-0099')) && !/(^|[^0-9,])0 tokens/.test(q('.timeline').innerText)"))

    # A task from before criteria were tracked: nothing is claimed about it.
    status, old = env.api("POST", f"/api/projects/{project['id']}/tasks", {"title": "Older task", "description": "d", "developer": "claude",
                                                                       "reviewer": "codex", "acceptance": ["It works"]})
    legacy = home / "tasks" / old["id"]
    state = read_json(legacy / "state.json")
    del state["acceptance"]
    save_json(legacy / "state.json", {**state, "status": "done", "phase": "complete", "review": {"verdict": "APPROVED", "summary": "ok", "issues": []}})
    env.go(f"tasks/{project['id']}/{old['id']}/criteria")
    env.expect("a task from before criteria were tracked is shown as such, with nothing verified in retrospect",
               "q('.criteria-panel').innerText.includes('created before criteria were tracked') && q('.criteria-panel').innerText.includes('It works') && !q('details.criterion')", 10)
    env.clean_console("criteria", allow=("status of 400",))  # the evidence the scenario has refused
    env.stop()


def scenario_verification(env: Env) -> None:
    """The Verification Center from a gate that waits for a person to a completed task: explorer, export and a change made elsewhere."""
    page = env.page
    repo = make_repo(env.root / "evidence")
    env.start()
    env.open()
    page.take_problems()  # what the page of the previous, stopped server logged while it was being replaced
    status, project = env.api("POST", "/api/projects", {"path": str(repo), "name": "evidence"})
    env.api("PATCH", f"/api/projects/{project['id']}/config", {"tests": {
        "enabled": True, "trust_acknowledged": True, "commands": [join_command([sys.executable, "-c", TEST_CODE])]}})
    env.api("PATCH", "/api/settings", {"selected_project": project["id"], "onboarding_completed": True})
    title = "Ship <img src=x onerror=alert(1)> safely"
    status, created = env.api("POST", f"/api/projects/{project['id']}/tasks", {
        "title": title, "description": "Create feature.txt containing the word good.", "developer": "claude", "reviewer": "codex",
        "acceptance": ["feature.txt contains the word good", "Verified inside Mod Organizer 2", "[optional] Update the changelog"]})
    task_id = created["id"]
    path = Path(project["home"]) / "tasks" / task_id
    base = f"/api/projects/{project['id']}/tasks/{task_id}"
    env.go(f"tasks/{project['id']}/{task_id}/verification")
    env.expect("a task that never ran has no gate and none is invented",
               "Boolean(q('.vc-overview')) && q('.vc-overview').innerText.includes('Not evaluated') && !q('.vc-overview').innerText.includes('Can be completed')", 10)
    env.check("the title written by a person stays text", page.js(f"!qa('img').some((img) => img.getAttribute('src') === 'x') && q('.task-head').innerText.includes({json.dumps(title)})"))

    before = len(env.calls())
    env.control(mode="ok", develop_seconds=0.4, review_seconds=0.4, verdict="APPROVED", outcomes={}, issues=[])
    env.api("POST", f"{base}/run", {})
    paused = env.wait_state(path, lambda s: s["status"] == "paused", 90)
    env.check("the run waits at Validate and the gate says BLOCKED",
              (paused["phase"], paused["gate"]["decision"], paused["gate"]["next_action"]) == ("validate", "BLOCKED", "WAIT_FOR_EXTERNAL_VERIFICATION"),
              str(paused.get("last_error")))
    env.expect("the open page follows the run to the blocked gate", "q('.vc-overview').innerText.includes('Needs you') && q('.vc-overview').innerText.includes('BLOCKED')", 15)
    overview = page.js("q('.vc-overview').innerText")
    env.check("the approval of the code is shown apart from completion, and nothing is green for completion",
              "Approved" in overview and "1 of 2 verified" in overview and "Can be completed" not in overview, overview[:600])
    # The pause is saved before the run exits: "The run is working" comes first until the scan sees it gone.
    env.expect("the first action, once the run has ended, is the check a person can attach, and nothing offers to complete",
               "qa('.vc-action-label').length > 0 && qa('.vc-action-label')[0].innerText.includes('Attach the evidence for AC-02') "
               "&& !qa('.vc-action button').some((b) => b.textContent.includes('Complete'))", 15,
               "qa('.vc-action-label').map((e) => e.innerText).join(' | ')")
    env.check("the gate inspector says why in words and keeps the code",
              page.js("q('.vc-conditions').innerText.includes('Needs a check outside the project') && q('.vc-conditions').innerText.includes('EXTERNAL_VERIFICATION_REQUIRED')"))
    env.check("an optional criterion is shown as one that never blocks", page.js("q('.vc-criteria').innerText.includes('Optional · never blocks completion')"))
    env.shot("verification-blocked")

    # The explorer: filtered on the server, opened from the keyboard.
    env.expect("the explorer lists records with their result and their validity apart",
               "qa('.vc-record').length >= 2 && q('.vc-records').innerText.includes('Valid') && q('.vc-records').innerText.includes('counts now')", 10)
    choose = "(el, value) => { el.value = value; el.dispatchEvent(new Event('change')); return true; }"
    page.js(f"({choose})(q('[aria-label=\"Filter by validity\"]'), 'STALE')")
    env.expect("a filter is applied on the server", "q('.vc-records').innerText.includes('No record matches these filters')", 10)
    page.js(f"({choose})(q('[aria-label=\"Filter by validity\"]'), '')")
    env.expect("and taken off again", "qa('.vc-record').length >= 2", 10)
    env.check("each record is a button, reachable with the keyboard", page.js("qa('.vc-record').every((el) => el.tagName === 'BUTTON' && el.getAttribute('aria-label'))"))
    page.js("(qa('.vc-record')[qa('.vc-record').length - 1].focus(), true)")
    # A real Enter: a key-down that carries its character, which is what activates a focused button.
    for kind in ("keyDown", "keyUp"):
        page.call("Input.dispatchKeyEvent", {"type": kind, "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13,
                                             **({"text": "\r"} if kind == "keyDown" else {})})
    env.expect("a record opens with its result and its validity apart",
               "Boolean(q('.dialog')) && q('.dialog').innerText.includes('Result when recorded') && q('.dialog').innerText.includes('Validity now') && q('.dialog').innerText.includes('E-0001')", 10)
    page.press("Escape")
    env.expect("Escape closes it", "!q('.dialog')", 5)

    # The export: a preview first, and success only once the file arrived.
    page.js("(byText('Export…', '.vc-action button').click(), true)")
    env.expect("the export dialog previews the bundle and its gate", "Boolean(q('.dialog')) && q('.dialog').innerText.includes('BLOCKED') && q('.dialog').innerText.includes('Integrity, not authenticity')", 15)
    page.click(text="Detailed", selector=".dialog [role=radio]")
    env.expect("the detailed mode says that logs are included and masked at best effort", "q('.dialog').innerText.includes('Logs are included') && q('.dialog').innerText.includes('common shapes only')", 10)
    page.click(text="Summary", selector=".dialog [role=radio]")
    page.wait("Boolean(byText('Download', '.dialog button')) && !byText('Download', '.dialog button').disabled", 15, "the preview")
    page.click(text="Download", selector=".dialog button")
    env.expect("the export is confirmed once the file arrived", "!q('.dialog') && q('#toasts').innerText.includes('Exported patchrondo-evidence-')", 15)
    connection = http.client.HTTPConnection("127.0.0.1", env.server.server_address[1], timeout=20)
    connection.request("GET", f"{base}/verification/bundle?mode=summary",
                       headers={"Host": f"127.0.0.1:{env.server.server_address[1]}", "X-PatchRondo-Token": env.server.token})
    data = connection.getresponse().read()
    connection.close()
    found = bundle.verify(data)
    env.check("the bundle the page offers is intact and says BLOCKED, with completion not allowed",
              (found["status"], found["manifest"]["gate"]["decision"], found["manifest"]["gate"]["completion_allowed"]) == ("INTACT", "BLOCKED", False),
              str(found["problems"])[:400])

    # The required action opens the path a person has; the check itself is recorded from another session.
    page.js("(byText('Attach…', '.vc-action button').click(), true)")
    env.expect("the action opens the dialog that records a check by a person", "Boolean(q('.dialog')) && q('.dialog').innerText.includes('Attach evidence for AC-02')", 10)
    page.press("Escape")
    page.wait("!q('.dialog')", 5, "the dialog to close")
    status, result = env.api("POST", f"{base}/criteria/AC-02/evidence", {"summary": "Started the mod inside Mod Organizer 2",
                                                                        "reference": "https://example.invalid/log", "resume": False})
    env.check("the evidence recorded elsewhere lets a run complete it without an agent", status == 201 and result["completes"] is True, str(result)[:300])
    complete = "qa('.vc-action button').some((b) => b.textContent.includes('Complete the task'))"
    env.expect("the open page follows: the gate passes and offers to complete", f"q('.vc-overview').innerText.includes('PASS') && {complete}", 15)

    # The task's files change without the ledger hearing of it: the saved PASS no longer describes them.
    feature = Path(paused["worktree"]) / "feature.txt"
    kept = feature.read_bytes()
    feature.write_bytes(kept + b"\nchanged outside PatchRondo\n")
    env.go("tasks")
    env.go(f"tasks/{project['id']}/{task_id}/verification")
    env.expect("a PASS on files that changed since is not current, and nothing offers to complete it",
               f"Boolean(q('.vc-overview')) && q('.vc-overview').innerText.includes('Not current') && q('.vc-overview').innerText.includes('files changed') && !{complete}", 15)
    env.check("the way back is to evaluate again, which calls no agent",
              page.js("qa('.vc-action-label')[0].innerText === 'Evaluate again' && q('.vc-section').innerText.includes('WORKSPACE_CHANGED')"),
              page.js("qa('.vc-action-label').map((e) => e.innerText).join(' | ')"))
    env.shot("verification-not-current")
    feature.write_bytes(kept)
    page.js("(byText('Overview', '[role=tab]').click(), true)")
    page.js("(byText('Verification', '[role=tab]').click(), true)")
    env.expect("back on the tab with the files as they were, the same PASS is current again",
               f"q('.vc-overview').innerText.includes('PASS') && !q('.vc-overview').innerText.includes('Not current') && {complete}", 15)
    env.check("the saved gate was never rewritten by looking at it",
              json.loads((path / "state.json").read_text(encoding="utf-8"))["gate"]["id"] == result["gate"]["id"])
    page.js("(byText('Complete the task', '.vc-action button').click(), true)")
    env.wait_state(path, lambda s: s["status"] == "done", 60)
    env.expect("the open page follows: completed, with the gate PASS",
               "q('.vc-overview').innerText.includes('This task is completed') && q('.vc-overview').innerText.includes('PASS')", 15)
    # `done` is saved before the run releases its lock and exits: until the scan sees the process gone, the backend
    # rightly offers "The run is working". The timeline comes from the task's detail, a fetch apart from the gate's.
    env.expect("after completion, once the run has ended, only the export is offered",
               "qa('.vc-action-label').map((e) => e.innerText).join('|') === 'Export evidence'", 15,
               "qa('.vc-action-label').map((e) => e.innerText).join('|')")
    env.expect("the timeline keeps the earlier BLOCKED decision as history",
               "q('.vc-timeline').innerText.includes('The gate then: BLOCKED') && q('.vc-timeline').innerText.includes('Task completed')", 15,
               "q('.vc-timeline').innerText.replace(/\\s+/g, ' ').slice(0, 900)")
    env.check("no agent was called after the pause", len(env.calls()) == before + 2, str([call["role"] for call in env.calls()[before:]]))
    env.shot("verification-done")
    page.viewport(390, 844)
    time.sleep(0.4)
    wide = page.js("qa('.verification *').filter(visible).filter((el) => el.getBoundingClientRect().right > innerWidth + 1 && !el.closest('pre, .tabs')).map((el) => el.className || el.tagName).slice(0, 3)")
    env.check("on a phone-sized window nothing of the Verification Center runs off the screen", not wide, str(wide))
    env.shot("verification-phone")
    page.viewport(1440, 900)
    env.clean_console("verification")
    env.stop()


# What the Execution Center's checks change in the page: answers of the execution view held back, refused (409) or
# lost, a stop the backend offers as on POSIX, and posts of a run counted (and answered without starting one when
# asked). Everything else reaches the real server.
INTERCEPT = r"""(() => {
  if (window.__ec) return true;
  const real = window.fetch.bind(window);
  const ec = window.__ec = { conflicts: 0, offline: 0, delay: 0, stop: false, runs: 0, fakeRun: false, views: 0 };
  const json = (body, status) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  window.fetch = async (input, init = {}) => {
    const path = new URL(typeof input === "string" ? input : input.url, location.href).pathname;
    const method = (init.method || "GET").toUpperCase();
    if (method === "GET" && /\/execution$/.test(path)) {
      ec.views += 1;
      if (ec.conflicts > 0) { ec.conflicts -= 1; return json({ error: "The task's state.json cannot be read now", code: "conflict" }, 409); }
      if (ec.offline > 0) { ec.offline -= 1; throw new TypeError("Failed to fetch"); }
      const response = await real(input, init);
      if (ec.delay > 0) { const wait = ec.delay; ec.delay = 0; await new Promise((resolve) => setTimeout(resolve, wait)); }
      if (!ec.stop) return response;
      const data = await response.json();
      for (const action of data.actions) if (action.kind === "stop") { action.available = true; action.why = null; }
      return json(data, response.status);
    }
    if (method === "POST" && /\/run$/.test(path)) {
      ec.runs += 1;
      if (ec.fakeRun) return json({ started: true }, 202);
    }
    return real(input, init);
  };
  return true;
})()"""


def scenario_execution(env: Env) -> None:
    """The Execution Center: a real run with Adaptive Execution, then saved states of every kind through the real API."""
    sys.path.insert(0, str(ROOT / "tests"))
    import execution_fixtures as fixtures  # noqa: PLC0415 - the tests' own builders, with the records' API
    from patchrondo import sessions  # noqa: PLC0415
    page = env.page
    env.start()
    env.open()
    page.take_problems()
    status, project = env.api("POST", "/api/projects", {"path": str(make_repo(env.root / "adaptive")), "name": "adaptive"})
    env.api("PATCH", f"/api/projects/{project['id']}/config", {"tests": {
        "enabled": True, "trust_acknowledged": True, "commands": [join_command([sys.executable, "-c", TEST_CODE])]}})
    # Enabled as a person who edits config.json would; the Settings section is checked at the end.
    file = Path(project["home"]) / "config.json"
    saved = read_json(file)
    saved["execution"] = {"enabled": True, "profile": "standard", "adaptive": True}
    save_json(file, saved)
    status, plain = env.api("POST", "/api/projects", {"path": str(make_repo(env.root / "plain")), "name": "plain"})
    env.api("PATCH", "/api/settings", {"selected_project": project["id"], "onboarding_completed": True})

    def created(owner: dict, title: str) -> tuple[str, Path]:
        status, made = env.api("POST", f"/api/projects/{owner['id']}/tasks", {
            "title": title, "description": "Create feature.txt containing the word good.", "developer": "claude", "reviewer": "codex"})
        return made["id"], Path(owner["home"]) / "tasks" / made["id"]

    def tab(owner: dict, task_id: str, name: str = "execution") -> None:
        env.go(f"tasks/{owner['id']}/{task_id}/{name}")

    overview = "(q('.ec-overview') || {}).innerText || ''"

    # --- A task that was never recorded, and one that will be ---------------------------------------------------
    legacy_id, legacy_path = created(plain, "Legacy task")
    tab(plain, legacy_id)
    env.expect("a task never recorded says so, and shows neither budgets nor attempts",
               f"{overview}.includes('runs without Adaptive Execution') && q('.ec-overview .badge').innerText.trim() === 'Not recorded' "
               "&& !q('.ec-budgets') && !q('.ec-attempt') && Boolean(q('.ec-legacy'))", 15)
    tab(plain, legacy_id, "overview")
    env.expect("its overview keeps the three cards it had", "qa('.task-overview .summary-card').length === 3 && !q('.ec-summary')", 10)
    run_id, run_path = created(project, "Adaptive run")
    tab(project, run_id)
    env.expect("a task of a project that enables Adaptive Execution, before its first step, is not shown as adaptive",
               f"{overview}.includes('no execution record yet') && q('.ec-overview .badge').innerText.trim() === 'Not recorded' "
               "&& q('.ec-legacy').innerText.includes('Standard')", 15)

    # --- A real run, followed while it works ------------------------------------------------------------------------
    page.js(INTERCEPT)
    env.control(mode="ok", develop_seconds=7, review_seconds=4, verdict="APPROVED", outcomes={}, issues=[], messages=3)
    before = len(env.calls())
    env.api("POST", f"/api/projects/{project['id']}/tasks/{run_id}/run", {})
    env.expect("the developer is shown working, with its call", f"{overview}.includes('Claude is working as the developer: call CX-0001') "
               "&& q('.ec-attempt[data-attempt=\"CX-0001\"]').innerText.includes('Running')", 20)
    # Step 15B.2: a supervised call of a recorded run can be stopped on native Windows too (the `stop` scenario does it).
    env.expect("while it runs, Stop is offered", "Boolean(q('.ec-actions [data-action=stop]'))", 10)
    env.shot("execution-developer")
    env.expect("then the reviewer, with a call of its own", f"{overview}.includes('Codex is working as the reviewer') "
               "&& qa('.ec-attempt').length === 2", 30)
    env.shot("execution-reviewer")
    done = env.wait_state(run_path, lambda s: s["status"] == "done", 90)
    env.expect("the completed task says so and keeps every call", f"{overview}.includes('Completed') && qa('.ec-attempt').length === 2", 20)
    env.expect("the reviewer's Codex call shows its tokens and never Claude turns",
               "q('.ec-attempt[data-attempt=\"CX-0002\"]').innerText.includes('tokens') && !q('.ec-attempt[data-attempt=\"CX-0002\"]').innerText.includes('turns') "
               "&& q('.ec-budget[data-scope=phase]').innerText.includes('not applicable to Codex')", 10)
    env.check("the budgets show their own units, never one total", page.js(
        "qa('.ec-budget[data-scope=task] .ec-line').map((el) => el.dataset.unit).join(',') === 'provider_calls,seconds' "
        "&& q('.ec-budget[data-scope=task]').innerText.includes('2 of 60 charged')"), page.js("q('.ec-budgets').innerText.slice(0, 600)"))
    calls, kept = len(env.calls()), digest(run_path / "state.json")
    time.sleep(5)  # the page keeps reading while it is open
    env.check("reading the open view called no agent and wrote nothing",
              len(env.calls()) == calls == before + 2 and digest(run_path / "state.json") == kept, f"{calls - before} calls")
    env.shot("execution-done")

    # --- Saved states of every kind -----------------------------------------------------------------------------------
    tasks = {}
    for name in fixtures.SCENARIOS:
        task_id, path = created(project, f"Execution {name.replace('_', ' ')}")
        fixtures.apply(path, name, read_json, save_json)
        tasks[name] = (task_id, path)
    fixtures.logs(tasks["continuations"][1], "iteration-001/review/attempt-001/reviewer.stdout.log")
    digests = {name: digest(path / "state.json") for name, (task_id, path) in tasks.items()}
    calls = len(env.calls())

    task_id, path = tasks["continuations"]
    tab(project, task_id)
    row = "(id) => (q(`.ec-attempt[data-attempt=\"${id}\"]`) || {}).innerText || ''"
    env.expect("continuations of the developer and of the reviewer are told apart from first calls",
               f"({row})('CX-0002').includes('Automatic continuation after CX-0001') && ({row})('CX-0004').includes('Automatic continuation after CX-0003') "
               f"&& ({row})('CX-0003').includes('First call of the step')", 15)
    env.check("calls of an earlier step are marked as known from the history, with limited details",
              page.js(f"({row})('CX-0001').includes('From the history') && !({row})('CX-0003').includes('From the history')"))
    env.check("a review that could not be read is a call without an answer; the new review is an answer",
              page.js(f"({row})('CX-0003').includes('Ended without an answer') && ({row})('CX-0004').includes('Answer received')"))
    page.js("(q('.ec-attempt[data-attempt=\"CX-0004\"] > summary').click(), true)")
    env.expect("a continuation asked natively says why the checkpoint resume was used, and its usage is unknown, not zero",
               f"({row})('CX-0004').includes('native resume is not validated') && ({row})('CX-0004').includes('tokens unknown')", 10)
    env.check("the policy says native resume was asked for and is never used for real CLIs", page.js(f"{overview}.includes('native resume requested')"))
    secret = [fixtures.SESSION_ID, sessions.reference(task_id, "CX-0004", "codex", "reviewer", fixtures.SESSION_ID),
              sessions.reference(task_id, "CX-0001", "claude", "developer", fixtures.SESSION_ID)]
    shown = page.js("document.documentElement.outerHTML")
    env.check("no session ID, session reference, PID or private path reaches the page",
              not any(value in shown for value in secret) and "/private/" not in shown and str(env.root) not in page.js("q('.execution').innerText"))
    page.js("(q('.ec-timeline').scrollIntoView(), true)")
    env.shot("execution-continuations")
    page.js("(q('.ec-attempt[data-attempt=\"CX-0003\"] > summary').click(), true)")
    page.wait("Boolean(q('.ec-attempt[data-attempt=\"CX-0003\"] .ec-attempt-body button'))", 5, "the log of the call")
    page.js("(q('.ec-attempt[data-attempt=\"CX-0003\"] .ec-attempt-body button').click(), true)")
    env.expect("a call's log opens in the Logs tab", "location.hash.endsWith('/logs') && q('.log-view').innerText.includes('synthetic log')", 10)

    task_id, path = tasks["budget"]
    tab(project, task_id)
    env.expect("an exhausted budget says which line and why nothing starts",
               "Boolean(q('.ec-blocker')) && q('.ec-blocker').innerText.includes('A budget allows no further agent call') "
               "&& q('.ec-blocker').innerText.includes('step budget of agent calls: 2 of 2 used')", 15)
    env.expect("the header's Resume, which would start no agent call, is not the primary action",
               "Boolean(byText('Resume', '.task-head button')) && !byText('Resume', '.task-head button').classList.contains('primary')", 10)
    env.check("Resume is not offered, and no budget amendment pretends to exist",
              page.js("!q('[data-action=resume]') && q('.ec-unavailable').textContent.includes(\"Change the task's budget\") && !byText('Change the task\\'s budget', 'button')"))
    env.check("the exhausted line and the refusal are shown in the step's units",
              page.js("q('.ec-budget[data-scope=phase] .ec-line[data-unit=provider_calls]').innerText.includes('Exhausted') "
                      "&& q('.ec-budgets .card-head').innerText.includes('Next call refused')"))
    page.js("(q('.ec-attempt[data-attempt=\"CX-0003\"] > summary').click(), true)")
    env.expect("a timed-out call's unknown turns are charged the most allowed and said to be unknown",
               f"({row})('CX-0003').includes('turns unknown') && ({row})('CX-0003').includes('its turn limit: usage unknown')", 10)
    env.shot("execution-budget")
    page.js("(q('.ec-budgets').scrollIntoView(), true)")
    env.shot("execution-budget-lines")
    env.api("PATCH", "/api/settings", {"theme": "light"})
    env.expect("the light theme applies", "document.documentElement.dataset.theme === 'light'", 10)
    env.shot("execution-budget-light")
    env.api("PATCH", "/api/settings", {"theme": "dark"})
    page.wait("document.documentElement.dataset.theme === 'dark'", 10, "the dark theme")

    task_id, path = tasks["stagnation"]
    tab(project, task_id)
    env.expect("a stagnation pause shows the count, the threshold and a window that was not counted",
               "q('.ec-progress').innerText.includes('2 of 2') && q('.ec-progress').innerText.includes('Work observed, not verified') "
               "&& q('.ec-progress').innerText.includes('Not counted: nothing was verified in it') "
               "&& q('.ec-blocker').innerText.includes('Iterations in a row brought no verified progress')", 15)
    env.check("verified progress is named apart from activity", page.js("q('.ec-progress').innerText.includes('Last verified progress: iteration 1')"))
    env.shot("execution-stagnation")
    page.js("(q('.ec-progress').scrollIntoView(), true)")
    env.shot("execution-stagnation-progress")

    task_id, path = tasks["regression"]
    tab(project, task_id)
    env.expect("a regression pause names its records", "q('.ec-blocker').innerText.includes('Something that passed now fails') "
               "&& q('.ec-progress').innerText.includes('Confirmed regression') && q('.ec-blocker').innerText.includes('E-0002')", 15)

    task_id, path = tasks["adaptive_missing"]
    tab(project, task_id)
    env.expect("a missing adaptive record is an integrity error, never a count of zero",
               "q('.ec-integrity').innerText.includes('count of iterations without progress is unknown') && !q('.ec-integrity').innerText.includes('Release-blocking') "
               "&& q('.ec-progress').innerText.includes('unknown, not zero') && !q('.ec-progress').innerText.includes('0 of 2')", 15)
    # Step 15A: the engine refuses that Resume before any agent call, so the tab offers none and says why.
    env.check("Resume is not offered in the tab: the backend would pause before any agent call, and the tab says so",
              page.js("!q('[data-action=resume]') && q('.ec-blocker').innerText.includes('would pause before any agent call') "
                      "&& q('.ec-unavailable').textContent.includes('adaptive_state_missing')"))
    env.expect("the header's Resume is not drawn as the safe primary action either",
               "Boolean(byText('Resume', '.task-head button')) && !byText('Resume', '.task-head button').classList.contains('primary')", 10)
    page.js("(byText('Resume', '.task-head button').click(), true)")
    env.expect("and its confirmation shows the integrity problem first",
               "Boolean(q('.dialog')) && q('.dialog').innerText.includes('Read this before resuming') && q('.dialog').innerText.includes('unknown, not zero')", 10)
    page.press("Escape")
    page.wait("!q('.dialog')", 5, "the confirmation to close")
    env.shot("execution-integrity")

    task_id, path = tasks["rolled_back"]
    tab(project, task_id)
    env.expect("a pause on an older adaptive record names its code, keeps the count unknown and offers no Resume",
               "q('.ec-blocker').innerText.includes(\"does not match the task's records\") "
               "&& q('.ec-integrity').innerText.includes('ADAPTIVE_WINDOWS_MISSING') && q('.ec-blocker').textContent.includes('ADAPTIVE_WINDOWS_MISSING') "
               "&& q('.ec-blocker').innerText.includes('unknown, not zero') && q('.ec-blocker').innerText.includes('No agent was called') "
               "&& q('.ec-blocker').innerText.includes('would return the saved state') && !q('[data-action=resume]') "
               "&& !q('.ec-progress').innerText.includes('1 of 2')", 15)
    env.shot("execution-integrity-paused")

    # Step 15B.1: the execution record lost with its attempt folders; the history alone showed it to the engine.
    task_id, path = tasks["record_missing"]
    tab(project, task_id)
    env.expect("a lost execution record is an integrity error, never a task that was never recorded",
               "q('.ec-integrity').innerText.includes('The execution record is missing') "
               "&& q('.ec-integrity').innerText.includes('the history records agent calls made as recorded attempts') "
               "&& q('.ec-overview .badge').innerText.includes('Record unavailable') && !q('.ec-overview').innerText.includes('Not recorded') "
               "&& q('.ec-budgets').innerText.includes('The budgets cannot be shown') && q('.ec-budgets').innerText.includes('unknown, not zero') "
               "&& q('.ec-overview').innerText.includes('The count cannot be shown') && !q('.ec-overview').innerText.includes('No adaptive policy')", 15)
    env.check("the pause says what showed it, which calls, that nothing started and that the budget is unknown",
              page.js("q('.ec-blocker').innerText.includes('The record of agent calls is missing') "
                      "&& q('.ec-blocker').innerText.includes('Calls on record in the history: CX-0001') "
                      "&& q('.ec-blocker').innerText.includes('no new execution record or budget was opened') "
                      "&& q('.ec-blocker').innerText.includes('unknown, not zero') "
                      "&& q('.ec-blocker').textContent.includes('EXECUTION_RECORD_MISSING') "
                      "&& q('.ec-blocker').innerText.includes('would return the saved state') && !q('[data-action=resume]')"),
              page.js("q('.ec-blocker').innerText.slice(0, 900)"))
    env.expect("the header's Resume is not drawn as the safe primary action",
               "Boolean(byText('Resume', '.task-head button')) && !byText('Resume', '.task-head button').classList.contains('primary')", 10)
    env.shot("execution-record-missing")

    task_id, path = tasks["corrupt"]
    tab(project, task_id)
    env.expect("a corrupt execution record is unavailable, with its reason, and no budget is invented",
               "q('.ec-overview .badge').innerText.includes('Record unavailable') && q('.ec-integrity').innerText.includes('execution record cannot be read') "
               "&& q('.ec-budgets').innerText.includes('cannot be shown')", 15)

    task_id, path = tasks["uncertain"]
    tab(project, task_id)
    env.expect("an uncertain call offers the read-only diagnosis and the release only as a command for a terminal",
               f"q('.ec-actions').innerText.includes('patchrondo release-attempt {task_id} CX-0001') "
               "&& q('.ec-actions').innerText.includes('--confirm-stopped') && !qa('.ec-actions button').some((b) => /^Release/.test(b.textContent.trim())) "
               "&& !q('[data-action=resume]')", 15)
    env.check("the uncertain call is shown as one whose processes may still run",
              page.js(f"({row})('CX-0001').includes('End not confirmed') && ({row})('CX-0001').includes('What it started may still run')"))

    task_id, path = tasks["many"]
    tab(project, task_id)
    ids = "qa('.ec-attempt').map((el) => el.dataset.attempt)"
    env.expect("a long history lists the latest calls first and offers the earlier ones", f"{ids}.length === 20 && !q('[data-action=earlier]').hidden", 15)
    page.js("(q('[data-action=earlier]').click(), true)")
    env.expect("earlier calls are loaded through the attempts API, each once", f"{ids}.length === 35 && new Set({ids}).size === 35 && q('[data-action=earlier]').hidden", 15)
    page.js("(q('[data-action=refresh]').click(), true)")
    time.sleep(1)
    env.check("a refresh adds no duplicate", page.js(f"{ids}.length === 35 && new Set({ids}).size === 35"))
    first = page.js(f"{ids}[0]")
    page.js("(q('[data-action=order]').click(), true)")
    env.check("the order can be reversed", page.js(f"{ids}[0]") != first and page.js(f"{ids}[0]") == "CX-0001", f"{first} -> {page.js(ids + '[0]')}")
    page.js("(q('[data-action=order]').click(), true)")
    page.js("(q('.ec-attempt > summary').focus(), true)")
    for kind in ("keyDown", "keyUp"):  # a real Enter, carrying its character, as a person's key press does
        page.call("Input.dispatchKeyEvent", {"type": kind, "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13,
                                             **({"text": "\r"} if kind == "keyDown" else {})})
    env.expect("a call opens from the keyboard", "q('.ec-attempt').open === true", 5)
    env.check("every call is reachable with the keyboard and named", page.js(
        "qa('.ec-attempt > summary').every((el) => el.tabIndex === 0) && qa('[role=progressbar]').every((el) => el.getAttribute('aria-label') && el.getAttribute('aria-valuetext'))"))
    page.viewport(390, 844)
    time.sleep(0.5)
    wide = page.js("qa('.execution *').filter(visible).filter((el) => el.getBoundingClientRect().right > innerWidth + 1 && !el.closest('pre, .tabs')).map((el) => el.className || el.tagName).slice(0, 3)")
    env.check("on a phone-sized window nothing of the Execution Center runs off the screen", not wide, str(wide))
    env.shot("execution-phone")
    page.viewport(1440, 900)
    env.check("passive reads of every saved state called no agent and changed no state",
              len(env.calls()) == calls and all(digest(path / "state.json") == digests[name] for name, (task_id, path) in tasks.items()))

    # --- Polling that meets refusals, failures and a slow answer -------------------------------------------------------
    task_id, path = tasks["continuations"]
    tab(project, task_id)
    page.wait("Boolean(q('.ec-overview'))", 10, "the Execution Center")
    page.js(INTERCEPT)
    page.js("(window.__ec.conflicts = 2, q('[data-action=refresh]').click(), true)")
    env.expect("a 409 while the state is written keeps the last view and says so", "q('.execution').innerText.includes('PatchRondo is saving this task') && Boolean(q('.ec-overview'))", 10)
    env.expect("and the page recovers by itself", "!q('.execution').innerText.includes('PatchRondo is saving this task') && window.__ec.conflicts === 0", 15)
    page.js("(window.__ec.offline = 1, q('[data-action=refresh]').click(), true)")
    env.expect("a lost connection is about the page, never an agent failure", "q('.execution').innerText.includes('not about the agents')", 10)
    env.expect("and it recovers too", "!q('.execution').innerText.includes('Not refreshed')", 15)
    # An answer held back while the saved state changes, as a run saves it (with a new time): the change reaches the
    # page through its change events while the slow answer is still on its way; the newer state is what stays shown.
    page.js("(window.__ec.delay = 1500, q('[data-action=refresh]').click(), true)")
    time.sleep(0.2)
    state = read_json(path / "state.json")
    state["last_error"]["message"] = "Interrupted again, from another session."
    state["updated_at"] = "2026-11-22T10:00:00+00:00"
    save_json(path / "state.json", state)
    env.expect("an answer asked for later is the one shown, after the slower earlier one",
               "q('.ec-blocker').textContent.includes('Interrupted again, from another session')", 10)
    time.sleep(1)
    env.check("and it is not replaced by the earlier answer", page.js("q('.ec-blocker').textContent.includes('Interrupted again, from another session')"))

    # --- Actions: one submission, a refusal of the backend, a task that changed meanwhile --------------------------------
    page.js("(window.__ec.fakeRun = true, window.__ec.runs = 0, true)")
    page.js("(q('[data-action=resume]').click(), true)")
    page.wait("Boolean(q('.dialog'))", 10, "the run confirmation")
    page.js("(() => { const go = q('.dialog .btn.primary'); go.click(); go.click(); go.click(); return true; })()")
    env.expect("pressing Resume three times submits once", "!q('.dialog') && window.__ec.runs === 1", 10, "String(window.__ec.runs)")
    page.js("(window.__ec.fakeRun = false, true)")
    worktree = Path(state["worktree"])
    moved = worktree.with_name(worktree.name + "-moved")
    worktree.rename(moved)
    try:
        page.js("(q('[data-action=resume]').click(), true)")
        page.wait("Boolean(q('.dialog'))", 10, "the run confirmation")
        page.js("(q('.dialog .btn.primary').click(), true)")
        env.expect("a Resume the backend refuses is reported with its reason, and nothing runs",
                   "q('#toasts').innerText.includes('The task worktree was not found')", 10)
    finally:
        moved.rename(worktree)
    env.check("no agent was called by any of it", len(env.calls()) == calls)
    state = read_json(path / "state.json")
    state["status"] = "done"
    save_json(path / "state.json", state)
    page.js("(q('[data-action=resume]') ? (q('[data-action=resume]').click(), true) : false)")
    env.expect("a Resume pressed after the task changed elsewhere is checked again and not offered", "q('#toasts').innerText.includes('not available any more') || !q('[data-action=resume]')", 10)

    # --- Settings: the project's section, judged by the backend; a bound task keeps its policy ---------------------------
    config_file = Path(project["home"]) / "config.json"
    bound = read_json(run_path / "state.json")["execution"]
    env.go(f"settings/{project['id']}/execution")
    env.expect("Settings has an Execution section showing the saved profile and its limits",
               "Boolean(q('.settings-card')) && q('[aria-label=\"Execution profile\"] [aria-checked=true]').innerText.trim() === 'Standard' "
               "&& q('.ec-limits').innerText.includes('Each developer call') && q('.settings-body').innerText.includes('never raises an active task')", 15)
    env.check("native session resume is shown off and not offered as a control",
              page.js("q('.settings-body').innerText.includes('not validated with real providers') && !q('[aria-label=\"Native session resume\"]')"))
    env.shot("execution-settings")
    page.click(text="Fast", selector="[aria-label=\"Execution profile\"] [role=radio]")
    env.expect("choosing a profile shows its limits and enables saving",
               "q('.ec-limits').innerText.includes('30 min') && !byText('Save changes', '.settings-card button').disabled", 10)
    page.click(text="Save changes", selector=".settings-card button")
    env.expect("the choice is saved", "q('#toasts').innerText.includes('Settings saved')", 10)
    written = read_json(config_file)["execution"]
    env.check("the section is saved through the backend's validation, with what it did not show kept",
              (written["profile"], written["enabled"], written["adaptive"], written["continuation"]["checkpoint_resume"], written["no_progress_windows"])
              == ("fast", True, True, True, 2), str(written))
    after = read_json(run_path / "state.json")["execution"]
    env.check("a task already recorded keeps the policy and budget it was bound to", after == bound and after["policy"]["profile"] == "standard")
    tab(project, run_id)
    env.expect("and its Execution Center says so", f"{overview}.includes('the project now says Fast, for tasks recorded afterwards') "
               "&& q('.ec-overview .vc-stat:nth-child(2) .summary-value').innerText.trim() === 'Standard'", 15)
    env.go(f"settings/{project['id']}/execution")
    page.wait("Boolean(q('[aria-label=\"Execution profile\"]'))", 10, "the Execution settings")
    kept = digest(config_file)
    page.click(text="Custom", selector="[aria-label=\"Execution profile\"] [role=radio]")
    page.wait("qa('.ec-limits input').length === 12", 5, "the editor of the custom limits")
    page.js("(() => { const input = q('[aria-label=\"Each developer call: Claude turns\"]'); input.value = '30'; "
            "input.dispatchEvent(new Event('input', { bubbles: true })); return true; })()")
    page.click(text="Save changes", selector=".settings-card button")
    env.expect("a configuration the backend refuses is reported with its reason", "q('.settings-card .form-error').innerText.includes('inconsistent')", 10,
               "q('.settings-card .form-error').innerText")
    env.check("and nothing is written", digest(config_file) == kept)
    page.click(text="Discard", selector=".settings-card button")
    page.viewport(390, 844)
    time.sleep(0.4)
    wide = page.js("qa('.settings-body *').filter(visible).filter((el) => el.getBoundingClientRect().right > innerWidth + 1).map((el) => el.className || el.tagName).slice(0, 3)")
    env.check("on a phone-sized window the Execution settings stay on the screen", not wide, str(wide))
    page.viewport(1440, 900)

    # The refusals provoked above (a run without its worktree, an inconsistent configuration)
    # are logged by the browser; nothing else may be.
    problems = [item for item in page.take_problems() if not ("409 (Conflict)" in item and (item.endswith("/stop") or item.endswith("/run")))
                and not ("400 (Bad Request)" in item and item.endswith("/config"))]
    env.check("execution: no console errors, exceptions or CSP violations", not problems, "; ".join(problems)[:2500])
    env.stop()


def _beating(folder: Path, seconds: float = 0.6) -> bool:
    """Whether the heartbeat in `folder` still beats: its file changes within `seconds`."""
    try:
        before = (folder / "beat").stat().st_mtime_ns
    except FileNotFoundError:
        return False
    time.sleep(seconds)
    return (folder / "beat").stat().st_mtime_ns != before


def _until(condition, timeout: float = 30) -> bool:
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


def _end_beats(*folders: Path) -> None:
    """Never leave a heartbeat behind, whatever the scenario showed."""
    for folder in folders:
        for file in folder.rglob("beat.pid") if folder.exists() else []:
            try:
                pid = int(file.read_text())
                if os.name == "nt":
                    subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True, check=False)
                else:
                    os.kill(pid, 9)
            except (OSError, ValueError):
                pass


def scenario_stop(env: Env) -> None:
    """Step 15B.2: Stop pressed on the page ends a real run's agent, its child and its heartbeat grandchild; an unrelated
    heartbeat goes on. The page names the run it shows, so a page left from one run cannot stop the next one."""
    page = env.page
    env.start()
    env.open()
    page.take_problems()
    status, project = env.api("POST", "/api/projects", {"path": str(make_repo(env.root / "stopping")), "name": "stopping"})
    file = Path(project["home"]) / "config.json"
    saved = read_json(file)
    saved["execution"] = {"enabled": True, "profile": "standard"}  # recorded, so its agent calls are supervised
    save_json(file, saved)
    env.api("PATCH", "/api/settings", {"selected_project": project["id"], "onboarding_completed": True})
    status, made = env.api("POST", f"/api/projects/{project['id']}/tasks", {
        "title": "Stopped from the page", "description": "Create feature.txt containing the word good.",
        "developer": "claude", "reviewer": "codex"})
    task_id, path = made["id"], Path(project["home"]) / "tasks" / made["id"]
    base = f"/api/projects/{project['id']}/tasks/{task_id}"
    tree, other = env.fixture / "tree", env.root / "unrelated"
    stop_button = "byText('Stop', '.task-head button')"
    unrelated = subprocess.Popen([sys.executable, str(env.fixture / "family.py"), "beat", str(other)])
    developers = lambda: sum(1 for call in env.calls() if call["role"] == "developer")  # noqa: E731
    try:
        _until(lambda: (other / "beat").exists())
        env.control(mode="ok", family=True, develop_seconds=300, messages=3)
        before = developers()
        env.go(f"tasks/{project['id']}/{task_id}")
        env.run_task(recovery=False)
        env.check("the agent works with a child and a heartbeat grandchild", _until(lambda: (tree / "beat").exists(), 60)
                  and _beating(tree))
        env.expect("Stop is offered for the supervised run", f"Boolean({stop_button}) && !{stop_button}.disabled", 30)
        shown = env.api("GET", base)[1]["summary"]["runtime"]["stop"]
        first_run = shown["run_id"]
        env.check("the page reads the run's ID and nothing about its processes",
                  bool(first_run) and shown["via"] == "control" and '"pid"' not in json.dumps(shown), json.dumps(shown))

        # The keyboard opens the confirmation; cancelling it changes nothing.
        page.js(f"({stop_button}.focus(), true)")
        env.check("Stop takes the keyboard focus", page.js(f"document.activeElement === {stop_button}"))
        # Enter as a keyboard sends it to a focused button (with its character, which activates the button).
        enter = {"key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13}
        page.call("Input.dispatchKeyEvent", {"type": "keyDown", "text": "\r", **enter})
        page.call("Input.dispatchKeyEvent", {"type": "keyUp", **enter})
        page.wait("Boolean(q('.dialog'))", 5, "the stop confirmation from the keyboard")
        env.check("the confirmation says what a stop does here", "no other call starts" in page.js("q('.dialog').innerText"))
        env.shot("stop-confirm")
        page.press("Escape")
        env.expect("Escape closes it", "!q('.dialog')", 5)
        env.check("and the run goes on", _beating(tree))
        # Two presses at once open one confirmation.
        page.js(f"((button) => {{ button.click(); button.click(); return true; }})({stop_button})")
        page.wait("Boolean(q('.dialog'))", 5, "the stop confirmation")
        env.check("a double press opens one confirmation", page.js("qa('.dialog').length") == 1)
        page.js("(q('.dialog .btn.danger').click(), true)")
        # A run that answers and ends within one poll of the dashboard (50 ms) is already shown stopped: either toast
        # is right, and "Stopped" only ever comes from the run's own final answer (seen on November 25, 2026).
        env.expect("the page says the stop was requested", "q('#toasts').innerText.includes('Stop requested') "
                   "|| q('#toasts').innerText.includes('Stopped: the run')", 10)
        if "Stopped: the run" in page.js("q('#toasts').innerText"):
            # "Stopped" before the run's final answer would be premature. That answer is written once the run has saved
            # its pause and is never replaced, so both must already be on disk when the page says it.
            said = read_json(path / "control" / f"stop-{first_run}.answer.json")
            at_once = read_json(path / "state.json")
            env.check("the page says Stopped only after the run's final answer and its pause",
                      (said.get("status"), said.get("outcome")) == ("ended", "stopped")
                      and (at_once["status"], at_once["last_error"]["kind"]) == ("paused", "interrupted"),
                      json.dumps({"answer": said, "status": at_once["status"]}))
        request = path / "control" / f"stop-{first_run}.json"
        written = request.read_bytes() if request.exists() else b""
        again = env.api("POST", f"{base}/stop", {"run_id": first_run})
        env.check("asking again changes nothing", again[0] in (200, 202) and request.read_bytes() == written and written, str(again))
        paused = env.wait_state(path, lambda s: s["status"] == "paused", 30)
        env.check("the task paused as interrupted, stopped from the dashboard",
                  paused["last_error"]["kind"] == "interrupted" and paused["last_error"].get("stop", {}).get("reason") == "dashboard_stop",
                  json.dumps(paused["last_error"]))
        env.check("the agent's whole tree stopped", _until(lambda: not _beating(tree, 0.3), 15))
        env.check("an unrelated process goes on", unrelated.poll() is None and _beating(other))
        attempt = paused["execution"]["step"]["attempts"][-1]
        env.check("its call is recorded as stopped with everything it started",
                  (attempt["outcome"], attempt["termination"]) == ("INTERRUPTED", "stopped"), json.dumps(attempt))
        env.check("no other agent call was started", developers() - before == 1)
        env.go(f"tasks/{project['id']}/{task_id}/execution")
        env.expect("the Execution Center says the run stopped", "Boolean(q('.ec-stop[data-stop=STOPPED]')) "
                   "&& q('.ec-stop').innerText.includes('Stopped')", 20)
        env.check("its codes wait in the details", page.js("!q('.ec-stop details').open && q('.ec-stop details').textContent.includes('STOPPED')"))
        env.shot("stop-stopped")

        # Step 15B.3: between the release of the lock and its own end a run is shown ending, never starting, and offers
        # no Stop; the page names no process. A marker of a live process stands in for that run, as the run writes it.
        marker = path / "attached" / f"{unrelated.pid}.json"
        save_json(marker, {"pid": unrelated.pid, "start": procinfo.identity(unrelated.pid), "since": "x",
                           "auto_resume": False, "run_id": first_run, "lock": "released"})
        env.go(f"tasks/{project['id']}/{task_id}")
        env.expect("a run that released the lock is shown ending, not starting",
                   "q('.task-head').innerText.includes('Run ending') && !q('.task-head').innerText.includes('Starting')", 10)
        env.check("an ending run offers no Stop", page.js(f"!{stop_button} || {stop_button}.disabled"))
        shown = env.api("GET", base)[1]["summary"]["runtime"]
        env.check("the backend says it is ending, and names no process",
                  shown["activity"] == "exiting" and not shown["can_start"] and '"pid"' not in json.dumps(shown),
                  json.dumps(shown)[:400])
        env.check("the page shows no process number", "PID" not in page.js("document.body.innerText"))
        env.shot("stop-ending")
        marker.unlink()
        env.expect("once it has ended the task is shown paused", "q('.task-head').innerText.includes('Paused')", 15)

        # A Resume is a new run with a new ID: a page still naming the first one cannot stop it.
        _end_beats(tree)
        shutil.rmtree(tree, ignore_errors=True)
        env.go(f"tasks/{project['id']}/{task_id}")
        env.run_task(recovery=False)
        env.check("the resumed run works", _until(lambda: (tree / "beat").exists(), 60) and _beating(tree))
        env.expect("the resumed run can be stopped too", f"Boolean({stop_button}) && !{stop_button}.disabled", 30)
        stale = env.api("POST", f"{base}/stop", {"run_id": first_run})
        env.check("a page left from the earlier run cannot stop this one",
                  stale[0] == 409 and (stale[1] or {}).get("reason") == "stale_run", str(stale))
        env.check("and the resumed run goes on", _beating(tree))
        # On a phone-sized window Stop stays on the screen and works with a tap.
        page.viewport(390, 844)
        time.sleep(0.4)
        env.check("on a phone-sized window Stop stays on the screen", page.js(
            f"(() => {{ const r = {stop_button}.getBoundingClientRect(); return r.width > 0 && r.left >= 0 && r.right <= innerWidth + 1; }})()"))
        page.js(f"({stop_button}.click(), true)")
        page.wait("Boolean(q('.dialog'))", 5, "the stop confirmation on a phone")
        page.js("(q('.dialog .btn.danger').click(), true)")
        env.shot("stop-phone")
        resumed = env.wait_state(path, lambda s: s["status"] == "paused" and len(s["execution"]["step"]["attempts"]) == 2, 30)
        page.viewport(1440, 900)
        env.check("the resumed run's tree stopped", _until(lambda: not _beating(tree, 0.3), 15))
        env.check("and its call is recorded as stopped", resumed["execution"]["step"]["attempts"][-1]["termination"] == "stopped")
        env.check("the unrelated process still goes on", _beating(other))
        env.check("one agent call per run, none after a stop", developers() - before == 2)
        env.clean_console("stop", allow=("409 (Conflict)",))  # the stale request above
    finally:
        unrelated.kill()
        unrelated.wait(10)
        _end_beats(tree, other)
        env.control(family=False, develop_seconds=0.6)
        if env.server is not None:
            env.stop()


SCENARIO_FUNCTIONS = {"wizard": scenario_wizard, "run": scenario_run, "live": scenario_live, "restart": scenario_restart, "reconnect": scenario_reconnect,
                      "recovery": scenario_recovery, "projects": scenario_projects, "legacy": scenario_legacy, "quality": scenario_quality,
                      "start": scenario_start, "agents": scenario_agents, "criteria": scenario_criteria,
                      "verification": scenario_verification, "execution": scenario_execution,
                      "stop": scenario_stop}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", action="append", choices=SCENARIOS, help="Run only this scenario (repeatable)")
    parser.add_argument("--screenshots", type=Path, help="Save screenshots of key moments in this directory")
    parser.add_argument("--output", type=Path, help="Write a JSON report with checks and timings")
    parser.add_argument("--keep", action="store_true", help="Keep the temporary files after a pass")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")  # page text is printed when a check fails
    # No scenario may open a real folder dialog of the system: the one that tests it gives its own.
    os.environ[picker.SWITCH] = "0"
    executable = browser.find_browser()
    if executable is None:
        print("ui-e2e: SKIPPED (no Chromium-based browser found; set PATCHRONDO_BROWSER to its executable)")
        return 0
    chosen = args.only or list(SCENARIOS)
    page = browser.Page(executable)
    env = Env(page, args.screenshots.resolve() if args.screenshots else None)
    try:
        with patch("patchrondo.app.doctor.check_all", return_value=PROVIDERS):
            for name in chosen:
                print(f"--- {name}", flush=True)
                try:
                    SCENARIO_FUNCTIONS[name](env)
                except Exception as exc:  # noqa: BLE001 - reported as a failed check with the page text
                    try:
                        shown = page.js("document.body.innerText.split(/\\s+/).join(' ').slice(0, 300)")
                        detail = f"{type(exc).__name__}: {exc} | page: {shown}"
                    except Exception:  # noqa: BLE001
                        detail = f"{type(exc).__name__}: {exc}"
                    env.check(f"{name}: scenario completed", False, detail)
                    if env.shots:
                        try:
                            page.screenshot(env.shots / f"failure-{name}.png")
                        except Exception:  # noqa: BLE001
                            pass
                    if env.server is not None:
                        env.stop()
    finally:
        page.close()
    passed = sum(1 for _, ok, _ in env.checks if ok)
    failed = len(env.checks) - passed
    report = {"platform": platform.platform(), "python": platform.python_version(), "browser": executable, "scenarios": chosen,
              "passed": passed, "failed": failed, "timings": env.timings,
              "checks": [{"name": name, "passed": ok, "detail": detail} for name, ok, detail in env.checks]}
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"timings: {json.dumps(env.timings)}")
    if failed or args.keep:
        print(f"Evidence retained: {env.root}")
    else:
        for _ in range(20):
            shutil.rmtree(env.root, ignore_errors=True)
            if not env.root.exists():
                break
            time.sleep(0.3)
    print(f"RESULT: ui-e2e {'PASS' if not failed else 'FAIL'} ({passed} passed, {failed} failed; scripted providers, "
          f"{Path(executable).stem} headless)")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
