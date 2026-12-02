"""Perform bounded Robot Web actions and verify actual asynchronous state."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import time

from browser_cdp import Browser
from runtime_context import windows_session


def wait(browser, expression, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if browser.evaluate(expression):
            return
        time.sleep(0.2)
    raise RuntimeError("Web condition timed out: " + expression)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("status", "online", "logout"))
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--observation-dir", required=True, type=Path)
    parser.add_argument("--count", type=int, default=5)
    args = parser.parse_args()
    profile = json.loads((args.workspace / "src/dnf-tool/acceptance-profile.json").read_text(encoding="utf-8"))
    if args.action == "online" and not 1 <= args.count <= profile["manual_robot_count"]:
        parser.error("count must stay within the current manual Robot profile")
    runtime = windows_session(args.workspace)
    directory = args.observation_dir.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    facts = {"started_at": datetime.now(timezone.utc).isoformat(), "runtime": runtime,
             "action": args.action, "checks": {}, "passed": False}
    browser = Browser(args.workspace / "x/dnf-tool/browser-profile")
    try:
        browser.navigate("http://127.0.0.1:8112")
        if browser.evaluate("!!document.querySelector('input[name=password]')"):
            password = json.dumps(os.environ.get("DNF_TOOL_WEB_PASSWORD", "twadmin"))
            browser.evaluate(f"document.querySelector('input[name=password]').value={password};document.querySelector('form').requestSubmit();true")
        wait(browser, "!!document.getElementById('tbl')")
        wait(browser, "!busy")
        browser.evaluate("document.getElementById('autoRefreshInterval').value='off';toggleAutoRefresh();true")

        def status():
            return browser.evaluate("api('robotsStatus',{count:1000}).then(resultOf)")

        facts["before"] = status()
        if args.action == "online":
            if facts["before"].get("running") != 0:
                raise ValueError("Online batch needs zero currently online Robots; do not disturb another batch")
            browser.evaluate(f"toggleAll(false);openOnlineDialog();document.getElementById('onlineCount').value={args.count};true")
            browser.evaluate("document.querySelector('#modalFoot button.primary').click();true")
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                current = status()
                online = [row for row in current.get("robots", []) if row.get("online")]
                if len(online) == args.count and current.get("running") == args.count:
                    break
                time.sleep(1)
            facts["after"] = current
            facts["checks"]["confirmed_online_count"] = len(online) == args.count and current.get("running") == args.count
        elif args.action == "logout":
            browser.evaluate("toggleAll(true);runAction('robotsLogoutAsync').then(()=>true)")
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                current = status()
                if current.get("running") == 0 and not any(row.get("online") for row in current.get("robots", [])):
                    break
                time.sleep(1)
            facts["after"] = current
            facts["checks"]["confirmed_logout"] = current.get("running") == 0 and not any(row.get("online") for row in current.get("robots", []))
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
