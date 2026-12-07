#!/usr/bin/env python3
"""Report governance metrics for the four sibling DNF repositories.

Read-only: no build, no test run, no file writes inside the repositories.
The numbers are meant to show a trend between governance waves, not to be a
precise code-quality score.

Usage:
    python -B tools/governance_metrics.py                 # markdown table
    python -B tools/governance_metrics.py --format json
    python -B tools/governance_metrics.py --root ../..    # where the siblings live

Default root is the directory that contains dnf-tool (its parent).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPOS = ("dnf-gm", "dnf-native", "dnf-robot", "dnf-tool")
CODE_EXT = {".c", ".h", ".cpp", ".go", ".py", ".lua", ".js", ".s", ".S"}
SKIP_DIRS = {".git", "__pycache__", "node_modules", "third_party", "x"}
TODO = re.compile(r"\b(TODO|FIXME|HACK|XXX)\b")
HEX64 = re.compile(r"\b[0-9a-f]{64}\b")
CONVENTIONAL = re.compile(r"^(feat|fix|refactor|style|perf|test|docs|build|ci|chore)(\([^)]*\))?!?: ")


def walk(root: Path):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            yield Path(dirpath) / name


def git(repo: Path, *args):
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                            encoding="utf-8", errors="replace")
    return result.stdout if result.returncode == 0 else ""


def count_lines(path: Path) -> int:
    try:
        with open(path, "rb") as stream:
            return sum(1 for _ in stream)
    except OSError:
        return 0


def metrics(repo: Path):
    info = {"name": repo.name}
    docs_total = docs_root = docs_active = docs_files = 0
    source_files = source_lines = 0
    test_files = 0
    markers = hex64 = 0
    largest = []
    for path in walk(repo):
        rel = path.relative_to(repo)
        suffix = path.suffix
        if suffix == ".md":
            size = path.stat().st_size
            docs_total += size
            docs_files += 1
            if rel.parent == Path("."):
                docs_root += size
            if "archive" not in rel.parts:
                docs_active += size
        if suffix in CODE_EXT:
            lines = count_lines(path)
            source_files += 1
            source_lines += lines
            if "test" in path.name or "_test" in path.name:
                test_files += 1
            largest.append((lines, str(rel)))
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = ""
            if "test" not in path.name and path.name != "governance_metrics.py":
                markers += len(TODO.findall(text))
                hex64 += len(HEX64.findall(text))
    largest.sort(reverse=True)
    commits = git(repo, "log", "--pretty=format:%s").splitlines()
    conventional = sum(1 for subject in commits if CONVENTIONAL.match(subject))
    info.update({
        "docs_total_bytes": docs_total,
        "docs_root_bytes": docs_root,
        "docs_active_bytes": docs_active,
        "docs_files": docs_files,
        "source_files": source_files,
        "source_lines": source_lines,
        "test_files": test_files,
        "markers": markers,
        "hex64": hex64,
        "largest": [{"lines": lines, "path": path} for lines, path in largest[:5]],
        "commits": len(commits),
        "conventional": conventional,
        "conventional_pct": round(100 * conventional / len(commits), 1) if commits else 0.0,
        "branch": git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip(),
        "head": git(repo, "rev-parse", "--short", "HEAD").strip(),
    })
    return info


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--format", choices=("md", "json"), default="md")
    args = parser.parse_args()
    missing = [name for name in REPOS if not (args.root / name / ".git").exists()]
    if missing:
        print(f"missing repositories under {args.root}: {', '.join(missing)}", file=sys.stderr)
        return 2

    data = [metrics(args.root / name) for name in REPOS]
    if args.format == "json":
        print(json.dumps({"root": str(args.root), "repos": data}, ensure_ascii=False, indent=2))
        return 0

    header = ("仓库", "文档 KB", "根文档 KB", "活跃 KB", "源文件", "源码行", "测试文件", "长文件", "TODO", "哈希", "提交", "规范%")
    print("| " + " | ".join(header) + " |")
    print("|" + "---|" * len(header))
    for item in data:
        largest = f"{item['largest'][0]['lines']} 行 {Path(item['largest'][0]['path']).name}" if item["largest"] else "-"
        print("| " + " | ".join([
            item["name"],
            f"{item['docs_total_bytes'] / 1024:.0f}",
            f"{item['docs_root_bytes'] / 1024:.0f}",
            f"{item['docs_active_bytes'] / 1024:.0f}",
            str(item["source_files"]),
            str(item["source_lines"]),
            str(item["test_files"]),
            largest,
            str(item["markers"]),
            str(item["hex64"]),
            str(item["commits"]),
            f"{item['conventional_pct']:.0f}",
        ]) + " |")
    print()
    for item in data:
        print(f"- {item['name']}: {item['branch']}@{item['head']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
