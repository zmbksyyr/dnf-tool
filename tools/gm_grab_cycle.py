"""Verify real client hover-to-GM queue behavior with an existing visible item."""
import argparse
import configparser
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import time

from gm_guarded_regress import preserve_configuration, restore_route
from gm_data_fixture import fingerprint
from inventory_fixture import occupied, unpack_inventory
from owned_assets import is_owned_linux_database
from product_checks import run
from runtime_context import runtime_session


def cycle_passed(facts):
    report = facts.get('report', {})
    expected = facts.get('expected_id')
    return (facts.get('error') is None and facts.get('restoration_error') is None
            and facts.get('assets_unchanged') is True and facts.get('configuration_restored') is True
            and facts.get('window_order_restored') is True
            and facts.get('before') == facts.get('after') and bool(facts.get('before', {}).get('inventory_rows_sha256'))
            and facts.get('command', {}).get('returncode') == 0
            and report.get('passed') is True
            and report.get('counts') == {'pass': 1, 'fail': 0, 'skip': 0}
            and report.get('cases', {}).get('env.grab_live', {}).get('status') == 'pass'
            and isinstance(expected, int) and not isinstance(expected, bool) and expected > 0
            and bool(facts.get('observed_ids')) and set(facts['observed_ids']) == {expected})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--server-platform', required=True, choices=('windows', 'linux'))
    parser.add_argument('--observation-dir', required=True, type=Path)
    parser.add_argument('--uid', required=True, type=int)
    parser.add_argument('--cid', required=True, type=int)
    parser.add_argument('--slot', required=True, type=int, help='Existing 61-byte inventory slot; no item is created')
    parser.add_argument('--expected-id', required=True, type=int)
    parser.add_argument('--hover-x', required=True, type=int, help='Item position relative to the real 800x600 game window')
    parser.add_argument('--hover-y', required=True, type=int)
    args = parser.parse_args()
    workspace, directory = args.workspace.resolve(), args.observation_dir.resolve()
    if (os.name != 'nt' or not directory.is_relative_to(workspace / 'x/dnf-tool') or directory.exists()
            or min(args.uid, args.cid, args.expected_id) <= 0 or args.slot < 0
            or not 0 <= args.hover_x < 800 or not 0 <= args.hover_y < 600):
        parser.error('Use Windows, a fresh owned output, and a visible existing item in the owned 800x600 client')
    settings = json.loads((workspace / 'x/dnf-tool/environment.json').read_text(encoding='utf-8-sig'))
    sys.path[:0] = [str(workspace / 'src/dnf-native/tests'), *settings.get('python_dependency_paths', [])]
    import gui_support as gui
    import pymysql
    runtime = runtime_session(workspace, args.server_platform)
    state = json.loads((workspace / 'x/dnf-tool/sessions/client/state.json').read_text(encoding='utf-8'))
    if state['phase'] != 'running' or len(state['game_pids']) != 1:
        raise ValueError('Expected one running owned real client')
    pid = state['game_pids'][0]
    window = next(iter(gui.windows(pid, '\u5730\u4e0b\u57ce\u4e0e\u52c7\u58eb')), None)
    if not window or gui.user.IsIconic(window):
        raise ValueError('Keep the owned client and selected item visible before acceptance')
    rect = wintypes.RECT()
    gui.user.GetWindowRect(window, ctypes.byref(rect))
    if rect.right - rect.left != 800 or rect.bottom - rect.top != 600:
        raise ValueError('Confirm item coordinates in the existing 800x600 client')
    gui.user.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    gui.user.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    gui.user.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, wintypes.UINT]
    was_topmost = bool(gui.user.GetWindowLongPtrW(window, -20) & 8)
    config = configparser.RawConfigParser()
    config.read(workspace / 'x/dnf-tool/sessions/gm/config/settings.ini', encoding='utf-8-sig')
    connection = pymysql.connect(host=config.get('db', 'host'), port=config.getint('db', 'port'),
                                 user=config.get('db', 'user'), password=config.get('db', 'pwd'),
                                 charset='utf8mb4', autocommit=True)

    def snapshot():
        with connection.cursor() as cursor:
            cursor.execute('SELECT @@datadir')
            actual = str(cursor.fetchone()[0]).replace('\\', '/').rstrip('/')
            if (args.server_platform == 'linux' and not is_owned_linux_database(actual)
                    or args.server_platform == 'windows' and
                    not Path(actual).resolve().is_relative_to(Path(runtime['instance']).resolve())):
                raise ValueError('GM is not connected to the owned server database')
            cursor.execute('SELECT UID FROM d_taiwan.accounts WHERE accountname=%s', (str(state['account']),))
            if cursor.fetchall() != ((args.uid,),):
                raise ValueError('The real client login name does not belong to the requested UID')
            cursor.execute('SELECT login_status FROM taiwan_login.login_account_3 WHERE m_id=%s', (args.uid,))
            if cursor.fetchone() != (1,):
                raise ValueError('The owned client account must be online')
            cursor.execute('SELECT charac_no FROM taiwan_cain.charac_info WHERE m_id=%s ORDER BY charac_no', (args.uid,))
            cids = [row[0] for row in cursor.fetchall()]
            if args.cid not in cids:
                raise ValueError('Target CID does not belong to the real client account')
            cursor.execute('SELECT * FROM taiwan_cain_2nd.inventory WHERE charac_no IN (' +
                           ','.join(['%s'] * len(cids)) + ') ORDER BY charac_no', cids)
            rows = cursor.fetchall()
            columns = [row[0] for row in cursor.description]
            cursor.execute('SELECT inventory FROM taiwan_cain_2nd.inventory WHERE charac_no=%s', (args.cid,))
            items = occupied(unpack_inventory(bytes(cursor.fetchone()[0])))
            return {'cids': cids, 'columns': columns, 'inventory_rows_sha256': fingerprint(rows), 'items': items}

    facts = {'started_at': datetime.now(timezone.utc).isoformat(), 'runtime': runtime, 'client_pid': pid,
             'uid': args.uid, 'cid': args.cid, 'slot': args.slot, 'expected_id': args.expected_id,
             'was_topmost': was_topmost, 'hover_screen': [rect.left + args.hover_x, rect.top + args.hover_y],
             'passed': False, 'configuration_restored': False, 'window_order_restored': False}
    backup = None
    directory.mkdir(parents=True)
    try:
        facts['before'] = snapshot()
        if not any(item['slot'] == args.slot and item['id'] == args.expected_id for item in facts['before']['items']):
            raise ValueError('Selected existing slot does not contain the expected item')
        backup = preserve_configuration(workspace, directory)
        if not gui.user.SetWindowPos(window, ctypes.c_void_p(-1), 0, 0, 0, 0, 0x13):
            raise ctypes.WinError(ctypes.get_last_error())
        # GM defaults to polling immediately. Clear hover before it starts so
        # this sample cannot have entered its queue before the selected case.
        gui.user.SetCursorPos(rect.left + 120, rect.top + 480)
        time.sleep(0.3)
        driver = directory / 'driver'
        driver.mkdir()
        command = [sys.executable, '-B', str(workspace / 'src/dnf-tool/tools/product_checks.py'), 'gm-regress',
                   '--workspace', str(workspace), '--server-platform', args.server_platform,
                   '--observation-dir', str(directory / 'regress'), '--case-group', 'manual',
                   '--case-prefix', 'env.grab_live', '--collect']
        facts['command'] = run(command, workspace / 'src/dnf-tool', driver,
                               dict(os.environ, PYTHONIOENCODING='utf-8',
                                    DNF_GM_HOVER=','.join(map(str, facts['hover_screen']))))
        report = json.loads((directory / 'regress/facts.json').read_text(encoding='utf-8'))
        facts['report'] = {key: report[key] for key in ('passed', 'cases', 'counts', 'gm_binary')}
        raw = (directory / 'regress/child.stdout.txt').read_text(encoding='utf-8')
        facts['observed_ids'] = list(map(int, re.findall(r'\u53d6\u7801 #(\d+)', raw)))
    except Exception as exc:
        facts['error'] = str(exc)
    finally:
        try:
            facts['after'] = snapshot()
            facts['assets_unchanged'] = facts.get('before') == facts['after']
        except Exception as exc:
            facts['restoration_error'] = str(exc)
        if backup is not None:
            try:
                facts['configuration_restored'] = restore_route(backup, directory)
            except Exception as exc:
                facts['restoration_error'] = str(exc)
        if gui.user.IsWindow(window):
            gui.user.SetWindowPos(window, ctypes.c_void_p(-1 if was_topmost else -2), 0, 0, 0, 0, 0x13)
            facts['window_order_restored'] = bool(gui.user.GetWindowLongPtrW(window, -20) & 8) == was_topmost
        connection.close()
        facts['passed'] = cycle_passed(facts)
        facts['finished_at'] = datetime.now(timezone.utc).isoformat()
        facts['scope'] = ('Actual current client hover, GM UI/queue and quiet/dedup behavior; account inventory '
                          'rows, configuration and window order preserved. No item grant or server-platform equivalence inferred.')
        (directory / 'facts.json').write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(facts, ensure_ascii=False, indent=2))
    return 0 if facts['passed'] else 1


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
