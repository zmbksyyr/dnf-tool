"""Adapters around the products' actual build/check commands, with raw logs."""
import argparse
import ast
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import re


RESOURCE_TESTS = (
    "TestObservedMPExhaustionFallsBackToNormalAttackAndResumesAfterRecovery",
    "TestZeroMPKeepsFreeSkillsAndUsesTheirLearnedLevel",
    "TestSimplePaymentRequiresCurrentMPWithoutClientModifierInputs",
    "TestSimplePaymentUsesBaseCostForAllSkillStatesDespiteWeaponModifiers",
    "TestDungeonResourceRejectsWrappedNegativeValues",
    "TestObservedResourcesAreRetainedWithoutInventingUnknownMaxima",
    "TestSimpleRecoveryUsesElapsedTicksCapsAndKeepsPendingSync",
    "TestSimpleRecoveryPausesForLoadingInactivityAndDeath",
    "TestResourceSyncSendsOnlyObservedValuesAndRetriesFailedSend",
    "TestSkillPaymentTravelsWithStateAndReliableRetryDoesNotPayAgain",
    "TestFailedSkillSendKeepsMPAndAffordableSkillSelection",
    "TestSimulatedReceivedHitSendsAndCommitsOnceAcrossTicksAndRetry",
    "TestSimulatedReceivedHitGatesAndFailedSend",
    "TestSimulatedResourcesSupportEveryJobAndPreserveConsumption",
    "TestPlayerResourcesSurviveRoomChangeWithoutRetainingCoordinates",
)


def resource_test_report(output, returncode):
    events = []
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("Package") == "robot/internal/protocol/dnf":
            events.append(event)
    terminal = [event for event in events if "Test" in event and event.get("Action") in ("pass", "fail", "skip")]
    roots = [event for event in terminal if "/" not in event["Test"]]
    failures = [event["Test"] for event in terminal if event["Action"] == "fail"]
    skipped = [event["Test"] for event in terminal if event["Action"] == "skip"]
    packages = [event["Action"] for event in events if "Test" not in event and event.get("Action") in ("pass", "fail", "skip")]
    passed = (returncode == 0 and packages == ["pass"] and len(roots) == len(RESOURCE_TESTS)
              and {event["Test"] for event in roots} == set(RESOURCE_TESTS)
              and all(event["Action"] == "pass" for event in roots) and not failures and not skipped)
    return {"passed": passed, "required_tests": list(RESOURCE_TESTS),
            "tests": {event["Test"]: event["Action"] for event in roots},
            "failed_tests": failures, "skipped_tests": skipped,
            "subtests": {event["Test"]: event["Action"] for event in terminal if "/" in event["Test"]},
            "scope": "Selected production source functions and actual UDP loopback; not a real client/live-server resource acceptance"}


def gm_selection(source, prefixes, group):
    """Resolve explicit selection against the actual existing case registry."""
    selected = []
    for path in sorted((source / "tools/regress").glob("cases_*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in node.decorator_list:
                if not (isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute)
                        and decorator.func.attr == "case" and decorator.args):
                    continue
                name = ast.literal_eval(decorator.args[0])
                case_group = next((ast.literal_eval(k.value) for k in decorator.keywords if k.arg == "group"), "always")
                if (group == "all" or case_group == group) and any(name.startswith(p) for p in prefixes):
                    selected.append(name)
    unmatched = [p for p in prefixes if not any(name.startswith(p) for name in selected)]
    if unmatched:
        raise ValueError("No existing GM cases for requested prefix/group: " + ", ".join(unmatched))
    return sorted(selected)


def gm_report(output, expected_cases, returncode):
    cases = {}
    for line in output.splitlines():
        match = re.match(r"^([A-Za-z0-9_.]+)\s+(pass|fail|skip)\s*(.*)$", line)
        if match:
            cases[match[1]] = {"status": match[2], "reason": match[3]}
    counts = {status: sum(row["status"] == status for row in cases.values()) for status in ("pass", "fail", "skip")}
    summary = re.search(r"^合计 (\d+)：pass (\d+) · fail (\d+) · skip (\d+)\s*$", output, re.MULTILINE)
    complete = (returncode in (0, 1) and set(cases) == set(expected_cases) and bool(expected_cases)
                and summary is not None and tuple(map(int, summary.groups())) ==
                (len(expected_cases), counts["pass"], counts["fail"], counts["skip"]))
    return {"cases": cases, "counts": counts, "expected_cases": expected_cases,
            "missing_cases": sorted(set(expected_cases) - set(cases)),
            "collection_complete": complete,
            "passed": complete and returncode == 0 and counts["pass"] == len(expected_cases)}


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def gm_build_identity(directory, expected_commit):
    executable = directory / "DNF_GM.exe"
    receipt_path = directory / "build-receipt.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    actual = sha256(executable)
    if (receipt["output_sha256"] != actual or receipt["source_dirty"]
            or receipt["source_commit"] != expected_commit):
        raise ValueError("GM build receipt does not match its binary and current clean source commit")
    return {"sha256": actual, "source_commit": receipt["source_commit"], "receipt": str(receipt_path),
            "source_binary": str(executable)}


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
    parser.add_argument("operation", choices=("resources", "native-build", "robot-test", "robot-resource-test", "robot-build", "gm-regress"))
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--observation-dir", required=True, type=Path)
    parser.add_argument("--native-local", type=Path, help="existing compiler cache, read-only")
    parser.add_argument("--case-prefix", action="append", default=[], help="existing GM regression case prefix")
    parser.add_argument("--case-group", choices=("always", "manual", "all"), default="always")
    parser.add_argument("--collect", action="store_true", help="GM: successful collection exits zero; named checks still decide each case")
    parser.add_argument("--server-platform", choices=("windows", "linux"), default="windows")
    parser.add_argument("--gm-build-dir", type=Path, help="verified independent GM build; overrides environment selection")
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
        from runtime_context import runtime_session
        expected_cases = gm_selection(workspace / "src/dnf-gm", args.case_prefix, args.case_group)
        runtime = runtime_session(workspace, args.server_platform)
        build = workspace / "x/dnf-tool/sessions/gm"
        build.mkdir(parents=True, exist_ok=True)
        executable = build / "DNF_GM.exe"
        source_executable = Path(runtime["package"]) / "resources/DNF_GM.exe"
        settings = json.loads((workspace / "x/dnf-tool/environment.json").read_text(encoding="utf-8-sig"))
        gm_build = args.gm_build_dir or (Path(settings["gm_build"]) if settings.get("gm_build") else None)
        if gm_build:
            source = workspace / "src/dnf-gm"
            if subprocess.check_output(["git", "-C", str(source), "status", "--porcelain"], text=True).strip():
                raise ValueError("Build and verify the current clean GM source before selecting its independent binary")
            expected_commit = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
            facts["gm_binary"] = gm_build_identity(gm_build.resolve(strict=True), expected_commit)
            source_executable = Path(facts["gm_binary"]["source_binary"])
        else:
            facts["gm_binary"] = {"source_binary": str(source_executable), "sha256": sha256(source_executable)}
        if not executable.is_file() or sha256(executable) != sha256(source_executable):
            shutil.copy2(source_executable, executable)
        facts["gm_binary"]["observed_binary"] = str(executable)
        dependencies = settings.get("python_dependency_paths", [])
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1", PYTHONDONTWRITEBYTECODE="1", DNF_GM_BUILD=str(build))
        env["PYTHONPATH"] = os.pathsep.join(dependencies + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
        # Preserve Python stacks if an existing case blocks inside a Win32 call
        # after its watchdog has closed the GUI. This is diagnostic output only.
        launch = "import faulthandler,runpy,sys;faulthandler.dump_traceback_later(90,repeat=True);sys.argv=sys.argv[1:];runpy.run_path(sys.argv[0],run_name='__main__')"
        argv = [sys.executable, "-B", "-u", "-c", launch, "tools/regress.py", "--group", args.case_group, "--timeout", "120"]
        for prefix in args.case_prefix:
            argv += ["--only", prefix]
        result = run(argv, workspace / "src/dnf-gm", directory, env)
        output = (directory / "child.stdout.txt").read_text(encoding="utf-8", errors="replace")
        facts.update(gm_report(output, expected_cases, result["returncode"]))
        facts.update(runtime=runtime, command=result,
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
                facts["source_commit"] = subprocess.check_output(["git", "-C", str(robot), "rev-parse", "HEAD"], text=True).strip()
                facts["source_dirty"] = bool(subprocess.check_output(["git", "-C", str(robot), "status", "--porcelain"], text=True).strip())
                binary = directory / ("robot.exe" if host == "windows" else "robot")
                argv = [go, "build", "-p", "4", "-trimpath", "-o", str(binary), "./cmd/robot"]
            elif args.operation == "robot-resource-test":
                facts["source_commit"] = subprocess.check_output(["git", "-C", str(robot), "rev-parse", "HEAD"], text=True).strip()
                facts["source_dirty"] = bool(subprocess.check_output(["git", "-C", str(robot), "status", "--porcelain"], text=True).strip())
                selection = "^(" + "|".join(re.escape(name) for name in RESOURCE_TESTS) + ")$"
                argv = [go, "test", "-count=1", "-timeout=90s", "-json", "-run", selection, "./internal/protocol/dnf"]
            else:
                argv = [go, "test", "-p", "4", "-count=1", "-timeout=180s", "-json", "./..."]
            result = run(argv, robot, directory, env)
            facts.update(passed=result["returncode"] == 0, command=result)
            if args.operation == "robot-build" and facts["passed"]:
                facts.update(binary=str(binary), sha256=sha256(binary), scope="Build only; not runtime acceptance")
            if args.operation == "robot-resource-test":
                facts.update(resource_test_report((directory / "child.stdout.txt").read_text(encoding="utf-8"), result["returncode"]))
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
    successful = facts["collection_complete"] if args.operation == "gm-regress" and args.collect else facts["passed"]
    return 0 if successful else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
