"""Small declarative acceptance runner; no product-specific business logic."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import uuid


ROOT = Path(__file__).resolve().parents[1]
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
MISSING = object()


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def pointer(document, path):
    if path == "":
        return document
    if not isinstance(path, str) or not path.startswith("/"):
        raise ValueError("JSON pointer 必须为空字符串或以 / 开头")
    value = document
    for token in path[1:].split("/"):
        key = token.replace("~1", "/").replace("~0", "~")
        if isinstance(value, dict):
            value = value.get(key, MISSING)
        elif isinstance(value, list) and key.isdecimal() and int(key) < len(value):
            value = value[int(key)]
        else:
            return MISSING
    return value


def load_cases(path):
    """Read catalog.json and merge its case_files; no semantic validation."""
    catalog = json.loads(path.read_text(encoding="utf-8-sig"))
    source_files = catalog.pop("case_files", [])
    if not isinstance(source_files, list) or any(not isinstance(name, str) for name in source_files):
        raise ValueError("case_files 必须为文件名数组")
    for name in source_files:
        data = (path.parent / name).read_bytes()
        additional = json.loads(data.decode("utf-8-sig"))
        if not isinstance(additional, list):
            raise ValueError(f"{name}: 必须为验收项数组")
        catalog.setdefault("cases", []).extend(additional)
        catalog.setdefault("catalog_sources", {})[name] = hashlib.sha256(data).hexdigest()
    return catalog


def validate_catalog(catalog):
    """Return every problem found; an empty list means the catalog is valid.

    Reporting all problems at once matters for a 187-case catalog: the old
    validator stopped at the first one, so fixing a typo exposed the next.
    """
    problems = []
    if catalog.get("version") != 1:
        problems.append("不支持的清单版本")
    for section in ("profiles", "tools", "batches"):
        value = catalog.get(section)
        if not isinstance(value, dict) or not value:
            problems.append(f"{section} 必须是非空对象")
        elif any(not ID.fullmatch(key) for key in value):
            problems.append(f"{section} 含无效编号")
    profiles = catalog.get("profiles")
    if isinstance(profiles, dict):
        for name, profile in profiles.items():
            if not isinstance(profile, dict) or profile.get("os") not in ("windows", "linux"):
                problems.append(f"{name}: 不支持的平台")
    tools = catalog.get("tools")
    if isinstance(tools, dict):
        for name, tool in tools.items():
            if not isinstance(tool, dict):
                problems.append(f"{name}: 工具定义必须是对象")
                continue
            argv = tool.get("argv")
            if not isinstance(argv, list) or not argv or any(not isinstance(v, str) for v in argv):
                problems.append(f"{name}: argv 必须为非空字符串数组")
            timeout = tool.get("timeout", 60)
            if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
                problems.append(f"{name}: timeout 必须为有限正数")
            if not isinstance(tool.get("stage", 0), int):
                problems.append(f"{name}: stage 必须为整数")
    cases = catalog.get("cases")
    identifiers = set()
    if not isinstance(cases, list) or not cases:
        problems.append("cases 必须为非空数组")
    else:
        for case in cases:
            if not isinstance(case, dict):
                problems.append("验收项必须是对象")
                continue
            name = case.get("id", "")
            if not ID.fullmatch(name) or name in identifiers:
                problems.append(f"验收项编号无效或重复: {name}")
            identifiers.add(name)
            if not case.get("title") or not case.get("expected"):
                problems.append(f"{name}: 缺少标题或通过条件")
            case_profiles = case.get("profiles")
            if not case_profiles or not isinstance(profiles, dict) or set(case_profiles) - profiles.keys():
                problems.append(f"{name}: 缺少或引用未知平台")
            mode = case.get("mode")
            if mode not in ("planned", "automated"):
                problems.append(f"{name}: mode 必须为 planned 或 automated")
            checks = case.get("checks", [])
            if not isinstance(checks, list):
                problems.append(f"{name}: checks 必须是数组")
                checks = []
            if mode == "automated" and not checks:
                problems.append(f"{name}: 自动验收项必须有实际检查")
            if mode == "planned" and checks:
                problems.append(f"{name}: 待实现项不能带自动检查")
            for check in checks:
                if not isinstance(check, dict):
                    problems.append(f"{name}: 检查必须是对象")
                    continue
                if not isinstance(tools, dict) or check.get("tool") not in tools:
                    problems.append(f"{name}: 引用未知工具")
                kind = check.get("kind")
                if kind not in ("json_equals", "stdout_contains", "returncode"):
                    problems.append(f"{name}: 未知检查类型")
                if "expected" not in check:
                    problems.append(f"{name}: 检查缺少 expected")
                if kind == "json_equals":
                    try:
                        pointer({}, check.get("pointer"))
                    except ValueError as error:
                        problems.append(f"{name}: {error}")
                if kind == "stdout_contains" and (not isinstance(check.get("expected"), str) or not check.get("expected")):
                    problems.append(f"{name}: stdout_contains 需要非空字符串")
            comparisons = case.get("compare", [])
            if not isinstance(comparisons, list):
                problems.append(f"{name}: compare 必须是数组")
                comparisons = []
            check_tools = {c.get("tool") for c in checks if isinstance(c, dict)}
            for comparison in comparisons:
                if not isinstance(comparison, dict) or comparison.get("tool") not in check_tools:
                    problems.append(f"{name}: 对照工具必须也用于本项检查")
                    continue
                try:
                    pointer({}, comparison.get("pointer"))
                except ValueError as error:
                    problems.append(f"{name}: {error}")
                if not isinstance(case_profiles, list) or not {"linux", "windows"}.issubset(case_profiles):
                    problems.append(f"{name}: 双端对照需要 linux 和 windows")
    if isinstance(catalog.get("batches"), dict):
        for name, batch in catalog["batches"].items():
            selected = batch.get("cases", []) if isinstance(batch, dict) else []
            if not selected or (selected != ["*"] and set(selected) - identifiers):
                problems.append(f"{name}: 批次为空或引用未知验收项")
    return problems


def load_catalog(path):
    """Merged and validated catalog; raises ValueError listing every problem."""
    catalog = load_cases(path)
    problems = validate_catalog(catalog)
    if problems:
        raise ValueError("\n".join(problems))
    return catalog


def select_cases(catalog, batch, identifiers=None):
    if identifiers:
        selected = set(identifiers)
        unknown = selected - {case["id"] for case in catalog["cases"]}
        if unknown:
            raise ValueError(f"未知验收项: {', '.join(sorted(unknown))}")
    else:
        if batch not in catalog["batches"]:
            raise ValueError(f"未知批次: {batch}")
        selected = set(catalog["batches"][batch]["cases"])
    return [case for case in catalog["cases"] if "*" in selected or case["id"] in selected]


def linux_path(path):
    value = str(path).replace("\\", "/")
    if re.match(r"^[A-Za-z]:/", value):
        return f"/mnt/{value[0].lower()}/{value[3:]}"
    if value.startswith("/"):
        return value
    raise ValueError(f"无法推导 WSL 路径: {path}")


def command_for(tool, profile, workspace, distro, linux_workspace=None, observation_dir=None):
    host = "windows" if os.name == "nt" else "linux"
    remote = host == "windows" and profile["os"] == "linux"
    if profile["os"] != host and not remote:
        return None
    variables = {
        "python": "python3" if remote else sys.executable,
        "tool_root": linux_path(ROOT) if remote else str(ROOT),
        "workspace": (linux_workspace or linux_path(workspace)) if remote else str(workspace),
        "platform": profile["os"],
    }
    if observation_dir is not None:
        variables["observation_dir"] = linux_path(observation_dir) if remote else str(observation_dir)

    def expand(value):
        for key, replacement in variables.items():
            value = value.replace("{" + key + "}", replacement)
        return value

    argv = [expand(value) for value in tool["argv"]]
    cwd = expand(tool.get("cwd", "{workspace}"))
    if remote:
        # Older WSL installations lack --cd. Set cwd without invoking a shell.
        change_directory = "import os,sys; os.chdir(sys.argv[1]); os.execvp(sys.argv[2],sys.argv[2:])"
        argv = ["wsl.exe", "-d", distro, "--", "python3", "-c", change_directory, cwd, "env",
                "PYTHONIOENCODING=utf-8", "PYTHONDONTWRITEBYTECODE=1",
                "timeout", "--kill-after=3s", f"{tool.get('timeout', 60)}s", *argv]
        cwd = str(workspace)
    return argv, cwd, remote


def stop_process(process):
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if process.poll() is None:
        process.kill()
    process.wait()


def execute_tool(name, tool, profile_name, profile, workspace, run_dir, distro, linux_workspace):
    directory = run_dir / profile_name / name
    directory.mkdir(parents=True)
    result = {"tool": name, "profile": profile_name, "started_at": utc_now(),
              "status": "ERROR", "returncode": None, "timed_out": False,
              "stdout": f"{profile_name}/{name}/stdout.txt",
              "stderr": f"{profile_name}/{name}/stderr.txt"}
    stdout_path, stderr_path = directory / "stdout.txt", directory / "stderr.txt"
    stdout_path.touch()
    stderr_path.touch()
    try:
        command = command_for(tool, profile, workspace, distro, linux_workspace, directory)
        if command is None:
            result.update(status="UNAVAILABLE", reason="当前宿主不支持此平台执行")
        else:
            argv, cwd, remote = command
            result.update(argv=argv, cwd=cwd)
            environment = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
            options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
            with stdout_path.open("wb") as stdout, stderr_path.open("wb") as stderr:
                process = subprocess.Popen(argv, cwd=cwd, env=environment,
                                           stdout=stdout, stderr=stderr, **options)
                try:
                    result["returncode"] = process.wait(timeout=tool.get("timeout", 60) + (10 if remote else 0))
                except subprocess.TimeoutExpired:
                    stop_process(process)
                    result.update(timed_out=True, reason="工具执行超时", returncode=process.returncode)
            if not result["timed_out"]:
                result["status"] = "OK"
            if remote and result["returncode"] in (124, 137):
                result.update(status="ERROR", timed_out=True, reason="Linux 工具执行超时或被终止")
            try:
                result["facts"] = json.loads(stdout_path.read_text(encoding="utf-8-sig"))
            except (ValueError, UnicodeError):
                pass
    except (OSError, ValueError) as error:
        result["reason"] = str(error)
    result["finished_at"] = utc_now()
    write_json(directory / "command.json", result)
    return result


def check_result(check, tool_result, run_dir):
    detail = {"tool": check["tool"], "kind": check["kind"], "expected": check["expected"]}
    if tool_result["status"] != "OK":
        return dict(detail, status="FAIL", reason=tool_result.get("reason", tool_result["status"]))
    kind = check["kind"]
    if kind != "returncode" and tool_result["returncode"] != 0:
        return dict(detail, status="FAIL", reason=f"工具退出码 {tool_result['returncode']}")
    if kind == "returncode":
        actual = tool_result["returncode"]
    elif kind == "stdout_contains":
        output = (run_dir / tool_result["stdout"]).read_text(encoding="utf-8", errors="replace")
        return dict(detail, status="PASS" if check["expected"] in output else "FAIL")
    else:
        detail["pointer"] = check["pointer"]
        if "facts" not in tool_result:
            return dict(detail, status="FAIL", reason="工具未输出有效 JSON")
        actual = pointer(tool_result.get("facts"), check["pointer"])
    if actual is MISSING:
        return dict(detail, status="FAIL", reason="观测结果缺少指定字段")
    passed = type(actual) is type(check["expected"]) and actual == check["expected"]
    return dict(detail, actual=actual, status="PASS" if passed else "FAIL")


def evaluate_case(case, selected_profiles, observations, run_dir):
    result = {"id": case["id"], "project": case.get("project", []), "title": case["title"],
              "expected": case["expected"], "profiles": {}, "comparisons": [], "evidence": []}
    for profile in case["profiles"]:
        if profile not in selected_profiles:
            result["profiles"][profile] = {"status": "NOT_RUN", "reason": "本轮未选择此平台"}
            continue
        if case["mode"] == "planned":
            result["profiles"][profile] = {"status": "PENDING", "reason": case.get("next", "待接入实际验收工具")}
            continue
        checks = []
        for check in case["checks"]:
            observation = observations[(profile, check["tool"])]
            result["evidence"].append(f"{profile}/{check['tool']}/command.json")
            if observation["status"] == "UNAVAILABLE":
                checks.append({"status": "PENDING", "reason": observation["reason"]})
            else:
                checks.append(check_result(check, observation, run_dir))
        statuses = {check["status"] for check in checks}
        status = "FAIL" if "FAIL" in statuses else "PENDING" if "PENDING" in statuses else "PASS"
        result["profiles"][profile] = {"status": status, "checks": checks}
    for comparison in case.get("compare", []):
        item = dict(comparison, baseline="linux", target="windows", status="PENDING")
        if all(result["profiles"].get(p, {}).get("status") == "PASS" for p in ("linux", "windows")):
            values = {p: pointer(observations[(p, comparison["tool"])]["facts"], comparison["pointer"])
                      if "facts" in observations[(p, comparison["tool"])] else MISSING
                      for p in ("linux", "windows")}
            if any(value is MISSING for value in values.values()):
                item.update(status="FAIL", reason="双端对照缺少指定字段")
            else:
                item.update(values)
                item["status"] = "PASS" if type(values["linux"]) is type(values["windows"]) and values["linux"] == values["windows"] else "FAIL"
        result["comparisons"].append(item)
    statuses = {p["status"] for p in result["profiles"].values()} | {c["status"] for c in result["comparisons"]}
    result["status"] = "FAIL" if "FAIL" in statuses else "PASS" if statuses == {"PASS"} else "PENDING"
    result["evidence"] = sorted(set(result["evidence"]))
    return result


def render_report(summary):
    lines = [f"# 验收运行 {summary['run_id']}", "", f"开始：{summary['started_at']}；结束：{summary['finished_at']}",
             "", "PASS 仅代表本轮选中的验收项；待实现或未执行的项不计为通过。", "",
             "| 编号 | 验收项 | Windows | Linux | 对照 | 结论 |", "|---|---|---|---|---|---|"]
    for case in summary["cases"]:
        statuses = [case["profiles"].get(p, {}).get("status", "—") for p in ("windows", "linux")]
        comparison = ", ".join(c["status"] for c in case["comparisons"]) or "—"
        title = case["title"].replace("|", "\\|")
        lines.append(f"| {case['id']} | {title} | {statuses[0]} | {statuses[1]} | {comparison} | {case['status']} |")
    lines += ["", "逐项检查、待办原因、版本和原始输出索引见 [result.json](result.json)。", ""]
    return "\n".join(lines)


def run_catalog(catalog, cases, profiles, workspace, output, distro="dnf-linux", jobs=1, linux_workspace=None):
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]
    run_dir = output / "runs" / run_id
    run_dir.mkdir(parents=True)
    started_at = utc_now()
    write_json(run_dir / "catalog.json", catalog)
    jobs_to_run = []
    for profile in profiles:
        tools = {name for name, tool in catalog["tools"].items() if tool.get("always_run")}
        for case in cases:
            if profile in case["profiles"]:
                tools.update(check["tool"] for check in case.get("checks", []))
        jobs_to_run += [(profile, name) for name in sorted(tools)]
    observations = {}

    def execute(job):
        profile, name = job
        return execute_tool(name, catalog["tools"][name], profile, catalog["profiles"][profile],
                            workspace, run_dir, distro, linux_workspace)

    # Stage boundaries are sequential; concurrent execution requires an explicit opt-in.
    stages = sorted({catalog["tools"][name].get("stage", 0) for _, name in jobs_to_run})
    for stage in stages:
        group = [job for job in jobs_to_run if catalog["tools"][job[1]].get("stage", 0) == stage]
        serial = [job for job in group if not catalog["tools"][job[1]].get("parallel_safe", False)]
        parallel = [job for job in group if job not in serial]
        for job in serial:
            observations[job] = execute(job)
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            observations.update(zip(parallel, pool.map(execute, parallel)))
    results = [evaluate_case(case, profiles, observations, run_dir) for case in cases]
    summary = {"run_id": run_id, "started_at": started_at, "finished_at": utc_now(),
               "workspace": str(workspace), "selected_profiles": profiles,
               "selected_cases": [case["id"] for case in cases],
               "catalog_sha256": hashlib.sha256((run_dir / "catalog.json").read_bytes()).hexdigest(),
               "observations": list(observations.values()), "cases": results,
               "counts": {status: sum(c["status"] == status for c in results) for status in ("PASS", "FAIL", "PENDING")}}
    write_json(run_dir / "result.json", summary)
    (run_dir / "report.md").write_text(render_report(summary), encoding="utf-8")
    code = 1 if summary["counts"]["FAIL"] else 3 if summary["counts"]["PENDING"] else 0
    return code, run_dir, summary


def main(argv=None):
    parser = argparse.ArgumentParser(description="DNF 可复用验收清单与工具集")
    parser.add_argument("command", choices=("list", "validate", "run"))
    parser.add_argument("--catalog", type=Path, default=ROOT / "catalog.json")
    parser.add_argument("--batch", default="environment")
    parser.add_argument("--case", action="append", dest="cases", help="可重复指定；优先于 --batch")
    parser.add_argument("--profile", action="append", dest="profiles", choices=("windows", "linux"))
    parser.add_argument("--workspace", type=Path, default=ROOT.parent.parent)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--wsl-distro", default="dnf-linux")
    parser.add_argument("--linux-workspace", help="覆盖默认 /mnt/<盘符>/... 路径")
    parser.add_argument("--jobs", type=int, default=1, help="仅并行声明 parallel_safe 的工具")
    args = parser.parse_args(argv)
    try:
        catalog = load_cases(args.catalog)
        problems = validate_catalog(catalog)
        if problems:
            print(f"清单无效，共 {len(problems)} 处：", file=sys.stderr)
            for problem in problems:
                print(f"  - {problem}", file=sys.stderr)
            return 2
        if args.command == "validate":
            print(f"清单有效：{len(catalog['cases'])} 项，{len(catalog['tools'])} 个工具，{len(catalog['batches'])} 个批次")
            return 0
        if args.command == "list":
            for case in catalog["cases"]:
                print(f"{case['id']:22} {case['mode']:10} {case['title']}")
            return 0
        if args.jobs < 1:
            raise ValueError("jobs 必须大于零")
        profiles = list(dict.fromkeys(args.profiles or catalog["profiles"].keys()))
        if set(profiles) - catalog["profiles"].keys():
            raise ValueError("引用未知平台")
        workspace = args.workspace.resolve()
        output = (args.output or workspace / "x" / "dnf-tool").resolve()
        if output.is_relative_to(ROOT) or output.is_relative_to(workspace / "src"):
            raise ValueError("运行产物必须在源码目录之外")
        cases = select_cases(catalog, args.batch, args.cases)
        code, directory, summary = run_catalog(catalog, cases, profiles, workspace, output,
                                             args.wsl_distro, args.jobs, args.linux_workspace)
        print(" ".join(f"{key}={value}" for key, value in summary["counts"].items()))
        print(f"运行结果：{directory}")
        return code
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"配置或执行错误：{error}", file=sys.stderr)
        return 2
