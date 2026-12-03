"""Run three real GM bubble reward cases and independently verify their cleanup."""
import argparse
import configparser
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

from gm_data_fixture import fingerprint
from gm_grant_regress import inspect as inspect_grant, restoration_matches as grant_restored
from product_checks import run
from runtime_context import runtime_session


CASES = ('db.bubble_rewards', 'db.bubble_stop', 'db.bubble_frozen_config')
BILLING = ('cash_cera', 'cash_cera_point')


def restoration_matches(before, after):
    if not isinstance(before, dict) or not isinstance(after, dict) or before != after:
        return False
    if not grant_restored(before.get('data'), after.get('data')) or set(before.get('billing', {})) != set(BILLING):
        return False
    return all(row.get('sha256') and row.get('columns') and isinstance(row.get('count'), int)
               for row in before['billing'].values())


def inspect(workspace, platform, runtime, targets=None):
    import pymysql
    data = inspect_grant(workspace, platform, runtime, targets)
    cfg = configparser.RawConfigParser()
    cfg.read(workspace / 'x/dnf-tool/sessions/gm/config/settings.ini', encoding='utf-8-sig')
    connection = pymysql.connect(host=cfg.get('db', 'host'), port=cfg.getint('db', 'port'),
                                 user=cfg.get('db', 'user'), password=cfg.get('db', 'pwd'),
                                 charset='utf8mb4', autocommit=True)
    try:
        billing = {}
        with connection.cursor() as cursor:
            cursor.execute('SELECT @@datadir')
            if str(cursor.fetchone()[0]).replace('\\', '/').rstrip('/') != data['datadir']:
                raise ValueError('Billing and source inspection target different databases')
            for table in BILLING:
                cursor.execute('SELECT * FROM taiwan_billing.' + table + ' ORDER BY account')
                rows = cursor.fetchall()
                billing[table] = {'sha256': fingerprint(rows), 'count': len(rows),
                                  'columns': [column[0] for column in cursor.description]}
        return {'data': data, 'billing': billing}
    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--server-platform', required=True, choices=('windows', 'linux'))
    parser.add_argument('--observation-dir', required=True, type=Path)
    args = parser.parse_args()
    workspace, directory = args.workspace.resolve(), args.observation_dir.resolve()
    if not directory.is_relative_to(workspace / 'x/dnf-tool') or directory.exists():
        parser.error('Use a fresh observation directory under x/dnf-tool')
    directory.mkdir(parents=True)
    settings = json.loads((workspace / 'x/dnf-tool/environment.json').read_text(encoding='utf-8-sig'))
    sys.path[:0] = settings.get('python_dependency_paths', [])
    runtime = runtime_session(workspace, args.server_platform)
    facts = {'started_at': datetime.now(timezone.utc).isoformat(), 'runtime': runtime,
             'passed': False, 'collection_complete': False, 'fixture_restored': False}
    before = None
    try:
        before = inspect(workspace, args.server_platform, runtime)
        (directory / 'before.private.json').write_text(json.dumps(before, ensure_ascii=False, indent=2), encoding='utf-8')
        command = [sys.executable, '-B', str(workspace / 'src/dnf-tool/tools/product_checks.py'), 'gm-regress',
                   '--workspace', str(workspace), '--server-platform', args.server_platform,
                   '--observation-dir', str(directory / 'regress'), '--case-group', 'all', '--collect']
        for name in CASES:
            command += ['--case-prefix', name]
        env = dict(os.environ, PYTHONIOENCODING='utf-8')
        driver = directory / 'driver'
        driver.mkdir()
        facts['command'] = run(command, workspace / 'src/dnf-tool', driver, env)
        report = json.loads((directory / 'regress/facts.json').read_text(encoding='utf-8'))
        facts.update({key: report[key] for key in ('cases', 'counts', 'gm_binary')})
        facts['collection_complete'] = (report['collection_complete'] and set(report['cases']) == set(CASES))
        facts['passed'] = bool(report['passed'] and facts['collection_complete'])
    except Exception as exc:
        facts['error'] = str(exc)
    finally:
        if before is not None:
            try:
                after = inspect(workspace, args.server_platform, runtime, before['data']['targets'])
                (directory / 'after.private.json').write_text(json.dumps(after, ensure_ascii=False, indent=2), encoding='utf-8')
                facts['fixture_restored'] = restoration_matches(before, after)
            except Exception as exc:
                facts['restoration_error'] = str(exc)
        facts['passed'] = bool(facts['passed'] and facts['fixture_restored'])
        facts['collection_complete'] = bool(facts['collection_complete'] and facts['fixture_restored'])
        facts['finished_at'] = datetime.now(timezone.utc).isoformat()
        facts['scope'] = ('Three existing GUI/real database reward, stop and frozen configuration cases; '
                          'all billing rows and both target sources, four tables/counters and triggers restored; '
                          'no live client claiming, all-recipient modes or Windows server comparison proven')
        (directory / 'facts.json').write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(facts, ensure_ascii=False, indent=2))
    return 0 if facts['collection_complete'] else 1


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
