"""Read-only, shared observation of all product repositories and this tool."""
import argparse
import json
from pathlib import Path
import platform
import subprocess
import sys


def git(repo, *arguments):
    try:
        result = subprocess.run(["git", "-C", str(repo), *arguments], capture_output=True,
                                encoding="utf-8", errors="replace", timeout=15)
        return result.stdout.strip() if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def inventory(workspace):
    repos = {}
    for name in ("dnf-native", "dnf-gm", "dnf-robot", "dnf-tool"):
        path = workspace / "src" / name
        commit = git(path, "rev-parse", "HEAD") if (path / ".git").exists() else None
        status = git(path, "status", "--porcelain") if commit else None
        repos[name] = {"exists": path.is_dir(), "git_available": commit is not None,
                       "commit": commit, "branch": git(path, "branch", "--show-current") if commit else None,
                       "dirty": bool(status) if status is not None else None,
                       "changes": status.splitlines() if status is not None else None}
    return {"os": platform.system().lower(), "python": platform.python_version(),
            "python_executable": sys.executable, "workspace": str(workspace), "repos": repos}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(inventory(args.workspace), ensure_ascii=False))
