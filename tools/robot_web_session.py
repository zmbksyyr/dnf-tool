"""Perform bounded Robot Web actions and verify actual asynchronous state."""
import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile

from browser_cdp import Browser
from runtime_context import robot_runtime_session


def key_archive_matches(data, expected):
    """Require exactly the two bundled PEM files, including their actual bytes."""
    if not data or len(data) > 65536 or set(expected) != {'privatekey.pem', 'publickey.pem'}:
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if (len(entries) != 2 or {entry.filename for entry in entries} != set(expected)
                    or any(entry.file_size > 16384 or entry.flag_bits & 1 for entry in entries)):
                return False
            return all(archive.read(name) == content for name, content in expected.items())
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile):
        return False


def linux_key_hashes(paths):
    """Read only owned runtime key files; never return their contents."""
    script = (
        'from pathlib import Path; import hashlib,json,sys; '
        'paths=[Path(value).resolve(strict=True) for value in sys.argv[1:]]; '
        "assert len(paths)==4 and all(p.is_relative_to(Path('/root/dnf-tool')) for p in paths); "
        "print(json.dumps({str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}))"
    )
    result = subprocess.run(['wsl.exe', '-d', 'dnf-linux', '--', 'python3', '-B', '-c', script, *paths],
                            capture_output=True, check=True, timeout=20)
    return json.loads(result.stdout.decode('utf-8'))


def wait(browser, expression, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if browser.evaluate(expression):
            return
        time.sleep(0.2)
    raise RuntimeError("Web condition timed out: " + expression)


def operation_result(operations, name, after_id):
    return next((row for row in operations if row.get("id", 0) > after_id and row.get("type") == name), {})


def operation_outcome(operation, requested, failed=0):
    fields = re.findall(r"\b(requested|accepted|confirmed|failed)=(\d+)\b", operation.get("summary", ""))
    counts = {key: int(value) for key, value in fields}
    return (requested > 0 and 0 <= failed <= requested and len(fields) == 4
            and operation.get("state") == ("failed" if failed else "done")
            and bool(operation.get("error")) is bool(failed)
            and counts == {"requested": requested, "accepted": requested - failed,
                           "confirmed": requested - failed, "failed": failed})


def operation_success(operation, requested):
    return operation_outcome(operation, requested)


def unconfirmed_operation(operation, requested):
    """An accepted request with no confirmed login must end as a failed operation."""
    fields = re.findall(r"\b(requested|accepted|confirmed|failed)=(\d+)\b", operation.get('summary', ''))
    return (requested > 0 and len(fields) == 4
            and dict((key, int(value)) for key, value in fields) ==
            {'requested': requested, 'accepted': requested, 'confirmed': 0, 'failed': 0}
            and operation.get('type') == 'robotsOnlineAsync' and operation.get('state') == 'failed'
            and operation.get('error') == f'{requested}/{requested} robot actions not confirmed'
            and bool(operation.get('finished_at')))


def market_services_match(services, observed):
    for name in ("auction", "point"):
        service, actual = services.get(name, {}), observed.get(name, {})
        pid = service.get("pid", 0)
        if (not pid or service.get("status") != "ready" or service.get("listening") is not True
                or actual.get("pids") != [pid] or actual.get("listening") is not True
                or service.get("bin") != actual.get("bin")):
            return False
    return True


def party_debug_cycle_matches(before, capturing, after, rendered):
    """Accept only a new, normally stopped empty capture and its exact report."""
    report = after.get("report_lines")
    started = capturing.get("started_at")
    return (before.get("state") in ("idle", "ready")
            and capturing.get("state") == "capturing" and bool(started)
            and started != before.get("started_at")
            and after.get("state") == "ready" and after.get("started_at") == started
            and bool(after.get("stopped_at")) and after.get("stop_reason") == "USER"
            and capturing.get("event_count") == 0 and after.get("event_count") == 0
            and capturing.get("dropped") == 0 and after.get("dropped") == 0
            and isinstance(report, list) and bool(report)
            and all(isinstance(line, str) for line in report)
            and any("RESULT=NO_DATA" in line and "BREAK=NO_PARTY_EVENT_CAPTURED" in line for line in report)
            and rendered == "\n".join(report))


def open_robot_page(browser, url):
    browser.navigate(url)
    if browser.evaluate("!!document.querySelector('input[name=password]')"):
        password = json.dumps(os.environ.get("DNF_TOOL_WEB_PASSWORD", "twadmin"))
        browser.evaluate(f"document.querySelector('input[name=password]').value={password};document.querySelector('form').requestSubmit();true")
    wait(browser, "!!document.getElementById('tbl')")
    wait(browser, "!busy")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("status", "online", "online-unconfirmed", "logout", "manual-config", "feedback", "party-config", "market-status", "party-debug-cycle", "key-download"))
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--observation-dir", required=True, type=Path)
    parser.add_argument("--count", type=int, default=5)
    parser.add_argument("--uid", type=int, action="append", help="Online/logout: select existing Robot rows; may repeat")
    parser.add_argument("--server-platform", choices=("windows", "linux"), default="windows")
    parser.add_argument("--target", type=int)
    parser.add_argument("--party-skills", choices=("on", "off"))
    parser.add_argument("--account-start", type=int, help="Party account range, inclusive start")
    parser.add_argument("--account-end", type=int, help="Party account range, exclusive end")
    parser.add_argument("--synchronous", action="store_true", help="Use direct online API only to diagnose a completed failed Web action")
    args = parser.parse_args()
    if args.action in ("market-status", "key-download") and args.server_platform != "linux":
        parser.error(args.action + " currently verifies the owned Linux services only")
    if args.uid:
        if args.action not in ("online", "online-unconfirmed", "logout") or args.synchronous or len(set(args.uid)) != len(args.uid) or min(args.uid) <= 0:
            parser.error("uid requires distinct positive existing targets and asynchronous online/logout")
        args.count = len(args.uid)
    profile = json.loads((args.workspace / "src/dnf-tool/acceptance-profile.json").read_text(encoding="utf-8"))
    if args.action == 'online-unconfirmed' and not args.uid:
        parser.error('Unconfirmed-login negative acceptance requires explicit existing UIDs')
    if args.action in ("online", "online-unconfirmed") and not 1 <= args.count <= profile["manual_robot_count"]:
        parser.error("count must stay within the current manual Robot profile")
    if args.action == "manual-config" and (args.target is None or not 1 <= args.target <= profile["scheduler_target_count"]):
        parser.error("manual-config requires a target within the scheduler profile")
    if args.action == "party-config" and args.party_skills is None:
        parser.error("party-config requires --party-skills on or off")
    if args.account_start is not None or args.account_end is not None:
        if (args.action != "party-config" or args.account_start is None or args.account_end is None
                or not 0 < args.account_start < args.account_end <= 4294967295):
            parser.error("party-config account range requires 0 < start < end <= 4294967295")
        client_state = args.workspace / "x/dnf-tool/sessions/client/state.json"
        player_uid = int(json.loads(client_state.read_text(encoding="utf-8")).get("account", 0)) if client_state.exists() else 0
        if args.account_start <= player_uid < args.account_end:
            parser.error("party-config account range must exclude the owned real client")
    runtime = robot_runtime_session(args.workspace, args.server_platform)
    directory = args.observation_dir.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    facts = {"started_at": datetime.now(timezone.utc).isoformat(), "runtime": runtime,
             "action": args.action, "checks": {}, "passed": False}
    browser = Browser(args.workspace / "x/dnf-tool/browser-profile")
    debug_started = False
    debug_stopped = False
    try:
        open_robot_page(browser, runtime["web_url"])
        browser.evaluate("document.getElementById('autoRefreshInterval').value='off';toggleAutoRefresh();true")

        def status():
            return browser.evaluate("api('robotsStatus',{count:1000}).then(resultOf)")

        def operations():
            return browser.evaluate("api('operationStatus').then(resultOf)")

        facts["before"] = status()
        if args.action == "key-download":
            source = args.workspace / 'src/dnf-robot'
            commit = subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip()
            if (subprocess.check_output(['git', '-C', str(source), 'status', '--porcelain'], text=True).strip()
                    or commit != runtime['robot']['source_commit']):
                raise ValueError('Key download requires the clean source of the actual running Robot')
            facts['key_before'] = browser.evaluate("api('keypairStatus').then(resultOf)")
            key = facts['key_before']
            if not (key.get('game_valid') and key.get('config_valid') and key.get('default_valid')):
                raise ValueError('This read-only download check needs valid existing game/config/default pairs')
            paths = [key[name] for name in ('game_private', 'game_public', 'config_private', 'config_public')]
            facts['key_files_before'] = linux_key_hashes(paths)
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            try:
                with opener.open(runtime['web_url'] + '/api/keypair-download', timeout=10) as response:
                    facts['anonymous_status'] = response.status
            except urllib.error.HTTPError as error:
                facts['anonymous_status'] = error.code
                facts['anonymous_body_sha256'] = hashlib.sha256(error.read()).hexdigest()
            facts['checks']['anonymous_download_rejected'] = facts['anonymous_status'] == 401
            browser.evaluate("document.querySelector('[onclick=\"openKeyDialog()\"]').click();true")
            wait(browser, "!busy&&document.getElementById('modal').open&&!!document.querySelector('[onclick=\"downloadDefaultKeypair()\"]')")
            facts['key_dialog'] = browser.evaluate("[...document.querySelector('#modalBody .formgrid').children].map(x=>x.textContent)")
            facts['checks']['key_status_rendered'] = browser.evaluate(
                "api('keypairStatus').then(resultOf).then(r=>{const a=[...document.querySelector('#modalBody .formgrid').children].map(x=>x.textContent);"
                "return a.length===16&&a[1]===keyStateText(r)&&a[3]===keyCompleteText(r)&&a[13]===r.game_private&&a[15]===r.game_public})")
            private = directory / 'private-download'
            private.mkdir(exist_ok=False)
            browser.call('Page.setDownloadBehavior', {'behavior': 'allow', 'downloadPath': str(private)})
            browser.evaluate("document.querySelector('[onclick=\"downloadDefaultKeypair()\"]').click();true")
            downloaded = private / 'tw_game_keypair.zip'
            deadline = time.monotonic() + 20
            while not downloaded.is_file() and time.monotonic() < deadline:
                time.sleep(.1)
            if not downloaded.is_file():
                raise RuntimeError('The actual browser download did not complete')
            data = downloaded.read_bytes()
            expected = {name: (source / 'internal/capability/keypair/defaults' / name).read_bytes()
                        for name in ('privatekey.pem', 'publickey.pem')}
            facts['checks']['downloaded_exact_bundled_pair'] = key_archive_matches(data, expected)
            facts['download'] = {'path': str(downloaded), 'bytes': len(data),
                                 'sha256': hashlib.sha256(data).hexdigest(),
                                 'expected_files': {name: hashlib.sha256(content).hexdigest()
                                                    for name, content in expected.items()}}
            browser.evaluate('closeModal();true')
            facts['key_after'] = browser.evaluate("api('keypairStatus').then(resultOf)")
            facts['key_files_after'] = linux_key_hashes(paths)
            facts['checks']['runtime_key_files_unchanged'] = (facts['key_files_after'] == facts['key_files_before']
                                                              and facts['key_after'] == key)
            facts['runtime_after'] = robot_runtime_session(args.workspace, 'linux')
            facts['checks']['owned_services_preserved'] = (
                facts['runtime_after']['game_pid'] == runtime['game_pid']
                and facts['runtime_after']['robot']['main_pid'] == runtime['robot']['main_pid'])
            facts['after'] = status()
            facts['checks']['robot_online_count_preserved'] = facts['after'].get('running') == facts['before'].get('running')
            facts['scope'] = ('Real RSA dialog and bundled-default download button, anonymous rejection, exact embedded PEM bytes, '
                              'unchanged four runtime key files and service identities; no release, invalid-pair or game-login claim')
        elif args.action == "party-debug-cycle":
            if facts["before"].get("running") != 0 or any(row.get("online") for row in facts["before"].get("robots", [])):
                raise ValueError("Empty Party debug cycle requires no online Robots; existing sessions are preserved")
            facts["debug_before"] = browser.evaluate("api('partyDebugStatus').then(resultOf)")
            if facts["debug_before"].get("state") not in ("idle", "ready"):
                raise ValueError("An existing Party debug capture must be finished and saved first")
            browser.evaluate("document.querySelector('[onclick=\"openDiagnosticsDialog()\"]').click();true")
            wait(browser, "!!document.getElementById('partyDebugStart')&&!document.getElementById('partyDebugStart').disabled")
            browser.evaluate("document.getElementById('partyDebugStart').click();true")
            debug_started = True
            wait(browser, "api('partyDebugStatus').then(resultOf).then(x=>x.state==='capturing')")
            facts["debug_capturing"] = browser.evaluate("api('partyDebugStatus').then(resultOf)")
            facts["checks"]["capturing_buttons"] = browser.evaluate("document.getElementById('partyDebugStart').disabled&&!document.getElementById('partyDebugStop').disabled")
            browser.evaluate("document.getElementById('partyDebugStop').click();true")
            wait(browser, "!!document.querySelector('.party-debug-result')")
            facts["debug_after"] = browser.evaluate("api('partyDebugStatus').then(resultOf)")
            debug_stopped = facts["debug_after"].get("state") == "ready"
            facts["debug_rendered"] = browser.evaluate("document.querySelector('.party-debug-result').textContent")
            facts["checks"]["fresh_empty_debug_report"] = party_debug_cycle_matches(
                facts["debug_before"], facts["debug_capturing"], facts["debug_after"], facts["debug_rendered"])
            browser.evaluate("closeModal();document.querySelector('[onclick=\"openDiagnosticsDialog()\"]').click();true")
            wait(browser, "!!document.getElementById('partyDebugStart')&&!document.getElementById('partyDebugStart').disabled")
            facts["checks"]["ready_buttons"] = browser.evaluate("!document.getElementById('partyDebugStart').disabled&&document.getElementById('partyDebugStop').disabled")
            browser.evaluate("closeModal();true")
            facts["after"] = status()
            facts["checks"]["robot_sessions_preserved"] = (facts["after"].get("running") == 0
                and not any(row.get("online") for row in facts["after"].get("robots", [])))
            facts["scope"] = "Real Diagnostics Start / capturing controls / Stop & Analyze / exact empty report / ready controls; does not establish combat, nonempty capture quality, time or memory limits"
        elif args.action == "market-status":
            browser.evaluate("document.querySelector('[onclick=\"openMarketDialog()\"]').click();true")
            wait(browser, "!busy&&document.getElementById('modal').open&&!!document.getElementById('marketEquipmentRarities')")
            facts["market"] = browser.evaluate("api('marketStatus').then(resultOf)")
            facts["market_rendered"] = browser.evaluate("[...document.querySelector('#modalBody .formsection .formgrid').children].map(x=>x.textContent)")
            linux_workspace = "/mnt/" + args.workspace.as_posix()[0].lower() + args.workspace.as_posix()[2:]
            command = ["wsl.exe", "-d", "dnf-linux", "--", "python3", "-B",
                       linux_workspace + "/src/dnf-tool/tools/linux_market_observe.py", "--workspace", linux_workspace]
            result = subprocess.run(command, capture_output=True, check=True, timeout=30)
            facts["market_processes"] = json.loads(result.stdout.decode("utf-8"))
            facts["market_process_command"] = command
            services = facts["market"].get("services", {})
            facts["checks"]["owned_market_services_ready"] = market_services_match(services, facts["market_processes"]["services"])
            facts["market_language"] = browser.evaluate("i18nLanguage()")
            ready_text = {"en": "ready", "zh": "就绪"}.get(facts["market_language"])
            facts["checks"]["market_status_rendered"] = (len(facts["market_rendered"]) >= 6
                and ready_text is not None and all(services.get(name, {}).get("status") == "ready"
                    and facts["market_rendered"][index] == ready_text for name, index in (("auction", 3), ("point", 5))))
            browser.evaluate("closeModal();checkServices().then(()=>true)")
            facts["market_dashboard"] = browser.evaluate("[...document.querySelectorAll('#mMonitor .svc')].map(x=>({label:x.textContent,open:!!x.querySelector('.dot.open')}))")
            facts["checks"]["market_dashboard_ready"] = all(any(row["label"] == name and row["open"] for row in facts["market_dashboard"]) for name in ("A", "G"))
            facts["after"] = status()
            facts["checks"]["robot_online_count_preserved"] = facts["after"].get("running") == facts["before"].get("running")
            facts["scope"] = "Read-only Market dialog and dashboard, compared with owned Linux process paths/PIDs and listening ports; no trading or service restart"
        elif args.action == "party-config":
            facts["party_before"] = browser.evaluate("fetch('/api/party-compat').then(r=>r.json())")
            browser.evaluate("document.getElementById('partyCompatButton').click();true")
            wait(browser, "!busy&&!!document.getElementById('partySkillEnabled')")
            enabled = args.party_skills == "on"
            if args.account_start is not None:
                browser.evaluate(f"document.getElementById('partyCompatStart').value={args.account_start};"
                                 f"document.getElementById('partyCompatEnd').value={args.account_end};true")
            browser.evaluate("document.getElementById('partySkillEnabled').checked=" + str(enabled).lower() + ";document.querySelector('#modalFoot button.primary').click();true")
            wait(browser, "!busy")
            facts["party_after"] = browser.evaluate("fetch('/api/party-compat').then(r=>r.json())")
            before, after = facts["party_before"].get("result", {}), facts["party_after"].get("result", {})
            facts["checks"]["party_enabled"] = (facts["party_after"].get("ok") is True and after.get("enabled") is True
                                                and after.get("desired_enabled") is True and after.get("state") == "on")
            facts["checks"]["skill_setting_saved"] = after.get("skill_enabled") is enabled
            if args.account_start is None:
                facts["checks"]["account_range_preserved"] = all(after.get(key) == before.get(key) for key in ("account_start", "account_end"))
            else:
                facts["checks"]["account_range_saved"] = (after.get("account_start") == args.account_start
                                                         and after.get("account_end") == args.account_end)
            facts["after"] = status()
        elif args.action == "feedback":
            facts["config_before"] = browser.evaluate("api('robotConfigGet').then(resultOf)")
            config = facts["config_before"].get("config", {})
            if facts["before"].get("running") != 0 or config.get("auto_actions") is not False:
                raise ValueError("Feedback batch needs zero online Robots in manual mode")
            client_state = args.workspace / "x/dnf-tool/sessions/client/state.json"
            player_uid = int(json.loads(client_state.read_text(encoding="utf-8")).get("account", 0)) if client_state.exists() else 0
            facts["scenarios"] = []

            def action_feedback(label, submit, requested, failed, command="robotsOnlineAsync", action="Online", expected_running=1):
                previous_id = max((row["id"] for row in operations()), default=0)
                browser.evaluate("window.dnfToolToastEvents=[];window.dnfToolToastObserver?.disconnect();window.dnfToolToastObserver=new MutationObserver(()=>{const value=document.getElementById('toast').textContent;if(window.dnfToolToastEvents.at(-1)?.text!==value)window.dnfToolToastEvents.push({text:value,at_ms:performance.now(),busy})});window.dnfToolToastObserver.observe(document.getElementById('toast'),{childList:true,subtree:true,characterData:true});true")
                submit()
                wait(browser, "!busy")
                scenario = {"name": label, "requested": requested, "expected_failed": failed,
                            "submission_toast": browser.evaluate("document.getElementById('toast').textContent"),
                            "page_released": browser.evaluate("!busy&&!document.querySelector('[onclick=\"openOnlineDialog()\"]').disabled")}
                facts["scenarios"].append(scenario)
                deadline = time.monotonic() + 90
                operation = {}
                while time.monotonic() < deadline:
                    operation = operation_result(operations(), command, previous_id)
                    if operation.get("state") in ("done", "failed"):
                        break
                    time.sleep(0.5)
                scenario["operation"] = operation
                expected = browser.evaluate("i18nFormat('result.failed',{action:i18nText(" + json.dumps(action) + "),error:" + json.dumps(operation.get("error", "")) + "})") if failed else browser.evaluate("i18nFormat('result.ok',{action:i18nText(" + json.dumps(action) + ")})")
                wait(browser, "document.getElementById('toast').textContent===" + json.dumps(expected), timeout=8)
                scenario["final_toast"] = browser.evaluate("document.getElementById('toast').textContent")
                scenario["toast_events"] = browser.evaluate("window.dnfToolToastEvents")
                scenario["after"] = status()
                pending = browser.evaluate("i18nFormat('result.pending',{action:i18nText(" + json.dumps(action) + ")})")
                scenario["checks"] = {
                    "submitted_without_false_success": bool(scenario["toast_events"]) and scenario["toast_events"][0]["text"] == pending,
                    "page_released": scenario["page_released"],
                    "task_outcome": operation_outcome(operation, requested, failed),
                    "final_feedback": scenario["final_toast"] == expected,
                    "expected_online_count": scenario["after"].get("running") == expected_running,
                }
                for key, value in scenario["checks"].items():
                    facts["checks"][label + "." + key] = value
                return scenario

            def online_one():
                browser.evaluate("toggleAll(false);openOnlineDialog();document.getElementById('onlineCount').value=1;document.querySelector('#modalFoot button.primary').click();true")

            success = action_feedback("success", online_one, 1, 0)
            online = [row for row in success["after"].get("robots", []) if row.get("online")]
            if len(online) != 1 or online[0]["uid"] == player_uid:
                raise ValueError("Expected one owned online Robot for negative feedback scenarios")
            active_uid = online[0]["uid"]
            wait(browser, "api('robotsStatus',{count:1000}).then(resultOf).then(s=>s.robots.some(row=>row.uid===" + str(active_uid) + "&&row.actor_state==='running'))")
            browser.evaluate("refreshRobots().then(()=>true)")
            offline_uid = next((row["uid"] for row in success["after"].get("robots", [])
                                if row["uid"] != player_uid and not row.get("online") and not row.get("actor_attached")
                                and 17000000 <= row["uid"] <= 17000999), None)
            if offline_uid is None:
                raise ValueError("No independent owned offline Robot fixture for negative feedback")
            facts["targets"] = {"active": active_uid, "offline": offline_uid}

            def selected_action(uids, command):
                browser.evaluate("refreshRobots().then(()=>true)")
                browser.evaluate("toggleAll(false);" + json.dumps(uids) + ".forEach(uid=>{const row=[...document.querySelectorAll('#tbl tbody tr')].find(r=>r.children[1].textContent===String(uid));if(!row)throw new Error('Robot row missing');row.querySelector('input').click()});document.querySelector('[onclick=\"runAction(\\'" + command + "\\')\"]').click();true")

            def leave_offline():
                selected_action([offline_uid], "robotsLeaveGuildAsync")

            action_feedback("failure", leave_offline, 1, 1, "robotsLeaveGuildAsync", "Leave guild")
            original_language = browser.evaluate("currentLanguage")
            if original_language == "en":
                def switch_language(language):
                    browser.evaluate("window.dnfToolLanguageReload=true;toggleLanguage();true")
                    wait(browser, "!window.dnfToolLanguageReload&&typeof currentLanguage!=='undefined'&&currentLanguage==="
                         + json.dumps(language) + "&&!!document.getElementById('tbl')&&!busy")

                switch_language("zh")
                try:
                    action_feedback("failure_zh", leave_offline, 1, 1, "robotsLeaveGuildAsync", "Leave guild")
                finally:
                    switch_language(original_language)
            from robot_login_fixture import stale_login
            fixture_path = directory / "login-status-fixture.json"
            facts["mixed_fixture"] = str(fixture_path)
            with stale_login(args.workspace, runtime, fixture_path, offline_uid, status()):
                mixed = action_feedback("mixed_failure", lambda: selected_action([active_uid, offline_uid], "robotsLogoutAsync"),
                                        2, 1, "robotsLogoutAsync", "Logout", expected_running=0)
                targets_after = {row["uid"]: row.get("online") for row in mixed["after"].get("robots", [])
                                 if row["uid"] in (active_uid, offline_uid)}
                facts["checks"]["mixed_targets_offline"] = (set(targets_after) == {active_uid, offline_uid}
                                                            and all(value is False for value in targets_after.values()))
            facts["checks"]["mixed_fixture_restored"] = json.loads(fixture_path.read_text(encoding="utf-8"))["status"] == "restored"
            facts["scope"] = "Real Online success, offline Leave guild failure and mixed Logout success/failure using a restored stale-login database fixture; no online Robots retained"
            facts["after"] = status()
            browser.evaluate("window.dnfToolToastObserver?.disconnect();toggleAll(false);true")
        elif args.action == "manual-config":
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
        elif args.action in ("online", "online-unconfirmed"):
            if facts["before"].get("running") != 0:
                raise ValueError("Online batch needs zero currently online Robots; do not disturb another batch")
            previous_operations = operations()
            previous_id = max((row["id"] for row in previous_operations), default=0)
            if args.action == 'online-unconfirmed':
                browser.evaluate("window.dnfToolToastEvents=[];window.dnfToolToastObserver?.disconnect();window.dnfToolToastObserver=new MutationObserver(()=>{const text=document.getElementById('toast').textContent;if(window.dnfToolToastEvents.at(-1)?.text!==text)window.dnfToolToastEvents.push({text,at_ms:performance.now(),busy})});window.dnfToolToastObserver.observe(document.getElementById('toast'),{childList:true,subtree:true,characterData:true});true")
            if args.uid:
                known = {row["uid"] for row in facts["before"].get("robots", [])}
                if not set(args.uid).issubset(known):
                    raise ValueError("Every targeted Robot must exist in the loaded list")
                facts["requested_uids"] = args.uid
                # Selecting rows submits immediately through openOnlineDialog;
                # the count dialog only exists when no rows are selected.
                facts["submission_route"] = "selected_rows"
                browser.evaluate("refreshRobots().then(()=>true)")
                browser.evaluate("toggleAll(false);" + json.dumps(args.uid) + ".forEach(uid=>{const row=[...document.querySelectorAll('#tbl tbody tr')].find(r=>r.children[1].textContent===String(uid));if(!row)throw new Error('Target row missing');row.querySelector('input').click()});document.querySelector('[onclick=\"openOnlineDialog()\"]').click();true")
            elif args.synchronous:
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
            if args.uid:
                facts["checks"]["confirmed_online_targets"] = {row["uid"] for row in online} == set(args.uid)
            if not args.synchronous:
                facts["checks"]["operation_confirmed"] = operation_success(operation, args.count)
            if args.action == 'online-unconfirmed':
                # The product online request stays failed; only this explicit
                # negative feedback requirement can pass.
                facts['product_operation_passed'] = operation_success(operation, args.count)
                facts['checks'].pop('confirmed_online_count')
                facts['checks'].pop('confirmed_online_targets', None)
                facts['checks'].pop('operation_confirmed')
                facts['operation'] = operation
                facts['checks']['unconfirmed_operation_failed'] = unconfirmed_operation(operation, args.count)
                target_rows = [row for row in current.get('robots', []) if row['uid'] in args.uid]
                facts['checks']['no_confirmed_or_unrelated_online_actor'] = (len(target_rows) == args.count
                    and current.get('running') == 0 and not any(row.get('online') for row in current.get('robots', [])))
                expected = browser.evaluate("i18nFormat('result.failed',{action:i18nText('Online'),error:" + json.dumps(operation.get('error', '')) + "})")
                wait(browser, "document.getElementById('toast').textContent===" + json.dumps(expected), timeout=8)
                facts['final_feedback'] = browser.evaluate("({text:document.getElementById('toast').textContent,visible:getComputedStyle(document.getElementById('toast')).display!=='none'})")
                facts['toast_events'] = browser.evaluate('window.dnfToolToastEvents')
                pending = browser.evaluate("i18nFormat('result.pending',{action:i18nText('Online')})")
                facts['checks']['pending_then_actual_failed_feedback'] = (bool(facts['toast_events'])
                    and facts['toast_events'][0]['text'] == pending
                    and facts['final_feedback'] == {'text': expected, 'visible': True})
                facts['scope'] = 'Negative acceptance of this actual unconfirmed online request and same-page feedback; the product online operation remains failed; actor release and independent DB/core recovery are separate requirements'
                browser.evaluate('window.dnfToolToastObserver?.disconnect();true')
        elif args.action == "logout":
            rows = facts["before"].get("robots", [])
            targets = args.uid or [row["uid"] for row in rows if row.get("online")]
            if args.uid:
                attached = {row["uid"] for row in rows if row.get("online") or row.get("actor_attached")}
                if not set(targets).issubset(attached):
                    raise ValueError("Every explicit logout target must have an existing online or attached actor")
                facts["requested_uids"] = targets
            if not targets:
                raise ValueError("Logout acceptance requires an actually online owned Robot")
            previous_id = max((row["id"] for row in operations()), default=0)
            browser.evaluate(f"toggleAll(false);{json.dumps(targets)}.forEach(uid=>selected.add(String(uid)));runAction('robotsLogoutAsync').then(()=>true)")
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                current = status()
                facts["operation_after"] = operations()
                operation = operation_result(facts["operation_after"], "robotsLogoutAsync", previous_id)
                released = all(not row.get("online") and not row.get("actor_attached")
                               for row in current.get("robots", []) if row.get("uid") in targets)
                if (released
                        and operation_success(operation, len(targets))):
                    break
                if operation.get("state") in ("done", "failed") and not operation_success(operation, len(targets)):
                    break
                time.sleep(1)
            facts["after"] = current
            target_rows = [row for row in current.get("robots", []) if row.get("uid") in targets]
            facts["checks"]["confirmed_logout"] = (len(target_rows) == len(targets) and
                all(not row.get("online") and not row.get("actor_attached") for row in target_rows))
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
        if debug_started and not debug_stopped:
            try:
                facts["debug_cleanup"] = browser.evaluate("api('partyDebugStop').then(resultOf)")
            except Exception as error:
                facts["debug_cleanup_error"] = str(error)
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
