"""Run explicitly selected real GM cases with independent database restoration checks."""
import argparse
import configparser
from datetime import datetime, timezone
import hashlib
import io
import ipaddress
import json
import os
from pathlib import Path
import re
import sys
import subprocess

from gm_bubble_regress import inspect as inspect_rewards, restoration_matches as rewards_restored
from gm_data_fixture import fingerprint
from product_checks import gm_selection, run
from runtime_context import runtime_session


TABLES = ('taiwan_cain.charac_info', 'taiwan_cain.charac_view', 'taiwan_cain_2nd.inventory')


def verified_tables(extra_tables=()):
    for table in extra_tables:
        if not re.fullmatch(r'[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*', table):
            raise ValueError('Verification table must be an explicit schema.table identifier')
    return tuple(dict.fromkeys((*TABLES, *extra_tables)))


def preserve_configuration(workspace, directory):
    path = workspace / 'x/dnf-tool/sessions/gm/config/settings.ini'
    original = path.read_bytes()
    backup = directory / 'settings-before.private.ini'
    backup.write_bytes(original)
    digest = hashlib.sha256(original).hexdigest()
    receipt = {'path': str(path), 'backup': str(backup), 'status': 'prepared',
               'before_sha256': digest, 'applied_sha256': digest}
    (directory / 'database-route.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    return receipt


def direct_linux_route(workspace, directory):
    """A localhost WSL proxy rewrites client ports; use the owned server directly."""
    addresses = subprocess.check_output(['wsl.exe', '-d', 'dnf-linux', '-u', 'root', '--', 'hostname', '-I'],
                                        timeout=15).decode('ascii').split()
    address = next(str(value) for value in map(ipaddress.ip_address, addresses)
                   if value.version == 4 and value.is_private and not value.is_loopback)
    path = workspace / 'x/dnf-tool/sessions/gm/config/settings.ini'
    original = path.read_bytes()
    config = configparser.RawConfigParser()
    config.read_string(original.decode('utf-8-sig'))
    config.set('db', 'host', address)
    output = io.StringIO()
    config.write(output)
    applied = output.getvalue().encode('utf-8')
    backup = directory / 'settings-before.private.ini'
    backup.write_bytes(original)
    receipt = {'path': str(path), 'backup': str(backup), 'status': 'prepared',
               'before_sha256': hashlib.sha256(original).hexdigest(),
               'applied_sha256': hashlib.sha256(applied).hexdigest(), 'direct_host': address}
    record = directory / 'database-route.json'
    record.write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    path.write_bytes(applied)
    receipt['status'] = 'applied'
    record.write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    return receipt


def restore_route(receipt, directory):
    path, backup = Path(receipt['path']), Path(receipt['backup'])
    original, current = backup.read_bytes(), path.read_bytes()
    matches = hashlib.sha256(current).hexdigest() == receipt['applied_sha256']
    if not matches:
        try:
            expected, actual = configparser.RawConfigParser(), configparser.RawConfigParser()
            expected.read_string(original.decode('utf-8-sig'))
            if receipt.get('direct_host'):
                expected.set('db', 'host', receipt['direct_host'])
            actual.read_string(current.decode('utf-8-sig'))
            values = lambda cfg: {section: dict(cfg.items(section)) for section in cfg.sections()}
            # GM saves equivalent INI values using its own layout.
            matches = values(expected) == values(actual) and expected.defaults() == actual.defaults()
        except (configparser.Error, UnicodeError):
            matches = False
    if not matches or hashlib.sha256(original).hexdigest() != receipt['before_sha256']:
        raise ValueError('GM configuration or its backup changed; refuse to overwrite it')
    path.write_bytes(original)
    receipt['status'] = 'restored'
    (directory / 'database-route.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    return hashlib.sha256(path.read_bytes()).hexdigest() == receipt['before_sha256']


def restoration_matches(before, after, extra_tables=()):
    if (not isinstance(before, dict) or not isinstance(after, dict) or before != after
            or not rewards_restored(before.get('rewards'), after.get('rewards'))
            or set(before.get('tables', {})) != set(verified_tables(extra_tables)) or not before.get('schema_sha256')):
        return False
    return all(row.get('sha256') and row.get('columns') and isinstance(row.get('count'), int)
               for row in before['tables'].values())


def inspect(workspace, platform, runtime, targets=None, extra_tables=()):
    import pymysql
    rewards = inspect_rewards(workspace, platform, runtime, targets)
    cfg = configparser.RawConfigParser()
    cfg.read(workspace / 'x/dnf-tool/sessions/gm/config/settings.ini', encoding='utf-8-sig')
    connection = pymysql.connect(host=cfg.get('db', 'host'), port=cfg.getint('db', 'port'),
                                 user=cfg.get('db', 'user'), password=cfg.get('db', 'pwd'),
                                 charset='utf8mb4', autocommit=True)
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT @@datadir')
            if str(cursor.fetchone()[0]).replace('\\', '/').rstrip('/') != rewards['data']['datadir']:
                raise ValueError('Independent snapshots target different databases')
            cursor.execute('SELECT COUNT(*) FROM taiwan_login.login_account_3 WHERE login_status<>0')
            if cursor.fetchone()[0]:
                raise ValueError('These database-wide regression checks require all test accounts offline')
            tables = {}
            for table in verified_tables(extra_tables):
                cursor.execute('SELECT * FROM ' + table + ' ORDER BY 1')
                rows = cursor.fetchall()
                tables[table] = {'sha256': fingerprint(rows), 'count': len(rows),
                                 'columns': [column[0] for column in cursor.description]}
            cursor.execute("SELECT TABLE_SCHEMA,TABLE_NAME,ENGINE,TABLE_COLLATION,AUTO_INCREMENT "
                           "FROM information_schema.TABLES WHERE TABLE_SCHEMA IN ('taiwan_cain','taiwan_cain_2nd') "
                           "ORDER BY TABLE_SCHEMA,TABLE_NAME")
            schema = {'tables': cursor.fetchall()}
            cursor.execute("SELECT TABLE_SCHEMA,TABLE_NAME,COLUMN_NAME,ORDINAL_POSITION,COLUMN_TYPE,"
                           "IS_NULLABLE,COLUMN_DEFAULT,CHARACTER_SET_NAME,COLLATION_NAME,EXTRA "
                           "FROM information_schema.COLUMNS WHERE TABLE_SCHEMA IN ('taiwan_cain','taiwan_cain_2nd') "
                           "ORDER BY TABLE_SCHEMA,TABLE_NAME,ORDINAL_POSITION")
            schema['columns'] = cursor.fetchall()
            return {'rewards': rewards, 'tables': tables, 'schema_sha256': fingerprint(schema)}
    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--server-platform', required=True, choices=('windows', 'linux'))
    parser.add_argument('--observation-dir', required=True, type=Path)
    parser.add_argument('--case-prefix', action='append', required=True)
    parser.add_argument('--verify-table', action='append', default=[],
                        help='Also fingerprint every row/column in this schema.table before and after the cases')
    parser.add_argument('--direct-linux-db', action='store_true',
                        help='Temporary direct WSL database route for TCP session ownership observations')
    parser.add_argument('--preserve-config', action='store_true',
                        help='Back up and restore exact INI bytes after cases restore the original values')
    args = parser.parse_args()
    verified_tables(args.verify_table)
    workspace, directory = args.workspace.resolve(), args.observation_dir.resolve()
    if not directory.is_relative_to(workspace / 'x/dnf-tool') or directory.exists():
        parser.error('Use a fresh observation directory under x/dnf-tool')
    if args.direct_linux_db and (args.server_platform != 'linux' or os.name != 'nt'):
        parser.error('A direct WSL database route needs a Windows driver and Linux server')
    expected = gm_selection(workspace / 'src/dnf-gm', args.case_prefix, 'all')
    directory.mkdir(parents=True)
    settings = json.loads((workspace / 'x/dnf-tool/environment.json').read_text(encoding='utf-8-sig'))
    sys.path[:0] = settings.get('python_dependency_paths', [])
    runtime = runtime_session(workspace, args.server_platform)
    facts = {'started_at': datetime.now(timezone.utc).isoformat(), 'runtime': runtime,
             'expected_cases': expected, 'verified_tables': list(verified_tables(args.verify_table)),
             'passed': False, 'collection_complete': False, 'fixture_restored': False}
    before = route = None
    facts['configuration_restored'] = not (args.direct_linux_db or args.preserve_config)
    try:
        if args.direct_linux_db:
            route = direct_linux_route(workspace, directory)
        elif args.preserve_config:
            route = preserve_configuration(workspace, directory)
        before = inspect(workspace, args.server_platform, runtime, extra_tables=args.verify_table)
        (directory / 'before.private.json').write_text(json.dumps(before, ensure_ascii=False, indent=2), encoding='utf-8')
        command = [sys.executable, '-B', str(workspace / 'src/dnf-tool/tools/product_checks.py'), 'gm-regress',
                   '--workspace', str(workspace), '--server-platform', args.server_platform,
                   '--observation-dir', str(directory / 'regress'), '--case-group', 'all', '--collect']
        for prefix in args.case_prefix:
            command += ['--case-prefix', prefix]
        driver = directory / 'driver'
        driver.mkdir()
        facts['command'] = run(command, workspace / 'src/dnf-tool', driver, dict(os.environ, PYTHONIOENCODING='utf-8'))
        report = json.loads((directory / 'regress/facts.json').read_text(encoding='utf-8'))
        facts.update({key: report[key] for key in ('cases', 'counts', 'gm_binary')})
        facts['collection_complete'] = (report['collection_complete'] and set(report['cases']) == set(expected))
        facts['passed'] = bool(report['passed'] and facts['collection_complete'])
    except Exception as exc:
        facts['error'] = str(exc)
    finally:
        if before is not None:
            try:
                after = inspect(workspace, args.server_platform, runtime, before['rewards']['data']['targets'], args.verify_table)
                (directory / 'after.private.json').write_text(json.dumps(after, ensure_ascii=False, indent=2), encoding='utf-8')
                facts['fixture_restored'] = restoration_matches(before, after, args.verify_table)
            except Exception as exc:
                facts['restoration_error'] = str(exc)
        if route is not None:
            try:
                facts['configuration_restored'] = restore_route(route, directory)
                facts['database_route'] = route
            except Exception as exc:
                facts['configuration_restoration_error'] = str(exc)
        facts['fixture_restored'] = bool(facts['fixture_restored'] and facts['configuration_restored'])
        facts['passed'] = bool(facts['passed'] and facts['fixture_restored'])
        facts['collection_complete'] = bool(facts['collection_complete'] and facts['fixture_restored'])
        facts['finished_at'] = datetime.now(timezone.utc).isoformat()
        facts['scope'] = ('Only selected real GUI/database cases. Independent full character/inventory/view and requested extra table hashes, '
                          'billing, four mail/item tables/counters, schema and triggers must match afterwards. '
                          'The existing driver starts a separate GUI per case; its cleanup terminates residual GUI '
                          'processes, so normal exit is proven only by an explicit exit case. '
                          'No online/client effects or cross-platform equivalence inferred.')
        (directory / 'facts.json').write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(facts, ensure_ascii=False, indent=2))
    return 0 if facts['collection_complete'] else 1


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
