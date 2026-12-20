"""Check tracked documentation conventions offline, including new pages before commit."""
from __future__ import annotations

from collections import Counter
import contextlib
from copy import deepcopy
import io
import json
from pathlib import Path
import re
import shlex
import sys
import tomllib
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from patchrondo import cli, core


def headings(text):
    seen = set()
    for title in re.findall(r"^#{1,6} (.+)$", text, re.M):
        base = re.sub(r"[^\w -]", "", title.strip().lower()).replace(" ", "-")
        slug = base
        n = 0
        while slug in seen:
            n += 1
            slug = f"{base}-{n}"
        seen.add(slug)
    return seen | set(re.findall(r'<a (?:id|name)="([^"]+)"', text))


def examples(lang, block, parser):
    if lang == "json":
        json.loads(block)
    if lang in ("bash", "sh", "shell"):
        for line in block.replace(chr(92) + "\n", " ").splitlines():
            if line.startswith("patchrondo "):
                args = shlex.split(line, comments=True)
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    try:
                        parser.parse_args(args[1:])
                    except SystemExit as exc:
                        if exc.code:
                            raise ValueError(f"unknown command or arguments: {line}") from exc


def check(root):
    files = [root / n for n in ("README.md", "CONTRIBUTING.md", "SECURITY.md", "CHANGELOG.md")]
    files.extend(sorted((root / "docs").rglob("*.md")))
    pages = {}
    errors = []
    stats = Counter()
    parser = cli.parser()
    for path in files:
        raw = path.read_bytes()
        if b"\r" in raw or not raw.endswith(b"\n"):
            errors.append(f"{path.name}: expected LF and final newline")
        text = raw.decode("utf-8")
        for m in re.finditer(r"^```(\w*)[^\n]*\n(.*?)^```[ \t]*$", text, re.M | re.S):
            lang, block = m.groups()
            stats[lang] += 1
            try:
                examples(lang, block, parser)
                if path.name == "configuration.md" and lang == "json":
                    cfg = json.loads(block)
                    expected = deepcopy(core.DEFAULT_CONFIG)
                    expected["repository"] = "/example/shop"
                    if cfg != expected:
                        raise ValueError("defaults differ from core.DEFAULT_CONFIG")
                    cfg["repository"] = str(root / "example-shop")
                    core.validate_config(cfg, root / "example-home")
            except ValueError as exc:
                errors.append(f"{path.name}:{text.count(chr(10), 0, m.start()) + 1}: {exc}")
        pages[path] = re.sub(r"^```.*?^```[ \t]*$", "", text, flags=re.M | re.S)
    ids = {p: headings(t) for p, t in pages.items()}
    graph = {p: set() for p in pages}
    for path, text in pages.items():
        for url in re.findall(r"\]\(([^ )\n]+)", text):
            if url.startswith(("https://", "http://", "mailto:")):
                continue
            stats["links"] += 1
            name, _, anchor = unquote(url).partition("#")
            target = (path.parent / name).resolve() if name else path
            if not target.is_relative_to(root) or not target.exists():
                errors.append(f"{path.name}: missing {url}")
            elif target in pages:
                graph[path].add(target)
                if anchor and anchor not in ids[target]:
                    errors.append(f"{path.name}: missing anchor {url}")
    pending = [root / "README.md"]
    reached = set()
    while pending:
        node = pending.pop()
        reached.add(node)
        pending.extend(graph[node] - reached)
    errors.extend(f"unreachable: {p.relative_to(root)}" for p in sorted(set(files) - reached))
    version = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    if f"Package metadata: **{version}**" not in pages[root / "docs/STATUS.md"]:
        errors.append("STATUS.md: package version mismatch")
    modules = list((root / "src/patchrondo").glob("*.py"))
    inventory = pages[root / "docs/architecture/overview.md"]
    listed = set(re.findall(r"`([a-z_]+\.py)`", inventory))
    expected = {p.name for p in modules if not p.name.startswith("__")}
    errors.extend(f"module inventory mismatch: {m}" for m in sorted(listed ^ expected))
    source = "\n".join(p.read_text(encoding="utf-8") for p in modules)
    pattern = r"\bPATCHRONDO_[A-Z0-9_]+\b"
    documented = set(re.findall(pattern, pages[root / "docs/reference/environment-variables.md"]))
    errors.extend(f"environment variable mismatch: {v}" for v in sorted(set(re.findall(pattern, source)) ^ documented))
    print(f"{len(files)} pages, {stats['links']} local links, {stats['json']} JSON blocks, {len(errors)} errors")
    for error in errors:
        print(error)
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(check(ROOT))
