"""Adapters around the products' actual build/check commands, with raw logs."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run(argv, cwd, directory, env):
    started = time.monotonic()
    record = {"argv": argv, "cwd": str(cwd), "started_at": datetime.now(timezone.utc).isoformat()}
    with (directory / "child.stdout.txt").open("wb") as stdout, (directory / "child.stderr.txt").open("wb") as stderr:
        result = subprocess.run(argv, cwd=cwd, env=env, stdout=stdout, stderr=stderr)
    record.update(returncode=result.returncode, elapsed_seconds=round(time.monotonic() - started, 3),
                  finished_at=datetime.now(timezone.utc).isoformat())
    (directory / "child.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("resources", "native-build", "robot-test", "robot-build", "gm-regress"))
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--observation-dir", required=True, type=Path)
    parser.add_argument("--native-local", type=Path, help="existing compiler cache, read-only")
    parser.add_argument("--case-prefix", action="append", default=[], help="existing GM regression case prefix")
    args = parser.parse_args()
    workspace, directory = args.workspace.resolve(), args.observation_dir.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    if directory.is_relative_to(workspace / "src"):
        raise ValueError("observation output must stay outside source")
    host = "windows" if os.name == "nt" else "linux"
    facts = {"operation": args.operation, "platform": host, "passed": False}
    if args.operation == "resources":
        resources = workspace / "src/dnf-native/resources"
        expected = json.loads((resources / "baseline.json").read_text(encoding="utf-8"))["files"]
        rows = {}
        for name, spec in expected.items():
            path = resources / name
            actual = {"bytes": path.stat().st_size, "sha256": sha256(path)}
            rows[name] = dict(actual, matched=actual == spec)
        facts.update(passed=all(row["matched"] for row in rows.values()), resources=rows,
                     scope="Pinned input identity only; no runtime acceptance")
    elif args.operation == "gm-regress":
        if host != "windows" or not args.case_prefix:
            raise ValueError("gm-regress needs Windows and explicit --case-prefix selection")
        from runtime_context import windows_session
        import re
        runtime = windows_session(workspace)
        build = workspace / "x/dnf-tool/sessions/gm"
        build.mkdir(parents=True, exist_ok=True)
        shutil.copy2(Path(runtime["package"]) / "resources/DNF_GM.exe", build / "DNF_GM.exe")
        settings = json.loads((workspace / "x/dnf-tool/environment.json").read_text(encoding="utf-8-sig"))
        dependencies = settings.get("python_dependency_paths", [])
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1", PYTHONDONTWRITEBYTECODE="1", DNF_GM_BUILD=str(build))
        env["PYTHONPATH"] = os.pathsep.join(dependencies + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
        argv = [sys.executable, "-B", "tools/regress.py", "--group", "always", "--timeout", "120"]
        for prefix in args.case_prefix:
            argv += ["--only", prefix]
        result = run(argv, workspace / "src/dnf-gm", directory, env)
        output = (directory / "child.stdout.txt").read_text(encoding="utf-8", errors="replace")
        cases = {}
        for line in output.splitlines():
            match = re.match(r"^([A-Za-z0-9_.]+)\s+(pass|fail|skip)\s*(.*)$", line)
            if match:
                cases[match[1]] = {"status": match[2], "reason": match[3]}
        facts.update(runtime=runtime, command=result, cases=cases,
                     counts={status: sum(row["status"] == status for row in cases.values()) for status in ("pass", "fail", "skip")},
                     passed=result["returncode"] == 0 and bool(cases) and all(row["status"] == "pass" for row in cases.values()),
                     scope="Selected existing GM UI/data regressions only; skip is not acceptance")
    else:
        # Linux permission tests need a POSIX filesystem; DrvFS reports mode 777.
        # Only ephemeral compiler/test files use ext4; logs and results stay in x.
        temporary = Path("/tmp/dnf-tool") if host == "linux" else workspace / "x/dnf-tool/tmp" / host
        temporary.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1",
                   CGO_ENABLED="0", GOPROXY="off", GOMAXPROCS="4",
                   GOTMPDIR=str(temporary), TMP=str(temporary), TEMP=str(temporary))
        facts["temporary_root"] = str(temporary)
        robot = workspace / "src/dnf-robot"
        if args.operation == "native-build":
            native_local = args.native_local or (Path(os.environ["DNF_NATIVE_LOCAL"]) if os.environ.get("DNF_NATIVE_LOCAL") else None)
            settings_path = workspace / "x/dnf-tool/environment.json"
            if not native_local and settings_path.is_file():
                settings = json.loads(settings_path.read_text(encoding="utf-8-sig"))
                if settings.get("native_local"):
                    native_local = Path(settings["native_local"])
            if host != "windows" or not native_local:
                raise ValueError("native-build needs Windows and --native-local")
            build_root = workspace / "x/dnf-tool/products/windows/dnf-native-output"
            modules = workspace / "x/go-mod"
            if modules.is_dir() and not (build_root / ".go-mod").exists():
                shutil.copytree(modules, build_root / ".go-mod")
            env.update(DNF_NATIVE_LOCAL=str(native_local),
                       DNF_NATIVE_OUTPUT_ROOT=str(workspace / "x/dnf-tool/products/windows"))
            env["PATH"] = str(Path(shutil.which("go")).parent) + os.pathsep + env["PATH"]
            package = build_root.parent / "packages" / directory.parents[1].name
            argv = [sys.executable, "-B", "tools/build_all.py", "--output", str(package)]
            result = run(argv, workspace / "src/dnf-native", directory, env)
            facts.update(passed=result["returncode"] == 0, command=result,
                         package=str(package), scope="Build only; not runtime acceptance")
        else:
            local_go = Path("/usr/local/go/bin/go")
            go = str(local_go) if host == "linux" and local_go.is_file() else shutil.which("go")
            if not go:
                raise ValueError("Go toolchain is unavailable")
            module_cache = workspace / "x/go-mod" if host == "windows" else Path("/root/gomodcache")
            if module_cache.is_dir():
                env["GOMODCACHE"] = str(module_cache)
            cache = workspace / "x/dnf-tool/cache" / host
            cache.mkdir(parents=True, exist_ok=True)
            env["GOCACHE"] = str(cache)
            if args.operation == "robot-build":
                binary = directory / ("robot.exe" if host == "windows" else "robot")
                argv = [go, "build", "-p", "4", "-trimpath", "-o", str(binary), "./cmd/robot"]
            else:
                argv = [go, "test", "-p", "4", "-count=1", "-timeout=180s", "-json", "./..."]
            result = run(argv, robot, directory, env)
            facts.update(passed=result["returncode"] == 0, command=result)
            if args.operation == "robot-build" and facts["passed"]:
                facts.update(binary=str(binary), sha256=sha256(binary), scope="Build only; not runtime acceptance")
            if args.operation == "robot-test":
                events = []
                for line in (directory / "child.stdout.txt").read_text(encoding="utf-8", errors="replace").splitlines():
                    try:
                        events.append(json.loads(line))
                    except ValueError:
                        continue
                facts["packages"] = [{"package": e["Package"], "status": e["Action"]} for e in events
                                     if "Test" not in e and e.get("Action") in ("pass", "fail", "skip")]
                facts["skipped_tests"] = [e["Package"] + "/" + e["Test"] for e in events
                                          if e.get("Action") == "skip" and "Test" in e]
                facts["failed_tests"] = [e["Package"] + "/" + e["Test"] for e in events
                                         if e.get("Action") == "fail" and "Test" in e]
                facts["passed"] = facts["passed"] and bool(facts["packages"]) and not facts["failed_tests"]
                facts["scope"] = "Source tests only; skipped integration tests are not runtime passes"
    (directory / "facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(facts, ensure_ascii=False, indent=2))
    return 0 if facts["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
