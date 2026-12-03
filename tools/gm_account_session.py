"""Bounded real GM account operations with an explicit saved restoration point."""
import argparse
import configparser
import ctypes
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import pickle
import subprocess
import sys

from gm_data_fixture import fingerprint
from gm_guarded_regress import preserve_configuration, restore_route
from product_checks import gm_build_identity
from runtime_context import file_hash, runtime_session


def unchanged_except_password(original, current):
    return (set(original) == set(current) and
            {key: value for key, value in original.items() if key != 'password'} ==
            {key: value for key, value in current.items() if key != 'password'})


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('prepare', 'password', 'ban', 'unban', 'restore', 'inspect'))
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--server-platform', required=True, choices=('linux', 'windows'))
    parser.add_argument('--record', required=True, type=Path)
    parser.add_argument('--observation-dir', required=True, type=Path)
    parser.add_argument('--uid', required=True, type=int)
    parser.add_argument('--cid', required=True, type=int)
    parser.add_argument('--password-env')
    parser.add_argument('--restore-character-location', action='store_true',
                        help='Restore only the two saved location fields after this batch owned real logins')
    args = parser.parse_args()
    if args.restore_character_location and args.action != 'restore':
        parser.error('restore-character-location is only valid during explicit restoration')
    root, output, record = args.workspace.resolve(), args.observation_dir.resolve(), args.record.resolve()
    if (os.name != 'nt' or output.exists() or not output.is_relative_to(root / 'x/dnf-tool')
            or not record.is_relative_to(root / 'x/dnf-tool') or min(args.uid, args.cid) <= 0):
        parser.error('Use Windows, explicit targets and fresh owned evidence paths')
    settings = json.loads((root / 'x/dnf-tool/environment.json').read_text(encoding='utf-8-sig'))
    sys.path[:0] = [*settings.get('python_dependency_paths', []), str(root / 'src/dnf-native/tests')]
    import pymysql
    import gui_support as gui
    runtime = runtime_session(root, args.server_platform)
    cfg = configparser.RawConfigParser()
    cfg.read(root / 'x/dnf-tool/sessions/gm/config/settings.ini', encoding='utf-8-sig')
    connection = pymysql.connect(host=cfg.get('db', 'host'), port=cfg.getint('db', 'port'),
                                 user=cfg.get('db', 'user'), password=cfg.get('db', 'pwd'),
                                 charset='utf8mb4', autocommit=True, cursorclass=pymysql.cursors.DictCursor)

    def inspect():
        with connection.cursor() as query:
            query.execute('SELECT @@datadir AS datadir, NOW() AS local_now, UTC_TIMESTAMP() AS utc_now, '
                          '@@system_time_zone AS system_zone, @@session.time_zone AS session_zone')
            identity = query.fetchone()
            actual = str(identity['datadir']).replace('\\', '/').rstrip('/')
            if (args.server_platform == 'linux' and actual != '/root/dnf-tool/mysql/data'
                    or args.server_platform == 'windows' and
                    not Path(actual).resolve().is_relative_to(Path(runtime['instance']).resolve())):
                raise ValueError('The selected database is not the owned runtime')
            query.execute('SELECT * FROM d_taiwan.accounts WHERE UID=%s', (args.uid,))
            account = query.fetchone()
            query.execute('SELECT * FROM d_taiwan.member_punish_info WHERE m_id=%s ORDER BY 1,2,3', (args.uid,))
            bans = query.fetchall()
            query.execute('SELECT m_id FROM taiwan_cain.charac_info WHERE charac_no=%s AND delete_flag=0', (args.cid,))
            role = query.fetchone()
            if not account or not role or role['m_id'] != args.uid:
                raise ValueError('Target role must belong to the explicit account')
            query.execute('SELECT village,village_prev FROM taiwan_cain.charac_stat WHERE charac_no=%s', (args.cid,))
            location = query.fetchone()
            query.execute('SELECT login_status FROM taiwan_login.login_account_3 WHERE m_id=%s', (args.uid,))
            login = query.fetchone()
            protected = {}
            for table, column in (('d_taiwan.accounts', 'UID'), ('d_taiwan.member_punish_info', 'm_id')):
                query.execute('SELECT * FROM ' + table + ' WHERE ' + column + '<>%s ORDER BY 1,2,3', (args.uid,))
                protected[table] = fingerprint(query.fetchall())
            return {'account': account, 'bans': bans, 'protected': protected,
                    'character_location': location,
                    'login_status': login['login_status'] if login else 0,
                    'database_time': {key: str(value) for key, value in identity.items()}}

    output.mkdir(parents=True)
    facts = {'action': args.action, 'uid': args.uid, 'cid': args.cid, 'runtime': runtime,
             'started_at': datetime.now(timezone.utc).isoformat(), 'operation_completed': False,
             'business_login_verified': False}
    proc = None
    window = None
    try:
        current = inspect()
        facts['database_time'] = current['database_time']
        facts['login_status_before'] = current['login_status']
        facts['character_location_before'] = current['character_location']
        if args.action == 'prepare':
            if record.exists() or current['login_status'] or current['bans']:
                raise ValueError('Use a new receipt and an offline, initially unbanned dedicated account')
            backup = output / 'account-before.private.pickle'
            backup.write_bytes(pickle.dumps(current))
            config_receipt = preserve_configuration(root, output)
            state = {'uid': args.uid, 'cid': args.cid, 'platform': args.server_platform,
                     'game_sha256': runtime['game_sha256'] if args.server_platform == 'linux' else None,
                     'backup': str(backup), 'backup_sha256': file_hash(backup),
                     'configuration': config_receipt, 'status': 'prepared', 'password_hashes': []}
            save(record, state)
        else:
            state = json.loads(record.read_text(encoding='utf-8'))
            allowed_states = ('prepared', 'restored') if args.action == 'inspect' else ('prepared',)
            if (state['status'] not in allowed_states or (state['uid'], state['cid'], state['platform']) !=
                    (args.uid, args.cid, args.server_platform)):
                raise ValueError('The restoration point does not match this target or is already restored')
            if args.server_platform == 'linux' and state['game_sha256'] != runtime['game_sha256']:
                raise ValueError('The original Linux game binary changed during this batch')
            backup = Path(state['backup'])
            if file_hash(backup) != state['backup_sha256']:
                raise ValueError('Private restoration backup changed')
            original = pickle.loads(backup.read_bytes())
            if current['protected'] != original['protected']:
                raise ValueError('Other accounts or punishments changed during this bounded batch')
            if args.action == 'restore':
                if current['login_status'] or not unchanged_except_password(original['account'], current['account']):
                    raise ValueError('Target is online or unrelated account fields changed; inspect before restoring')
                allowed = [original['account']['password'], *state['password_hashes']]
                if current['account']['password'] not in allowed:
                    raise ValueError('Target password was changed by an unowned operation')
                if current['bans']:
                    raise ValueError('Use the real GM unban operation before final restoration')
                if args.restore_character_location:
                    if not original.get('character_location'):
                        raise ValueError('This restoration point did not save the original character location')
                    with connection.cursor() as query:
                        query.execute('SELECT * FROM taiwan_cain.charac_stat WHERE charac_no=%s', (args.cid,))
                        before_location = query.fetchone()
                        saved = original['character_location']
                        query.execute('UPDATE taiwan_cain.charac_stat SET village=%s,village_prev=%s '
                                      'WHERE charac_no=%s AND village=%s AND village_prev=%s',
                                      (saved['village'], saved['village_prev'], args.cid,
                                       current['character_location']['village'], current['character_location']['village_prev']))
                        query.execute('SELECT * FROM taiwan_cain.charac_stat WHERE charac_no=%s', (args.cid,))
                        after_location = query.fetchone()
                    other = lambda row: {key: value for key, value in row.items() if key not in ('village', 'village_prev')}
                    facts['other_character_fields_before_sha256'] = fingerprint(other(before_location))
                    facts['other_character_fields_after_sha256'] = fingerprint(other(after_location))
                    facts['character_location_restored'] = (
                        {key: after_location[key] for key in saved} == saved and
                        facts['other_character_fields_before_sha256'] == facts['other_character_fields_after_sha256'])
                    if not facts['character_location_restored']:
                        raise ValueError('Independent character location restoration failed')
                with connection.cursor() as query:
                    query.execute('UPDATE d_taiwan.accounts SET password=%s WHERE UID=%s',
                                  (original['account']['password'], args.uid))
                restored = inspect()
                facts['account_restored'] = restored['account'] == original['account']
                facts['punishments_restored'] = restored['bans'] == original['bans']
                facts['protected_unchanged'] = restored['protected'] == original['protected']
                facts['configuration_restored'] = restore_route(state['configuration'], Path(state['backup']).parent)
                if not all(facts[key] for key in ('account_restored', 'punishments_restored',
                                                  'protected_unchanged', 'configuration_restored')):
                    raise ValueError('Independent account restoration failed')
                state['status'] = 'restored'
                save(record, state)
            elif args.action in ('password', 'ban', 'unban'):
                if current['login_status']:
                    raise ValueError('Stop the target client before this GM operation')
                build = root / 'x/dnf-tool/sessions/gm'
                source = root / 'src/dnf-gm'
                if subprocess.check_output(['git', '-C', str(source), 'status', '--porcelain'], text=True).strip():
                    raise ValueError('Build and commit the current GM source before this operation')
                commit = subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip()
                facts['gm_binary'] = gm_build_identity(Path(settings['gm_build']), commit)
                if file_hash(build / 'DNF_GM.exe') != facts['gm_binary']['sha256']:
                    raise ValueError('Observed GM differs from the independently built current product')
                os.environ['DNF_GM_BUILD'] = str(build)
                sys.path.insert(0, str(root / 'src/dnf-gm/tools'))
                from regress import core
                proc, window = core.boot(page=10)
                combo = core.ctl(window, 2002)
                gui.wait_for(lambda: core.u.SendMessageW(combo, 0x146, 0, 0) > 0, 'GM account list', 20)
                count = core.u.SendMessageW(combo, 0x146, 0, 0)
                labels = []
                for index in range(count):
                    buffer = ctypes.create_unicode_buffer(512)
                    core.u.SendMessageW(combo, 0x148, index, ctypes.addressof(buffer))
                    if f'(No.{args.cid})' in buffer.value:
                        labels.append((index, buffer.value))
                if len(labels) != 1:
                    raise ValueError('Cannot uniquely select the explicit target in the real GM list')
                core.u.SendMessageW(combo, 0x14E, labels[0][0], 0)
                facts['selected_role'] = labels[0][1]
                if args.action == 'password':
                    password = os.environ[args.password_env]
                    digest = hashlib.md5(password.encode()).hexdigest()
                    state['password_hashes'].append(digest)
                    save(record, state)
                    core.set_text(core.ctl(window, 2010), password)
                    button = 2011
                elif args.action == 'ban':
                    core.u.SendMessageW(core.ctl(window, 2003), 0x14E, 0, 0)
                    core.u.SendMessageW(core.ctl(window, 2004), 0x14E, 0, 0)
                    core.set_text(core.ctl(window, 2005), 'DNFTOOL account login acceptance')
                    button = 2006
                else:
                    button = 2007
                core.press(core.ctl(window, button), 0)
                dialog = gui.wait_for(lambda: next(iter(gui.windows(proc.pid, '#32770')), None), 'GM confirmation', 10)
                # The password confirmation contains the credential: never capture or log its text.
                facts['confirmation_seen'] = True
                gui.press(gui.user.GetDlgItem(dialog, 1))
                def applied():
                    row = inspect()
                    return (row['account']['password'] == digest if args.action == 'password' else
                            bool(row['bans']) if args.action == 'ban' else not row['bans'])
                gui.wait_for(applied, 'GM account operation data readback', 20)
                core.set_text(core.ctl(window, 2010), '')
        after = inspect()
        facts['account_sha256'] = fingerprint(after['account'])
        facts['character_location_after'] = after['character_location']
        facts['ban_count'] = len(after['bans'])
        facts['punishments'] = [{key: str(value) for key, value in row.items()
                                if key in ('m_id', 'punish_type', 'punish_value', 'apply_flag', 'start_time', 'end_time', 'reason')}
                               for row in after['bans']]
        facts['database_time_after'] = after['database_time']
        facts['operation_completed'] = True
    except Exception as exc:
        facts['error'] = str(exc)
    finally:
        if proc is not None:
            if window and gui.user.IsWindow(window):
                gui.user.PostMessageW(window, 0x0010, 0, 0)
            try:
                facts['gm_normal_exit_code'] = proc.wait(timeout=15)
                if facts['gm_normal_exit_code'] != 0:
                    facts['error'] = 'The owned GM exited abnormally'
            except subprocess.TimeoutExpired:
                facts['error'] = 'Owned GM remains live; inspect the same process before proceeding'
                facts['gm_live_pid'] = proc.pid
        connection.close()
        facts['finished_at'] = datetime.now(timezone.utc).isoformat()
        save(output / 'facts.json', facts)
    print(json.dumps({key: facts.get(key) for key in ('action', 'operation_completed', 'ban_count', 'error')}, ensure_ascii=False))
    return 0 if facts['operation_completed'] and 'error' not in facts else 1


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
