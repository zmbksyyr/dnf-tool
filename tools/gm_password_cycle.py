"""Repeat real GM password reset, launcher authentication and independent restoration."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import pickle
import secrets
import sys

from product_checks import run


EXPECTED = {'baseline-old': 'credential_accepted_game_started', 'reset-old': 'credential_rejected',
            'reset-new': 'credential_accepted_game_started', 'restored-new': 'credential_rejected',
            'restored-old': 'credential_accepted_game_started'}


def cycle_passed(facts):
    commands, results = facts.get('commands', {}), facts.get('results', {})
    expected_steps = set(EXPECTED) | {'prepare', 'password', 'restore',
                                    'baseline-old-stop', 'reset-new-stop', 'restored-old-stop'}
    restore = results.get('restore', {})
    return (not facts.get('error') and not facts.get('restoration_error')
            and set(commands) == expected_steps and all(row.get('returncode') == 0 for row in commands.values())
            and all(results.get(name, {}).get('outcome') == outcome for name, outcome in EXPECTED.items())
            and results.get('password', {}).get('operation_completed') is True
            and results.get('password', {}).get('gm_normal_exit_code') == 0
            and all(restore.get(key) is True for key in ('account_restored', 'punishments_restored',
                                                       'protected_unchanged', 'configuration_restored')))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--observation-dir', required=True, type=Path)
    parser.add_argument('--server-platform', required=True, choices=('windows', 'linux'))
    parser.add_argument('--uid', required=True, type=int)
    parser.add_argument('--cid', required=True, type=int)
    parser.add_argument('--account', required=True)
    parser.add_argument('--old-password-env', required=True)
    args = parser.parse_args()
    root, output = args.workspace.resolve(), args.observation_dir.resolve()
    if output.exists() or not output.is_relative_to(root / 'x/dnf-tool'):
        parser.error('Use a fresh owned observation directory')
    old = os.environ[args.old_password_env]
    env = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONDONTWRITEBYTECODE='1',
               DNF_TOOL_CYCLE_OLD_PASSWORD=old, DNF_TOOL_CYCLE_NEW_PASSWORD='DnfTool'+secrets.token_hex(6))
    output.mkdir(parents=True)
    facts = {'passed': False, 'commands': {}, 'results': {},
             'scope': 'Real GM reset and actual launcher credential decisions against the selected database; '
                      'game admission and server ban enforcement require separate acceptance.'}
    common = ['--workspace', str(root), '--server-platform', args.server_platform]
    tools = root / 'src/dnf-tool/tools'
    record = output / 'state.json'
    client_started = False

    def execute(name, argv, result_path=None):
        driver = output / 'commands' / name
        driver.mkdir(parents=True)
        facts['commands'][name] = run([sys.executable, '-B', *map(str, argv)], root / 'src/dnf-tool', driver, env)
        if result_path and result_path.exists():
            facts['results'][name] = json.loads(result_path.read_text(encoding='utf-8'))
        if facts['commands'][name]['returncode']:
            raise RuntimeError('Actual operation failed: ' + name)

    def gm(action):
        execute(action, [tools / 'gm_account_session.py', action, *common, '--record', record,
                        '--observation-dir', output / action, '--uid', args.uid, '--cid', args.cid,
                        *(['--password-env', 'DNF_TOOL_CYCLE_NEW_PASSWORD'] if action == 'password' else [])],
                output / action / 'facts.json')

    def stop(name):
        nonlocal client_started
        execute(name + '-stop', [tools / 'client_session.py', 'stop', *common])
        client_started = False

    def probe(name, new=False):
        nonlocal client_started
        execute(name, [tools / 'client_login_probe.py', *common, '--observation-dir', output / name,
                       '--account', args.account, '--password-env',
                       'DNF_TOOL_CYCLE_NEW_PASSWORD' if new else 'DNF_TOOL_CYCLE_OLD_PASSWORD'],
                output / name / 'facts.json')
        outcome = facts['results'][name]['outcome']
        client_started = outcome == 'credential_accepted_game_started'
        if outcome != EXPECTED[name]:
            raise RuntimeError('Unexpected actual credential decision: ' + name)
        if client_started:
            stop(name)

    try:
        gm('prepare')
        state = json.loads(record.read_text(encoding='utf-8'))
        backup = Path(state['backup'])
        if hashlib.sha256(backup.read_bytes()).hexdigest() != state['backup_sha256']:
            raise ValueError('Private restoration backup changed')
        original = pickle.loads(backup.read_bytes())
        if (str(original['account']['accountname']) != args.account
                or original['account']['password'] != hashlib.md5(old.encode()).hexdigest()):
            raise ValueError('Explicit account and old credential do not match this restoration point')
        probe('baseline-old')
        gm('password')
        probe('reset-old')
        probe('reset-new', True)
    except Exception as exc:
        facts['error'] = str(exc)
    finally:
        try:
            if client_started:
                stop('recovery')
            if record.exists() and json.loads(record.read_text(encoding='utf-8'))['status'] == 'prepared':
                gm('restore')
        except Exception as exc:
            facts['restoration_error'] = str(exc)
    if not facts.get('error') and not facts.get('restoration_error'):
        try:
            probe('restored-new', True)
            probe('restored-old')
        except Exception as exc:
            facts['error'] = str(exc)
        finally:
            if client_started:
                try:
                    stop('recovery')
                except Exception as exc:
                    facts['restoration_error'] = str(exc)
    facts['passed'] = cycle_passed(facts)
    (output / 'facts.json').write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(facts, ensure_ascii=False))
    return 0 if facts['passed'] else 1


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
