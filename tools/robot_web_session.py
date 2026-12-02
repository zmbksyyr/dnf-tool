"""Perform bounded Robot Web actions and verify actual asynchronous state."""
import argparse
from datetime import datetime, timezone
import json
import os
import re
from pathlib import Path
import sys
import time

from browser_cdp import Browser
from runtime_context import robot_runtime_session


def wait(browser, expression, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if browser.evaluate(expression):
            return
        time.sleep(0.2)
    raise RuntimeError("Web condition timed out: " + expression)


def operation_result(operations, name, after_id):
    return next((row for row in operations if row.get("id", 0) > after_id and row.get("type") == name), {})


def operation_success(operation, requested):
    counts = {key: int(value) for key, value in re.findall(r"\b(requested|accepted|confirmed|failed)=(\d+)\b", operation.get("summary", ""))}
    return (operation.get("state") == "done" and not operation.get("error")
            and counts == {"requested": requested, "accepted": requested, "confirmed": requested, "failed": 0})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("status", "online", "logout", "manual-config"))
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--observation-dir", required=True, type=Path)
    parser.add_argument("--count", type=int, default=5)
    parser.add_argument("--server-platform", choices=("windows", "linux"), default="windows")
    parser.add_argument("--target", type=int)
    parser.add_argument("--synchronous", action="store_true", help="Use direct online API only to diagnose a completed failed Web action")
    args = parser.parse_args()
    profile = json.loads((args.workspace / "src/dnf-tool/acceptance-profile.json").read_text(encoding="utf-8"))
    if args.action == "online" and not 1 <= args.count <= profile["manual_robot_count"]:
        parser.error("count must stay within the current manual Robot profile")
    if args.action == "manual-config" and (args.target is None or not 1 <= args.target <= profile["scheduler_target_count"]):
        parser.error("manual-config requires a target within the scheduler profile")
    runtime = robot_runtime_session(args.workspace, args.server_platform)
    directory = args.observation_dir.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    facts = {"started_at": datetime.now(timezone.utc).isoformat(), "runtime": runtime,
             "action": args.action, "checks": {}, "passed": False}
    browser = Browser(args.workspace / "x/dnf-tool/browser-profile")
    try:
        browser.navigate(runtime["web_url"])
        if browser.evaluate("!!document.querySelector('input[name=password]')"):
            password = json.dumps(os.environ.get("DNF_TOOL_WEB_PASSWORD", "twadmin"))
            browser.evaluate(f"document.querySelector('input[name=password]').value={password};document.querySelector('form').requestSubmit();true")
        wait(browser, "!!document.getElementById('tbl')")
        wait(browser, "!busy")
        browser.evaluate("document.getElementById('autoRefreshInterval').value='off';toggleAutoRefresh();true")

        def status():
            return browser.evaluate("api('robotsStatus',{count:1000}).then(resultOf)")

        def operations():
            return browser.evaluate("api('operationStatus').then(resultOf)")

        facts["before"] = status()
        if args.action == "manual-config":
            facts["config_before"] = browser.evaluate("api('robotConfigGet').then(resultOf)")
            browser.evaluate("openAutoDialog().then(()=>true)")
            browser.evaluate(f"document.getElementById('autoEnabled').checked=false;document.getElementById('autoTarget').value={args.target};true")
            browser.evaluate("document.querySelector('#modalFoot button').click();true")
            wait(browser, "!busy")
            facts["config_after"] = browser.evaluate("api('robotConfigGet').then(resultOf)")
            facts["auto_after"] = browser.evaluate("api('autoStatus').then(resultOf)")
            config = facts["config_after"].get("config", {})
            facts["checks"]["saved_manual_mode"] = config.get("auto_actions") is False and config.get("auto_target_online_count") == args.target
            facts["checks"]["auto_stopped"] = facts["auto_after"].get("enabled") is False
            facts["after"] = status()
        elif args.action == "online":
            if facts["before"].get("running") != 0:
                raise ValueError("Online batch needs zero currently online Robots; do not disturb another batch")
            previous_operations = operations()
            previous_id = max((row["id"] for row in previous_operations), default=0)
            if args.synchronous:
                facts["synchronous_diagnostic"] = browser.evaluate(f"api('robotsOnline',{{count:{args.count}}})")
            else:
                browser.evaluate(f"toggleAll(false);openOnlineDialog();document.getElementById('onlineCount').value={args.count};true")
                browser.evaluate("document.querySelector('#modalFoot button.primary').click();true")
            wait(browser, "!busy")
            facts["submission_toast"] = browser.evaluate("document.getElementById('toast').innerText")
            facts["operation_before_poll"] = operations()
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                current = status()
                online = [row for row in current.get("robots", []) if row.get("online")]
                facts["operation_after"] = operations()
                operation = operation_result(facts["operation_after"], "robotsOnlineAsync", previous_id)
                if (len(online) == args.count and current.get("running") == args.count
                        and (args.synchronous or operation_success(operation, args.count))):
                    break
                if (not args.synchronous and operation.get("state") in ("done", "failed")
                        and not operation_success(operation, args.count)):
                    break
                time.sleep(1)
            facts["after"] = current
            facts["checks"]["confirmed_online_count"] = len(online) == args.count and current.get("running") == args.count
            if not args.synchronous:
                facts["checks"]["operation_confirmed"] = operation_success(operation, args.count)
        elif args.action == "logout":
            targets = [row["uid"] for row in facts["before"].get("robots", []) if row.get("online")]
            if not targets:
                raise ValueError("Logout acceptance requires an actually online owned Robot")
            previous_id = max((row["id"] for row in operations()), default=0)
            browser.evaluate(f"toggleAll(false);{json.dumps(targets)}.forEach(uid=>selected.add(String(uid)));runAction('robotsLogoutAsync').then(()=>true)")
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                current = status()
                facts["operation_after"] = operations()
                operation = operation_result(facts["operation_after"], "robotsLogoutAsync", previous_id)
                if (current.get("running") == 0 and not any(row.get("online") for row in current.get("robots", []))
                        and operation_success(operation, len(targets))):
                    break
                if operation.get("state") in ("done", "failed") and not operation_success(operation, len(targets)):
                    break
                time.sleep(1)
            facts["after"] = current
            facts["checks"]["confirmed_logout"] = current.get("running") == 0 and not any(row.get("online") for row in current.get("robots", []))
            facts["checks"]["operation_confirmed"] = operation_success(operation, len(targets))
        else:
            facts["after"] = facts["before"]
        wait(browser, "!busy")
        browser.evaluate("refreshAll().then(()=>true)")
        facts["rendered"] = browser.evaluate("({rows:document.querySelectorAll('#tbl tbody tr').length,loaded:currentRows.length,selected:selected.size,toast:document.getElementById('toast').innerText})")
        facts["checks"]["loaded_rows_rendered"] = facts["rendered"]["loaded"] > 0 and facts["rendered"]["rows"] == facts["rendered"]["loaded"]
        if facts["rendered"]["rows"]:
            facts["checks"]["populated_selection"] = browser.evaluate("(()=>{toggleAll(true);let a=[...document.querySelectorAll('#tbl tbody input[type=checkbox]')];let on=a.every(x=>x.checked)&&selected.size===currentRows.length;toggleAll(false);return on&&a.every(x=>!x.checked)&&selected.size===0})()")
        facts["display_replacement_characters"] = [{"uid": row["uid"], "field": key} for row in facts["after"].get("robots", [])
                                                     for key in ("name", "village_name") if "\ufffd" in row.get(key, "")]
        facts["exceptions"] = browser.exceptions
        facts["checks"]["no_browser_exceptions"] = not browser.exceptions
        facts["passed"] = bool(facts["checks"]) and all(facts["checks"].values())
    except Exception as error:
        facts["error"] = str(error)
    finally:
        browser.close()
        facts["finished_at"] = datetime.now(timezone.utc).isoformat()
        (directory / "web-action-result.json").write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"passed": facts["passed"], "action": args.action, "checks": facts["checks"],
                      "error": facts.get("error"), "evidence": str(directory / "web-action-result.json")}, ensure_ascii=False, indent=2))
    return 0 if facts["passed"] else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
