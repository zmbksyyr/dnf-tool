"""Reuse real GM ban/unban and Robot Web tools for one bounded positive-negative-positive login cycle."""
import argparse
import configparser
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

from browser_cdp import Browser
from product_checks import run
from robot_create_cycle import additions, canonical, channel_clock_matches, HEARTBEAT, PERIODIC_LOG, snapshot
from robot_web_session import open_robot_page
from runtime_context import robot_runtime_session
from owned_assets import is_owned_uid, is_owned_linux_database


def data_guard(before, after, uid, cid):
    if before['schema_sha256'] != after['schema_sha256'] or set(before['tables']) != set(after['tables']):
        raise ValueError('Business schema or table set changed')
    natural = {
        'd_taiwan.member_join_info': ('m_id', uid, {'ip', 'login_ip', 'login_time'}),
        'taiwan_cain.charac_stat': ('charac_no', cid, {'last_play_time', 'total_play_time'}),
        'taiwan_cain.event_dungeon_clear': ('charac_no', cid, {'update_time'}),
        'taiwan_cain_2nd.fair_pvp_score': ('charac_no', cid, {'pvp_mission_info'}),
        'taiwan_game_event.event_1306_account_reward': ('m_id', uid, {'occ_date'}),
        'taiwan_login.churn_member_info': ('m_id', uid, {'last_update_time', 'play_info'}),
        'taiwan_login.login_account_3': ('m_id', uid, {'last_login_date'}),
        'taiwan_login.member_login': ('m_id', uid, {'expire_time', 'last_play_time', 'login_time'}),
    }
    changes = {}
    for name, old in before['tables'].items():
        new = after['tables'][name]
        if any(old[k] != new[k] for k in ('columns', 'engine', 'collation', 'counter')):
            raise ValueError('Table structure or next-ID changed: ' + name)
        if old['rows'] == new['rows']:
            continue
        if name in natural:
            key, target, ignored = natural[name]
            def protected(table):
                result = []
                for row in table['rows']:
                    values = dict(zip(table['columns'], row))
                    if values[key] == target:
                        values = {k: v for k, v in values.items() if k not in ignored}
                    result.append(canonical(values))
                return sorted(result)
            if protected(old) != protected(new):
                raise ValueError('Protected target or non-target values changed: ' + name)
            changes[name] = {'kind': 'original-target-login-statistics', 'fields': sorted(ignored)}
        elif HEARTBEAT.fullmatch(name):
            def protected(table):
                return sorted(canonical({k:v for k,v in zip(table['columns'], row) if k not in ('seen','observed')}) for row in table['rows'])
            if protected(old) != protected(new):
                raise ValueError('Bridge identity changed: ' + name)
            changes[name] = {'kind': 'existing-bridge-heartbeat'}
        elif name == 'taiwan_cain.game_channel':
            if not channel_clock_matches(old, new):
                raise ValueError('Channel non-clock state changed')
            changes[name] = {'kind': 'original-channel-clock'}
        elif name in ('taiwan_cain_log.dnf_hack_log', 'taiwan_login.member_play_info'):
            # The original game aggregates an existing same-day row on repeated
            # login, rather than always appending a new statistics row.
            ignored = ({'cnt', 'last_time'} if name == 'taiwan_cain_log.dnf_hack_log' else
                       {'play_time', 'play_count', 'last_play_time', 'ting_count'})
            def separated(table):
                target_rows, other_rows = {}, []
                for row in table['rows']:
                    values = dict(zip(table['columns'], row))
                    target = values['m_id'] == uid and (name != 'taiwan_cain_log.dnf_hack_log' or values['charac_no'] == cid)
                    if not target:
                        other_rows.append(canonical(row))
                        continue
                    identity = canonical({k:v for k,v in values.items() if k not in ignored})
                    if identity in target_rows:
                        raise ValueError('Ambiguous original target statistics identity: ' + name)
                    target_rows[identity] = values
                return target_rows, sorted(other_rows)
            original_targets, original_others = separated(old)
            current_targets, current_others = separated(new)
            if original_others != current_others or not original_targets.keys() <= current_targets.keys():
                raise ValueError('Original or non-target statistics changed: ' + name)
            for identity, values in original_targets.items():
                for field in ignored - {'last_time', 'last_play_time'}:
                    if current_targets[identity][field] < values[field]:
                        raise ValueError('Original target statistics decreased: ' + name)
            changes[name] = {'kind':'original-target-aggregated-login-statistics', 'fields':sorted(ignored),
                             'added':len(current_targets)-len(original_targets)}
        elif PERIODIC_LOG.fullmatch(name):
            rows = additions(old['rows'], new['rows'])
            changes[name] = {'kind': 'append-only-original-statistics', 'added': len(rows)}
        else:
            raise ValueError('Unexpected business data change: ' + name)
    return {'passed': True, 'tables': len(before['tables']), 'natural_changes': changes,
            'assets_non_target_schema_counters_unchanged': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--server-platform', required=True, choices=('linux', 'windows'))
    parser.add_argument('--uid', required=True, type=int)
    parser.add_argument('--cid', required=True, type=int)
    parser.add_argument('--observation-dir', required=True, type=Path)
    args = parser.parse_args()
    workspace, directory = args.workspace.resolve(), args.observation_dir.resolve()
    if (os.name != 'nt' or not directory.is_relative_to(workspace / 'x/dnf-tool') or directory.exists()
            or not is_owned_uid(args.uid) or args.cid <= 0):
        parser.error('Use Windows driver, one owned test Robot and a new output directory')
    directory.mkdir(parents=True)
    settings = json.loads((workspace / 'x/dnf-tool/environment.json').read_text(encoding='utf-8-sig'))
    sys.path[:0] = settings.get('python_dependency_paths', [])
    import pymysql
    tools = workspace / 'src/dnf-tool/tools'
    runtime = robot_runtime_session(workspace, args.server_platform)
    cfg = configparser.RawConfigParser()
    cfg.read(workspace / 'x/dnf-tool/sessions/gm/config/settings.ini', encoding='utf-8-sig')
    conn = pymysql.connect(host=cfg.get('db','host'), port=cfg.getint('db','port'),
                           user=cfg.get('db','user'), password=cfg.get('db','pwd'), charset='utf8mb4', autocommit=True)
    with conn.cursor() as cur:
        cur.execute('SELECT @@datadir')
        actual = cur.fetchone()[0].replace('\\','/').rstrip('/')
        if (args.server_platform == 'linux' and actual != '/root/dnf-tool/mysql/data' or
                args.server_platform == 'windows' and not Path(actual).resolve().is_relative_to(Path(runtime['instance']).resolve())):
            raise ValueError('Database is outside the owned session')
    env = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONDONTWRITEBYTECODE='1')
    env['PYTHONPATH'] = os.pathsep.join(settings.get('python_dependency_paths', []) + ([env['PYTHONPATH']] if env.get('PYTHONPATH') else []))
    common = ['--workspace', str(workspace), '--server-platform', args.server_platform]
    record = directory / 'account-state.json'
    account_args = [*common, '--uid', str(args.uid), '--cid', str(args.cid), '--record', str(record)]
    facts = {'started_at': datetime.now(timezone.utc).isoformat(), 'runtime': runtime, 'uid': args.uid, 'cid': args.cid,
             'passed': False, 'restored': False, 'steps': {}, 'observations': {},
             'scope': 'Actual selected Robot positive-negative-positive Web/GM/core/DB cycle; no client motion claim and no explicit original rejection reason inferred from absence of login'}
    before = None
    browser = Browser(workspace / 'x/dnf-tool/browser-profile')

    def save(name, value):
        (directory / name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')

    def command(label, script, arguments):
        nonlocal browser
        out = directory / label
        out.mkdir()
        if script == 'robot_web_session.py':
            # The existing browser driver owns one fixed CDP port/profile.
            # Release it before invoking another tool that uses the same driver.
            browser.close()
            browser = None
        try:
            value = run([sys.executable, '-B', str(tools / script), *arguments], workspace / 'src/dnf-tool', out, env)
        finally:
            if browser is None:
                browser = Browser(workspace / 'x/dnf-tool/browser-profile')
                open_robot_page(browser, runtime['web_url'])
        facts['steps'][label] = value
        if value['returncode']:
            raise RuntimeError(label + ' failed; inspect its original output and same product operation')
        return out

    def gm(label, action, extra=()):
        return command(label, 'gm_account_session.py', [action, *account_args, '--observation-dir', str(directory / (label+'-result')), *extra])

    def web(label, action):
        return command(label, 'robot_web_session.py', [action, *common, '--uid', str(args.uid), '--observation-dir', str(directory / (label+'-result'))])

    def state():
        return browser.evaluate("api('robotsStatus',{count:1000}).then(resultOf)")

    def observe(label, online):
        if args.server_platform == 'windows':
            command(label+'-core', 'windows_town_observe.py', ['--workspace',str(workspace),'--uid',str(args.uid)])
        else:
            out = directory / (label+'-core')
            out.mkdir()
            value = run(['wsl.exe','-d','dnf-linux','--','python3','-B','/mnt/'+workspace.drive[0].lower()+workspace.as_posix()[2:]+'/src/dnf-tool/tools/linux_town_observe.py',
                         '--workspace','/mnt/'+workspace.drive[0].lower()+workspace.as_posix()[2:],'--uid',str(args.uid)], workspace / 'src/dnf-tool', out, env)
            facts['steps'][label+'-core'] = value
            if value['returncode']:raise RuntimeError('Original Linux core observation failed')
        core = json.loads((directory/(label+'-core')/'child.stdout.txt').read_text(encoding='utf-8'))
        with conn.cursor() as cur:
            cur.execute('SELECT m_id FROM taiwan_login.login_account_3 WHERE login_status<>0 ORDER BY m_id')
            db_online = [row[0] for row in cur.fetchall()]
        current = state()
        facts['observations'][label] = {'core':core,'database_online':db_online,'web':current}
        if online:
            if db_online != [args.uid] or len(core['users']) != 1 or core['users'][0]['cid'] != args.cid or core['users'][0]['uid'] != args.uid or current['running'] != 1:
                raise ValueError('Real online identity or original core/database state differs')
        elif db_online or core['users'] or current['running']:
            raise ValueError('Target did not become offline or unrelated online accounts appeared')

    try:
        open_robot_page(browser, runtime['web_url'])
        initial = state()
        auto = browser.evaluate("api('autoStatus').then(resultOf)")
        if auto['enabled'] or auto['actors'] or initial['running'] or any(r.get('actor_attached') for r in initial.get('robots', [])):
            raise ValueError('Cycle needs empty manual mode and no attached actors')
        before = snapshot(conn)
        save('before.private.json', before)
        gm('prepare','prepare')
        web('positive-online','online')
        observe('positive', True)
        web('positive-logout','logout')
        observe('positive-offline', False)
        gm('ban','ban')
        web('negative-online','online-unconfirmed')
        observe('negative', False)
        if any(r.get('actor_attached') for r in state()['robots'] if r['uid'] == args.uid):
            web('negative-release','logout')
        gm('unban','unban')
        web('recovered-online','online')
        observe('recovered', True)
        web('recovered-logout','logout')
        observe('recovered-offline', False)
        facts['cycle_completed'] = True
    except Exception as exc:
        facts['error'] = str(exc)
    finally:
        if record.exists():
            try:
                current = state()
                attached = [r for r in current['robots'] if r['uid'] == args.uid and (r.get('online') or r.get('actor_attached'))]
                if attached:
                    web('cleanup-logout','logout')
                gm('cleanup-inspect','inspect')
                inspected = json.loads((directory/'cleanup-inspect-result/facts.json').read_text(encoding='utf-8'))
                if inspected['ban_count']:
                    if not all(r.get('reason') == 'DNFTOOL account login acceptance' for r in inspected['punishments']):
                        raise ValueError('Unattributed punishment; preserve it for inspection')
                    gm('cleanup-unban','unban')
                gm('restore','restore', ['--restore-character-location'])
                observe('final', False)
                after = snapshot(conn)
                save('after.private.json', after)
                guard = data_guard(before, after, args.uid, args.cid)
                save('data-guard.json', guard)
                facts['restored'] = True
            except Exception as exc:
                facts['restoration_error'] = str(exc)
        browser.close()
        conn.close()
        facts['finished_at'] = datetime.now(timezone.utc).isoformat()
        facts['passed'] = bool(facts.get('cycle_completed') and facts['restored'] and not facts.get('error'))
        save('facts.json', facts)
    print(json.dumps({k:facts.get(k) for k in ('passed','cycle_completed','restored','error','restoration_error')}, ensure_ascii=False))
    return 0 if facts['passed'] else 1


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
