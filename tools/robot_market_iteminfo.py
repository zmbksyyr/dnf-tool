"""Click the real ItemInfo button once on an empty, owned Linux market."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import time

from browser_cdp import Browser
from robot_web_session import market_services_match, open_robot_page, wait
from runtime_context import robot_runtime_session


def iteminfo_result_matches(calls, before, after, observed_before, observed_after):
    targets = {row['path'] for row in observed_before.get('iteminfo', []) if row.get('name') in ('auction', 'point')}
    submitted = [row for row in calls if row.get('cmd') == 'marketSyncItemInfo']
    if len(submitted) != 1 or submitted[0].get('error'):
        return False
    response = submitted[0].get('response', {})
    envelope = response.get('result', {})
    result = envelope.get('result', envelope)
    files = observed_after.get('iteminfo', [])
    old_files = {row['name']: row for row in observed_before.get('iteminfo', [])}
    if (response.get('ok') is not True or envelope.get('ok', True) is not True or result.get('error')
            or set(result.get('targets', [])) != targets
            or len(targets) != 2 or result.get('synced', 0) + result.get('skipped', 0) != 2
            or {row.get('name') for row in files} != {'auction', 'point', 'source'} or len(files) != 3
            or len({row.get('sha256') for row in files}) != 1
            or not all(row.get('sha256') and row.get('size', 0) > 0
                       and row.get('mode') == old_files.get(row['name'], {}).get('mode') for row in files)
            or observed_before.get('stock_counts') != {'auction': 0, 'point': 0}
            or observed_after.get('stock_counts') != {'auction': 0, 'point': 0}
            or not observed_before.get('game_pid') or observed_before.get('game_pid') != observed_after.get('game_pid')
            or before.get('auto_running') is not False or after.get('auto_running') is not False
            or not market_services_match(before.get('services', {}), observed_before.get('services', {}))
            or not market_services_match(after.get('services', {}), observed_after.get('services', {}))):
        return False
    return all(before['services'][name]['pid'] != after['services'][name]['pid'] for name in ('auction', 'point'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--observation-dir', type=Path, required=True)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    folder = args.observation_dir.resolve()
    if not folder.is_relative_to(workspace / 'x/dnf-tool'):
        raise ValueError('Keep evidence inside x/dnf-tool')
    folder.mkdir(parents=True, exist_ok=True)
    if (folder / 'facts.json').exists():
        raise ValueError('Use a new observation directory; never replay an old submission implicitly')
    facts = {'started_at': datetime.now(timezone.utc).isoformat(), 'runtime': robot_runtime_session(workspace, 'linux'),
             'submitted': False, 'passed': False, 'checks': {},
             'scope': 'Real ItemInfo button with empty system inventory, exact file backups and service restart; no trading or full market acceptance'}

    def save():
        (folder / 'facts.json').write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding='utf-8')

    def observe(label):
        mapped = lambda path: '/mnt/' + path.as_posix()[0].lower() + path.as_posix()[2:]
        command = ['wsl.exe', '-d', 'dnf-linux', '--', 'python3', '-B',
                   mapped(workspace / 'src/dnf-tool/tools/linux_market_observe.py'),
                   '--workspace', mapped(workspace), '--iteminfo-backup-dir', mapped(folder / label)]
        result = subprocess.run(command, capture_output=True, timeout=30)
        (folder / (label + '.stdout.json')).write_bytes(result.stdout)
        (folder / (label + '.stderr.txt')).write_bytes(result.stderr)
        if result.returncode:
            raise RuntimeError('Independent market observation failed: ' + label)
        return json.loads(result.stdout)

    browser = Browser(workspace / 'x/dnf-tool/browser-profile')
    try:
        open_robot_page(browser, facts['runtime']['web_url'])
        facts['before'] = browser.evaluate("api('marketStatus').then(resultOf)")
        facts['observed_before'] = observe('before')
        before = facts['before']
        expected_targets = {row['path'] for row in facts['observed_before']['iteminfo'] if row['name'] != 'source'}
        if (not before.get('ready') or before.get('auto_running') is not False
                or not market_services_match(before.get('services', {}), facts['observed_before']['services'])
                or facts['observed_before']['stock_counts'] != {'auction': 0, 'point': 0}
                or set(before.get('iteminfo', {}).get('targets', [])) != expected_targets):
            raise ValueError('ItemInfo needs two ready owned services, exact private targets, automation off and empty inventories')
        browser.evaluate('document.querySelector(\'[onclick="openMarketDialog()"]\').click();true')
        wait(browser, '!busy&&document.getElementById("modal").open&&!!document.querySelector(\'[onclick="submitMarketItemInfo()"]\')')
        browser.evaluate("window.dnfToolItemInfoCalls=[];window.dnfToolOriginalApi=api;api=async function(cmd,payload){const row={cmd,at:new Date().toISOString()};if(cmd==='marketSyncItemInfo')dnfToolItemInfoCalls.push(row);try{const response=await dnfToolOriginalApi(cmd,payload);row.response=response;return response}catch(e){row.error=String(e);throw e}};true")
        facts['submitted'] = True
        save()
        browser.evaluate('document.querySelector(\'[onclick="submitMarketItemInfo()"]\').click();true')
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            facts['calls'] = browser.evaluate('dnfToolItemInfoCalls')
            save()
            if len(facts['calls']) > 1:
                raise RuntimeError('The button submitted more than once')
            if (facts['calls'] and any(key in facts['calls'][0] for key in ('response', 'error'))
                    and browser.evaluate('!busy')):
                break
            time.sleep(.5)
        else:
            raise TimeoutError('Original ItemInfo call is still unresolved; inspect it before any further action')
        facts['after'] = browser.evaluate("api('marketStatus').then(resultOf)")
        facts['observed_after'] = observe('after')
        facts['toast'] = browser.evaluate('document.getElementById("toast").textContent')
        facts['runtime_after'] = robot_runtime_session(workspace, 'linux')
        facts['checks']['button_files_and_services'] = iteminfo_result_matches(
            facts['calls'], facts['before'], facts['after'], facts['observed_before'], facts['observed_after'])
        facts['checks']['robot_preserved'] = (facts['runtime']['robot']['main_pid'] == facts['runtime_after']['robot']['main_pid'])
        facts['exceptions'] = browser.exceptions
        facts['checks']['browser_no_exception'] = not facts['exceptions']
        facts['passed'] = all(facts['checks'].values())
    except Exception as error:
        facts['error'] = str(error)
    finally:
        browser.close()
        facts['finished_at'] = datetime.now(timezone.utc).isoformat()
        save()
    print(json.dumps({'passed': facts['passed'], 'checks': facts['checks'], 'error': facts.get('error'),
                      'facts': str(folder / 'facts.json')}, ensure_ascii=False, indent=2))
    return 0 if facts['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
