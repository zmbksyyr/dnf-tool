"""Observe the real launcher's credential decision; game admission is a separate check."""
import argparse
import configparser
import ctypes
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from client_session import processes, save
from runtime_context import file_hash, runtime_session


def launcher_outcome(message, pids):
    if message == '账号密码错误或不存在!' and pids == []:
        return 'credential_rejected'
    if message == '登录成功!' and len(pids) == 1:
        return 'credential_accepted_game_started'
    return 'unresolved'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--server-platform', required=True, choices=('linux', 'windows'))
    parser.add_argument('--observation-dir', required=True, type=Path)
    parser.add_argument('--account', required=True)
    parser.add_argument('--password-env', required=True)
    args = parser.parse_args()
    root, output = args.workspace.resolve(), args.observation_dir.resolve()
    if os.name != 'nt' or not output.is_relative_to(root / 'x/dnf-tool') or output.exists():
        parser.error('Use Windows and a fresh observation directory under x/dnf-tool')
    password = os.environ[args.password_env]
    runtime = runtime_session(root, args.server_platform)
    state_path = root / 'x/dnf-tool/sessions/client/state.json'
    state = json.loads(state_path.read_text(encoding='utf-8'))
    client = Path(state['client']).resolve()
    if (not client.is_relative_to(root / 'x/dnf-tool/sessions/client')
            or state['session_instance'] != runtime['instance']):
        raise ValueError('Prepared client does not belong to this runtime')

    def owned():
        return [row['ProcessId'] for row in processes() if row.get('ExecutablePath') and
                Path(row['ExecutablePath']).resolve() == client / 'DNF.exe']

    if owned():
        raise ValueError('Stop the owned game normally before testing another credential')
    server_pvf = Path(runtime['instance']) / 'home/neople/game/Script.pvf'
    if file_hash(client / 'Script.pvf') != file_hash(server_pvf):
        raise ValueError('Client and server PVF differ')
    sys.path.insert(0, str(root / 'src/dnf-native/tests'))
    import gui_support as gui
    cfg = configparser.RawConfigParser()
    cfg.read(Path(runtime['instance']) / 'robot/conf/config.ini', encoding='utf-8-sig')
    db = cfg['db']
    output.mkdir(parents=True)
    facts = {'started_at': datetime.now(timezone.utc).isoformat(), 'account': args.account,
             'runtime': runtime, 'outcome': 'unresolved', 'game_admission_verified': False,
             'launcher_sha256': file_hash(client / 'DNFLogin.exe')}
    launcher = subprocess.Popen([str(client / 'DNFLogin.exe')], cwd=client,
                                env=dict(os.environ, GAME_SERVER_IP='127.0.0.1'),
                                creationflags=subprocess.CREATE_NO_WINDOW)
    facts['launcher_pid'] = launcher.pid
    try:
        window = gui.wait_for(lambda: next(iter(gui.windows(launcher.pid, 'DNFLoginWndClass')), None),
                              'owned credential probe launcher', 20)
        for identifier, value in {1001: db['db_host'], 1002: db['db_port'], 1003: db['db_user_name'],
                                  1004: db['db_password'], 1005: args.account, 1006: password}.items():
            buffer = ctypes.create_unicode_buffer(value)
            gui.user.SendMessageW(gui.user.GetDlgItem(window, identifier), 0x000C, 0,
                                  ctypes.addressof(buffer))
        gui.click(window, 1009)
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            message = gui.title(gui.user.GetDlgItem(window, 1007))
            pids = owned()
            facts.update(message=message, game_pids=pids)
            decision = launcher_outcome(message, pids)
            if decision == 'credential_rejected':
                facts['outcome'] = 'credential_rejected'
                gui.user.PostMessageW(window, 0x0010, 0, 0)
                facts['launcher_exit_code'] = launcher.wait(timeout=10)
                break
            if decision == 'credential_accepted_game_started':
                facts['outcome'] = 'credential_accepted_game_started'
                gui.user.ShowWindow(window, 0)
                state.update(phase='running', launcher_pid=launcher.pid, game_pids=pids,
                             account=args.account, started_at=facts['started_at'], server_runtime=runtime)
                for key in ('windows_now', 'screenshot', 'screenshot_error', 'stopped_at'):
                    state.pop(key, None)
                save(state_path, state)
                break
            if launcher.poll() is not None:
                raise RuntimeError('The credential probe launcher exited before deciding')
            time.sleep(0.2)
        if facts['outcome'] == 'unresolved':
            raise RuntimeError('Credential decision unresolved; inspect the recorded live launcher, do not restart')
    except Exception as exc:
        facts['error'] = str(exc)
    finally:
        facts['finished_at'] = datetime.now(timezone.utc).isoformat()
        save(output / 'facts.json', facts)
    print(json.dumps({key: facts.get(key) for key in ('outcome', 'game_pids', 'error')}, ensure_ascii=False))
    return 0 if facts['outcome'] != 'unresolved' and 'error' not in facts else 1


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
