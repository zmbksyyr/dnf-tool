"""Read current entry points and existing checks; discovery is not acceptance."""
import argparse
import ast
import json
from pathlib import Path
import re
import subprocess


def tracked(repo):
    return subprocess.check_output(["git", "-C", str(repo), "ls-files", "-z"]).decode("utf-8").split("\0")[:-1]


def matches(repo, paths, pattern):
    found = []
    for name in paths:
        text = (repo / name).read_text(encoding="utf-8-sig")
        for match in re.finditer(pattern, text, re.MULTILINE):
            found.append({"value": match.group(1), "source": name,
                          "line": text.count("\n", 0, match.start()) + 1})
    return found


def discover(workspace):
    native, gm, robot = (workspace / "src" / name for name in ("dnf-native", "dnf-gm", "dnf-robot"))
    files = {name: tracked(path) for name, path in (("native", native), ("gm", gm), ("robot", robot))}
    cases = []
    for name in files["gm"]:
        if not name.startswith("tools/regress/cases") or not name.endswith(".py"):
            continue
        for function in ast.walk(ast.parse((gm / name).read_text(encoding="utf-8-sig"))):
            if not isinstance(function, ast.FunctionDef):
                continue
            for decorator in function.decorator_list:
                if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute) or decorator.func.attr != "case":
                    continue
                item = {"name": ast.literal_eval(decorator.args[0]), "source": name, "line": decorator.lineno}
                for keyword in decorator.keywords:
                    item[keyword.arg] = ast.literal_eval(keyword.value)
                cases.append(item)
    commands = [name for name in files["robot"] if name.startswith("internal/entry/tcpapi/")
                and name.endswith(".go") and not name.endswith("_test.go")]
    robot_commands = matches(robot, commands, r'^\s*case\s+"([A-Za-z][A-Za-z0-9]+)"\s*:')
    result = {
        "discovered": True, "coverage_claim": False,
        "note": "Static inventory only. Existing checks and discovered entry points are not product pass results.",
        "native": {
            "runtime_modules": [p for p in files["native"] if p.startswith("src/runtime/") and p.endswith(".c")],
            "controller_modules": [p for p in files["native"] if p.startswith("src/controller/")],
            "test_entries": [p for p in files["native"] if p.startswith("tests/test_") and p.endswith(".py")],
        },
        "gm": {"ui_modules": [p for p in files["gm"] if p.startswith("src/ui_") and p.endswith(".c")],
               "regress_cases": cases},
        "robot": {
            "http_routes": matches(robot, ["internal/entry/webadmin/server.go"], r'mux\.HandleFunc\("([^"]+)"'),
            "commands": list({entry["value"]: entry for entry in robot_commands}.values()),
            "html_ids": matches(robot, ["internal/entry/webadmin/assets/index.html", "internal/entry/webadmin/assets/login.html"], r'\bid="([^"]+)"'),
            "web_dialogs": matches(robot, ["internal/entry/webadmin/assets/app.js"], r'^\s*(?:async\s+)?function\s+(open\w+Dialog)\('),
        },
    }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(discover(args.workspace), ensure_ascii=False, indent=2))
