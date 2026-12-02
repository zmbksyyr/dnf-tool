"""Actual browser checks, reusable against either platform's Robot Web."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import time

from browser_cdp import Browser
from runtime_context import robot_runtime_session


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--observation-dir", required=True, type=Path)
    parser.add_argument("--url", default="http://127.0.0.1:8112")
    parser.add_argument("--password", default=os.environ.get("DNF_TOOL_WEB_PASSWORD", "twadmin"),
                        help="public default only; private passwords belong in DNF_TOOL_WEB_PASSWORD")
    parser.add_argument("--owned-windows-session", action="store_true")
    parser.add_argument("--server-platform", choices=("windows", "linux"))
    args = parser.parse_args()
    directory = args.observation_dir.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    facts = {"started_at": datetime.now(timezone.utc).isoformat(), "checks": {}, "dialogs": [], "passed": False}
    if args.owned_windows_session or args.server_platform:
        if args.url.rstrip("/") != "http://127.0.0.1:8112":
            raise ValueError("Owned session has the fixed local Web address")
        if args.owned_windows_session and args.server_platform == "linux":
            raise ValueError("Select exactly one owned platform")
        facts["runtime"] = robot_runtime_session(args.workspace, args.server_platform or "windows")
        args.url = facts["runtime"]["web_url"]
    browser = Browser(args.workspace / "x/dnf-tool/browser-profile")
    try:
        browser.call("Network.clearBrowserCookies")
        browser.navigate(args.url)
        facts["checks"]["login_form"] = browser.evaluate("!!document.querySelector('input[name=password]')")
        facts["unauthenticated_api"] = browser.evaluate("fetch('/api/diagnostics').then(r=>r.status)")
        facts["checks"]["unauthenticated_rejected"] = facts["unauthenticated_api"] in (401, 403)
        password = json.dumps(args.password)
        browser.evaluate(f"document.querySelector('input[name=password]').value={password}; document.querySelector('form').requestSubmit(); true")
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            try:
                if browser.evaluate("!!document.getElementById('tbl')"):
                    break
            except RuntimeError:
                pass
            time.sleep(0.2)
        facts["checks"]["authenticated_page"] = browser.evaluate("!!document.getElementById('tbl')")
        if not facts["checks"]["authenticated_page"]:
            raise RuntimeError("Login did not reach the robot page")
        deadline = time.monotonic() + 30
        while browser.evaluate("busy"):
            if time.monotonic() >= deadline:
                raise RuntimeError("Initial page refresh remained busy")
            time.sleep(0.1)
        browser.evaluate("document.getElementById('autoRefreshInterval').value='off'; toggleAutoRefresh(); true")
        browser.evaluate("refreshAll().then(()=>true)")
        facts["dashboard"] = browser.evaluate("({title:document.title,cards:[...document.querySelectorAll('.cards .card')].map(x=>({id:x.id,text:x.innerText})),rows:document.querySelectorAll('#tbl tbody tr').length})")
        facts["api"] = browser.evaluate("Promise.all(['systemStatus','databaseStatus','keypairStatus','robotsStatus','schedulerStatus'].map(async command=>({command,reply:await api(command,command==='robotsStatus'?{count:5}:{})})))")
        # Open read-only dialogs and inspect real DOM; no save/restart/delete clicks.
        for function in ("openOnlineDialog", "openCleanupDialog", "openAutoDialog", "openPortsDialog", "openCompatDialog",
                         "openKeyDialog", "openMaxDialog", "openMarketDialog", "openPartyCompatDialog", "openDiagnosticsDialog"):
            before = len(browser.exceptions)
            try:
                browser.evaluate(f"Promise.resolve({function}()).then(()=>true)")
                snapshot = browser.evaluate("({open:document.getElementById('modal').open,title:document.getElementById('modalTitle').innerText,controls:[...document.querySelectorAll('#modal input,#modal select,#modal button')].map(x=>({id:x.id,type:x.type,disabled:x.disabled,text:x.tagName==='BUTTON'?x.innerText:''})),body:document.getElementById('modalBody').innerText.slice(0,3500)})")
                snapshot.update(function=function, exceptions=browser.exceptions[before:])
                facts["dialogs"].append(snapshot)
                browser.evaluate("closeModal(); true")
            except RuntimeError as error:
                facts["dialogs"].append({"function": function, "error": str(error), "open": False})
        facts["checks"]["dialogs_render"] = all(d.get("open") and not d.get("error") and not d.get("exceptions") for d in facts["dialogs"])
        before_language = browser.evaluate("document.documentElement.lang")
        browser.evaluate("toggleLanguage(); true")
        deadline = time.monotonic() + 10
        changed = False
        while time.monotonic() < deadline:
            try:
                changed = browser.evaluate("document.documentElement.lang") != before_language
                if changed:
                    break
            except RuntimeError:
                pass
            time.sleep(0.1)
        facts["checks"]["language_switch"] = changed
        facts["selection"] = browser.evaluate("(()=>{let all=document.querySelectorAll('#tbl tbody input[type=checkbox]');if(!all.length)return {checked:false,reason:'no populated rows; selection needs a functional batch'};toggleAll(true);let selected=[...all].every(x=>x.checked);toggleAll(false);return {checked:true,passed:selected&&[...all].every(x=>!x.checked),rows:all.length}})()")
        if facts["selection"]["checked"]:
            facts["checks"]["populated_selection_control"] = facts["selection"]["passed"]
        facts["exceptions"] = browser.exceptions
        facts["checks"]["no_browser_exceptions"] = not browser.exceptions
        # HTML is the browser's current DOM; redact input values instead of copying secrets.
        dom = browser.evaluate("(()=>{let n=document.documentElement.cloneNode(true);n.querySelectorAll('input').forEach(x=>x.removeAttribute('value'));return n.outerHTML})()")
        (directory / "rendered.html").write_text(dom, encoding="utf-8")
        facts["passed"] = all(facts["checks"].values())
    except Exception as error:
        facts["error"] = str(error)
    finally:
        browser.close()
        facts["finished_at"] = datetime.now(timezone.utc).isoformat()
        (directory / "web-result.json").write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"passed": facts["passed"], "checks": facts["checks"],
                      "error": facts.get("error"),
                      "server_platform": facts.get("runtime", {}).get("platform"),
                      "dialogs_checked": len(facts["dialogs"]), "evidence": str(directory / "web-result.json")}, ensure_ascii=False, indent=2))
    return 0 if facts["passed"] else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
