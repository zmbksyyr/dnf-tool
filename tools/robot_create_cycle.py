"""Create bounded real Robots, use their Web rows, and restore only proven new data."""
import argparse
import base64
from collections import Counter
import configparser
from datetime import date, datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import sys
import time
import zlib

from browser_cdp import Browser
from gm_data_fixture import encoded, fingerprint
from robot_scheduler_cycle import disk_configuration
from robot_web_session import open_robot_page, operation_result, operation_success, wait
from runtime_context import robot_runtime_session
from owned_assets import is_owned_uid, is_owned_linux_database

def table_by_name(snapshot, name):
    """Snapshot keys come from information_schema; case differs between servers."""
    for key in snapshot["tables"]:
        if key.lower() == name.lower():
            return snapshot["tables"][key]
    raise KeyError(name)



HEARTBEAT = re.compile(r'd_taiwan\.dnf_gm_(?:event_hosts_v1|hosts_v(?:[1-9]|10|11))\Z')
PERIODIC_LOG = re.compile(r'(?:d_technical_report\.p2p_statistics|taiwan_cain\.log_num_occupations|'
                          r'taiwan_cain_log\.(?:log_game_channel|log_gameserver_load_stat|log_response_time_[0-9]{6}))\Z')


def canonical(row):
    return json.dumps(row, ensure_ascii=True, sort_keys=True)


def additions(before, after):
    old = Counter(map(canonical, before))
    new = Counter(map(canonical, after))
    if old - new:
        raise ValueError('Existing data changed; refuse automatic restoration')
    return [json.loads(row) for row, count in (new - old).items() for _ in range(count)]


def decode(value):
    if not isinstance(value, dict):
        return value
    if set(value) == {'bytes'}:
        return base64.b64decode(value['bytes'], validate=True)
    for key, convert in (('datetime', datetime.fromisoformat), ('date', date.fromisoformat), ('Decimal', Decimal)):
        if set(value) == {key}:
            return convert(value[key])
    raise ValueError('Unknown saved SQL scalar')


def table_sql(name):
    parts = name.split('.', 1)
    if len(parts) != 2 or not all(0 < len(part) <= 64 and '\0' not in part for part in parts):
        raise ValueError('Invalid observed table identifier')
    return '.'.join('`' + part.replace('`', '``') + '`' for part in parts)


def snapshot(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT TABLE_SCHEMA,TABLE_NAME,AUTO_INCREMENT,ENGINE,TABLE_COLLATION,DATA_LENGTH "
                    "FROM information_schema.TABLES WHERE TABLE_SCHEMA NOT IN "
                    "('mysql','information_schema','performance_schema','sys') AND TABLE_TYPE='BASE TABLE' "
                    "ORDER BY TABLE_SCHEMA,TABLE_NAME")
        tables = cur.fetchall()
        if sum(row[5] or 0 for row in tables) > 100 * 1024 * 1024:
            raise ValueError('This bounded full-data guard is limited to the small owned acceptance database')
        cur.execute("SELECT TABLE_SCHEMA,TABLE_NAME,COLUMN_NAME,ORDINAL_POSITION,COLUMN_TYPE,IS_NULLABLE,"
                    "COLUMN_DEFAULT,CHARACTER_SET_NAME,COLLATION_NAME,EXTRA FROM information_schema.COLUMNS "
                    "WHERE TABLE_SCHEMA NOT IN ('mysql','information_schema','performance_schema','sys') "
                    "ORDER BY TABLE_SCHEMA,TABLE_NAME,ORDINAL_POSITION")
        schema = fingerprint(cur.fetchall())
        result = {}
        for database, table, counter, engine, collation, _ in tables:
            name = database + '.' + table
            cur.execute('SELECT * FROM ' + table_sql(name))
            rows = sorted(encoded(cur.fetchall()), key=canonical)
            result[name] = {'columns': [col[0] for col in cur.description], 'rows': rows,
                            'sha256': fingerprint(rows), 'counter': counter,
                            'engine': engine, 'collation': collation}
        return {'schema_sha256': schema, 'tables': result}


def allocations(before, after, config, count):
    table = 'd_starsky.robot_create_batch'
    original, current = before['tables'][table], after['tables'][table]
    new = additions(original['rows'], current['rows'])
    if len(new) > 1:
        raise ValueError('An unrelated creation batch appeared; preserve it')
    uids, cids, batches = set(), set(), set()
    for row in new:
        values = dict(zip(current['columns'], row))
        payload = json.loads(values['payload'])
        us, cs = payload.get('uids', []), payload.get('cids', [])
        if (len(us) != count or len(cs) != count or len(set(us)) != count or len(set(cs)) != count
                or not all(type(uid) is int and config['robot_uid_start'] <= uid <= config['robot_uid_end'] for uid in us)
                or not all(type(cid) is int and cid > 0 for cid in cs)
                or values['state'] not in ('complete', 'rolled_back')):
            raise ValueError('Creation has not reached a verified terminal batch; do not repeat or clean it')
        uids.update(us)
        cids.update(cs)
        batches.add(values['batch_id'])
    old_characters = before['tables']['taiwan_cain.charac_info']
    old_cids = {row[old_characters['columns'].index('charac_no')] for row in old_characters['rows']}
    old_accounts = before['tables']['d_taiwan.accounts']
    old_uids = {row[old_accounts['columns'].index('UID')] for row in old_accounts['rows']}
    if uids & old_uids or cids & old_cids:
        raise ValueError('Creation allocation overlaps original data')
    return uids, cids, batches


def channel_clock_matches(original, current):
    columns = original['columns']
    cid, clock = columns.index('gc_no'), columns.index('gc_up_time')
    def stable(rows):
        result = []
        for row in rows:
            values = list(row)
            if values[cid] == 3011:
                values[clock] = None
            result.append(values)
        return sorted(result, key=canonical)
    if stable(original['rows']) != stable(current['rows']):
        return False
    old = [row[clock] for row in original['rows'] if row[cid] == 3011]
    new = [row[clock] for row in current['rows'] if row[cid] == 3011]
    return len(old) == len(new) == 1 and decode(new[0]) >= decode(old[0])


def restoration_plan(before, after, uids, cids, batches, guard):
    if before['schema_sha256'] != after['schema_sha256'] or set(before['tables']) != set(after['tables']):
        raise ValueError('Database structure changed; inspect it before restoration')
    plan = []
    for name, original in before['tables'].items():
        current = after['tables'][name]
        if any(original[key] != current[key] for key in ('columns', 'engine', 'collation')):
            raise ValueError('Table definition changed: ' + name)
        if HEARTBEAT.fullmatch(name):
            continue
        if PERIODIC_LOG.fullmatch(name):
            additions(original['rows'], current['rows'])  # Preserve append-only original-ELF telemetry.
            continue
        if name == 'taiwan_cain.game_channel':
            if not channel_clock_matches(original, current):
                raise ValueError('Channel identity or non-clock state changed')
            continue
        for row in additions(original['rows'], current['rows']):
            values = {key.lower(): value for key, value in zip(current['columns'], row)}
            if name == 'd_starsky.robot_create_batch':
                owned = values.get('batch_id') in batches
            elif (name == 'd_taiwan.accounts' and values.get('uid') == guard
                    and values.get('accountname') == 'robotguard' + str(guard)):
                owned = all(values.get(key) == 1 for key in ('seal_ip', 'seal_mac', 'seal_accountname'))
            else:
                owned = any(str(values.get(key)) in {str(uid) for uid in uids}
                            for key in ('uid', 'm_id', 'account', 'accountname', 'user_id'))
                owned = owned or any(values.get(key) in cids for key in
                                     ('charac_no', 'cid', 'receive_charac_no', 'send_charac_no'))
            if not owned:
                raise ValueError('Unattributed new row in ' + name + '; preserve it')
            plan.append((name, current['columns'], row))
    return plan


def restored(before, after):
    if before['schema_sha256'] != after['schema_sha256'] or set(before['tables']) != set(after['tables']):
        return False
    for name, original in before['tables'].items():
        current = after['tables'][name]
        keys = ('columns', 'counter', 'engine', 'collation')
        if PERIODIC_LOG.fullmatch(name):
            try:
                additions(original['rows'], current['rows'])
            except ValueError:
                return False
            if original['counter'] is not None and (current['counter'] is None or current['counter'] < original['counter']):
                return False
            keys = ('columns', 'engine', 'collation')
        elif name == 'taiwan_cain.game_channel':
            if not channel_clock_matches(original, current):
                return False
        elif not HEARTBEAT.fullmatch(name):
            keys += ('sha256',)
        if any(original[key] != current[key] for key in keys):
            return False
    return True


def restore(conn, before, after, uids, cids, batches, guard):
    plan = restoration_plan(before, after, uids, cids, batches, guard)
    # Validate every deletion before the first write. No original rows are overwritten.
    with conn.cursor() as cur:
        for name, columns, row in plan:
            predicate = ' AND '.join('`' + col.replace('`', '``') + '` <=> %s' for col in columns)
            cur.execute('DELETE FROM ' + table_sql(name) + ' WHERE ' + predicate, tuple(map(decode, row)))
            if cur.rowcount < 1:
                raise ValueError('Saved new row changed before deletion: ' + name)
        for name, original in before['tables'].items():
            actual = after['tables'][name]['counter']
            if not PERIODIC_LOG.fullmatch(name) and original['counter'] is not None and actual != original['counter']:
                cur.execute('ALTER TABLE ' + table_sql(name) + ' AUTO_INCREMENT=%s', (original['counter'],))
    return len(plan)


def blob_payload(value):
    if len(value) < 6:
        raise ValueError('Missing initialized resource blob')
    expected = struct.unpack_from('<I', value)[0]
    if not 0 < expected <= 1024 * 1024:
        raise ValueError('Resource blob is outside the bounded profile')
    stream = zlib.decompressobj()
    raw = stream.decompress(value[4:], expected + 1)
    if len(raw) != expected or not stream.eof or stream.unused_data or stream.unconsumed_tail:
        raise ValueError('Invalid initialized resource blob')
    return raw


def eligible_equipment_by_slot(catalog, config, level, job, skills):
    learned = {skill for skill, rank in zip(skills[::2], skills[1::2]) if rank}
    slots = {slot: set() for slot in config['equip_slots'] or range(1, 13)}
    minimum, maximum = config['equip_rarity_min'], config['equip_rarity_max']
    for item in catalog:
        slot, item_id = item['item_type'], item['id']
        if slot not in slots or item_id <= 0 or item['level'] > level:
            continue
        if item.get('expire') or item.get('client_incompatible') or item.get('character_item_check'):
            continue
        jobs = item.get('use_job') or ()
        required_skill = item.get('required_skill', 0)
        if jobs and job not in jobs and 100 not in jobs:
            continue
        if required_skill and required_skill not in learned:
            continue
        if maximum > 0 and not minimum <= item.get('rarity', 0) <= maximum:
            continue
        slots[slot].add(item_id)
    return slots


def action_state_matches(rows, uids, db_online, online):
    targets = uids if online else set()
    robots = rows.get('robots', [])
    return (bool(uids) and uids.issubset({row['uid'] for row in robots})
            and {row['uid'] for row in robots if row.get('online')} == targets
            and {row['uid'] for row in robots if row.get('actor_attached')} == targets
            and db_online == targets and rows.get('running') == len(targets))


def purge_success(operation, target, mode='uid'):
    return (operation.get('type') == 'dangerous_delete' and operation.get('scope') == f'{mode}={target}'
            and operation.get('state') == 'done' and not operation.get('error')
            and bool(operation.get('finished_at'))
            and operation.get('summary') == 'accounts=1 characters=1 registry=1 deleted=true')


def purge_one(browser, mode, target):
    """Operate the real dialog for a single explicitly selected identity."""
    if mode not in ('uid', 'cid') or not isinstance(target, int) or target <= 0:
        raise ValueError('Expected one verified UID or CID')
    previous = max((row['id'] for row in browser.evaluate("api('operationStatus').then(resultOf)")), default=0)
    browser.evaluate("document.getElementById('dangerousDeleteButton').click();document.getElementById('dangerousUnlockCode').value='123';document.querySelector('#modalFoot button.danger').click();true")
    wait(browser, "!busy&&!!document.getElementById('dangerousDeleteUID')")
    browser.evaluate(f"document.querySelector('input[name=dangerousDeleteMode][value={mode}]').click();"
                     f"document.getElementById('dangerousDelete{mode.upper()}').value={target};"
                     "document.querySelector('#modalFoot button.danger').click();true")
    deadline = time.monotonic() + 45
    while True:
        operations = browser.evaluate("api('operationStatus').then(resultOf)")
        operation = operation_result(operations, 'dangerous_delete', previous)
        if operation.get('state') in ('done', 'failed'):
            if operation.get('scope') != f'{mode}={target}':
                raise ValueError('Purge receipt belongs to another target')
            return operation
        if time.monotonic() >= deadline:
            raise TimeoutError(f'The exact {mode.upper()} purge has no terminal receipt; inspect the same operation')
        time.sleep(.2)


def recover(workspace, directory, source, runtime, conn):
    """Finish only a saved fixture; preserve the original failed acceptance result."""
    saved = json.loads((source / 'facts.json').read_text(encoding='utf-8'))
    before = json.loads((source / 'before.private.json').read_text(encoding='utf-8'))
    config = saved['config']
    facts = {'started_at': datetime.now(timezone.utc).isoformat(), 'source': str(source),
             'original_passed': saved['passed'], 'before_sha256': fingerprint(before),
             'recovery_passed': False}
    browser = None
    try:
        if (saved['runtime']['game_pid'] != runtime['game_pid']
                or saved['runtime']['robot']['sha256'] != runtime['robot']['sha256']
                or saved['runtime']['robot']['main_pid'] != runtime['robot']['main_pid']):
            raise ValueError('Saved fixture belongs to a different runtime; inspect it first')
        browser = Browser(workspace / 'x/dnf-tool/browser-profile')
        open_robot_page(browser, runtime['web_url'])
        current_auto = browser.evaluate("api('autoStatus').then(resultOf)")
        if any(current_auto.get(key) for key in ('enabled', 'actors', 'leased', 'running', 'connecting', 'recycling')):
            raise ValueError('The original sessions must finish draining before restoration')
        with conn.cursor() as cur:
            cur.execute('SELECT COUNT(*) FROM taiwan_login.login_account_3 WHERE login_status<>0')
            if cur.fetchone()[0]:
                raise ValueError('An actual online account remains; preserve its data')
        current = snapshot(conn)
        (directory / 'before-recovery.private.json').write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding='utf-8')
        uids, cids, batches = allocations(before, current, config, saved['count'])
        restoration_plan(before, current, uids, cids, batches, config['robot_uid_guard'])
        facts['uids'], facts['cids'] = sorted(uids), sorted(cids)
        state = browser.evaluate("api('robotsStatus',{count:1000}).then(resultOf)")
        known = {row['uid']: row['cid'] for row in state.get('robots', [])}
        cid_purge = saved.get('cid_purge')
        if cid_purge and (cid_purge['uid'] not in uids or cid_purge['cid'] not in cids
                          or not any(row['uid'] == cid_purge['uid'] and row['cid'] == cid_purge['cid']
                                     for row in saved['create_response']['result']['robots'])):
            raise ValueError('Saved CID purge does not belong to this creation batch')
        for uid in sorted(uids):
            if uid not in known:
                operations = browser.evaluate("api('operationStatus').then(resultOf)")
                previous = [row for row in operations if purge_success(row, uid)]
                if cid_purge and uid == cid_purge['uid']:
                    previous.extend(row for row in operations if purge_success(row, cid_purge['cid'], 'cid'))
                if len(previous) != 1:
                    raise ValueError('Missing fixture has no unique prior successful purge receipt')
                facts.setdefault('previously_completed_purge', []).append({'uid': uid, 'operation': previous[0]})
                continue
            if known[uid] not in cids:
                raise ValueError('Saved UID now points at another character')
            operation = purge_one(browser, 'uid', uid)
            facts.setdefault('purge', []).append({'uid': uid, 'operation': operation})
            if not purge_success(operation, uid):
                raise ValueError('Saved fixture purge did not succeed')
        current = snapshot(conn)
        (directory / 'after-purge.private.json').write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding='utf-8')
        facts['restored_new_rows'] = restore(conn, before, current, uids, cids, batches, config['robot_uid_guard'])
        after = snapshot(conn)
        (directory / 'restored.private.json').write_text(json.dumps(after, ensure_ascii=False, indent=2), encoding='utf-8')
        facts['fixture_restored'] = restored(before, after)
        facts['disk_after'] = disk_configuration(runtime, directory / 'config-after.private.ini')
        facts['configuration_preserved'] = facts['disk_after'] == saved['disk_before']
        facts['recovery_passed'] = facts['fixture_restored'] and facts['configuration_preserved']
    except Exception as error:
        facts['error'] = str(error)
    finally:
        if browser is not None:
            browser.close()
        conn.close()
        facts['finished_at'] = datetime.now(timezone.utc).isoformat()
        (directory / 'recovery.json').write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(facts, ensure_ascii=False, indent=2))
    return 0 if facts['recovery_passed'] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--observation-dir', required=True, type=Path)
    parser.add_argument('--count', type=int, default=2)
    parser.add_argument('--check-cid-purge', action='store_true', help='Verify CID mode on one newly created role before UID cleanup')
    parser.add_argument('--restore-from', type=Path, help='Recover only this saved fixture into a new receipt; never overwrite its failed result')
    args = parser.parse_args()
    workspace, directory = args.workspace.resolve(), args.observation_dir.resolve()
    if not directory.is_relative_to(workspace / 'x/dnf-tool') or directory.exists() or not 1 <= args.count <= 5:
        parser.error('Use a fresh owned directory and 1..5 new Robots')
    if args.check_cid_purge and (args.restore_from is not None or args.count < 2):
        parser.error('CID purge needs at least two newly created roles to include a control')
    if args.restore_from is not None and not args.restore_from.resolve().is_relative_to(workspace / 'x/dnf-tool'):
        parser.error('The recovery source must be owned acceptance evidence')
    directory.mkdir(parents=True)
    settings = json.loads((workspace / 'x/dnf-tool/environment.json').read_text(encoding='utf-8-sig'))
    sys.path[:0] = settings.get('python_dependency_paths', [])
    import pymysql
    runtime = robot_runtime_session(workspace, 'linux')
    cfg = configparser.RawConfigParser()
    cfg.read(workspace / 'x/dnf-tool/sessions/gm/config/settings.ini', encoding='utf-8-sig')
    conn = pymysql.connect(host=cfg.get('db', 'host'), port=cfg.getint('db', 'port'),
                           user=cfg.get('db', 'user'), password=cfg.get('db', 'pwd'), charset='utf8mb4', autocommit=True)
    if args.restore_from is not None:
        return recover(workspace, directory, args.restore_from.resolve(), runtime, conn)
    facts = {'started_at': datetime.now(timezone.utc).isoformat(), 'runtime': runtime, 'count': args.count,
             'checks': {}, 'passed': False, 'fixture_restored': False, 'creation_submitted': False}
    browser = None
    before = config = None
    uids, cids, batches = set(), set(), set()

    def save():
        (directory / 'facts.json').write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding='utf-8')

    def database(label):
        result = snapshot(conn)
        (directory / (label + '.private.json')).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        return result

    def check(label, value):
        facts['checks'][label] = bool(value)
        save()
        if not value:
            raise ValueError('Acceptance failed: ' + label)

    def auto():
        return browser.evaluate("api('autoStatus').then(resultOf)")

    def state():
        return browser.evaluate("api('robotsStatus',{count:1000}).then(resultOf)")

    def operation_ids():
        return max((row['id'] for row in browser.evaluate("api('operationStatus').then(resultOf)")), default=0)

    def selected_action(command, label, online):
        previous = operation_ids()
        browser.evaluate("refreshRobots().then(()=>true)")
        selector = '[onclick="' + ('openOnlineDialog()' if online else "runAction('robotsLogoutAsync')") + '"]'
        browser.evaluate("toggleAll(false);" + json.dumps(sorted(uids)) + ".forEach(uid=>{const row=[...document.querySelectorAll('#tbl tbody tr')].find(r=>r.children[1].textContent===String(uid));if(!row)throw new Error('Created Web row missing');row.querySelector('input').click()});document.querySelector(" + json.dumps(selector) + ").click();true")
        started = time.monotonic()
        deadline = time.monotonic() + 90
        samples = []
        while True:
            rows = state()
            operations = browser.evaluate("api('operationStatus').then(resultOf)")
            operation = operation_result(operations, command, previous)
            actual = {row['uid'] for row in rows.get('robots', []) if row.get('online')}
            attached = {row['uid'] for row in rows.get('robots', []) if row.get('actor_attached')}
            with conn.cursor() as cur:
                cur.execute('SELECT m_id FROM taiwan_login.login_account_3 WHERE login_status<>0')
                db_online = {row[0] for row in cur.fetchall()}
            consistent = action_state_matches(rows, uids, db_online, online)
            samples.append({'seconds': round(time.monotonic() - started, 3), 'operation_state': operation.get('state'),
                            'web_online': sorted(actual), 'db_online': sorted(db_online), 'attached': sorted(attached)})
            facts[label] = {'status': rows, 'operation': operation, 'samples': samples}
            save()
            if operation.get('state') == 'failed' or (operation.get('state') == 'done' and consistent):
                break
            if time.monotonic() >= deadline:
                raise TimeoutError('Submitted ' + label + ' has not reached matching command/Web/database/actor state; inspect the same operation')
            time.sleep(.3)
        check(label + '_confirmed', operation_success(operation, args.count))
        check(label + '_web_and_database_targets', consistent)

    try:
        with conn.cursor() as cur:
            cur.execute('SELECT @@datadir')
            if not is_owned_linux_database(cur.fetchone()[0]):
                raise ValueError('Expected the isolated Linux database')
            cur.execute('SELECT COUNT(*) FROM taiwan_login.login_account_3 WHERE login_status<>0')
            if cur.fetchone()[0]:
                raise ValueError('Preserve existing online accounts; this batch requires zero sessions')
            cur.execute("SELECT COUNT(*) FROM d_starsky.robot_create_batch WHERE state='running'")
            if cur.fetchone()[0]:
                raise ValueError('Preserve and inspect the existing creation operation')
        browser = Browser(workspace / 'x/dnf-tool/browser-profile')
        open_robot_page(browser, runtime['web_url'])
        browser.evaluate("byId('autoRefreshInterval').value='off';toggleAutoRefresh();true")
        initial = auto()
        if initial.get('enabled') or initial.get('actors') or initial.get('running'):
            raise ValueError('Manual mode and zero actors are required')
        config = browser.evaluate("api('robotConfigGet').then(resultOf).then(x=>x.config)")
        facts['config'] = config
        catalog_path = Path('//wsl$/dnf-linux' + runtime['robot']['config']) / 'pvf/equipment_catalog.json'
        catalog_bytes = catalog_path.read_bytes()
        equipment_catalog = json.loads(catalog_bytes)
        check('equipment_catalog_loaded', isinstance(equipment_catalog, list) and bool(equipment_catalog))
        facts['equipment_catalog_sha256'] = sha256(catalog_bytes).hexdigest()
        facts['disk_before'] = disk_configuration(runtime, directory / 'config-before.private.ini')
        facts['roster_before'] = state()
        before = database('before')
        facts['creation_submitted'] = True
        save()
        facts['create_response'] = browser.evaluate("fetch('/api/call',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({command:'createRobots',payload:{count:" + str(args.count) + "}})}).then(r=>r.json())")
        created = database('created')
        uids, cids, batches = allocations(before, created, config, args.count)
        facts['uids'], facts['cids'], facts['batch_ids'] = sorted(uids), sorted(cids), sorted(batches)
        response = facts['create_response']
        robots = response.get('result', {}).get('robots', [])
        check('create_terminal_success', response.get('ok') is True and response.get('result', {}).get('ok') is True
              and len(robots) == args.count and {row['uid'] for row in robots} == uids
              and {row['cid'] for row in robots} == cids)
        restoration_plan(before, created, uids, cids, batches, config['robot_uid_guard'])
        facts['resources'] = []
        with conn.cursor() as cur:
            for robot in robots:
                uid, cid = robot['uid'], robot['cid']
                cur.execute('SELECT m_id,charac_name,lev,job,grow_type FROM taiwan_cain.charac_info WHERE charac_no=%s', (cid,))
                mid, name, level, job, grow = cur.fetchone()
                cur.execute('SELECT money,coin,inventory_capacity,inventory,equipslot FROM taiwan_cain_2nd.inventory WHERE charac_no=%s', (cid,))
                money, coin, capacity, inventory, equipment = cur.fetchone()
                inventory_raw, equipment_raw = blob_payload(inventory), blob_payload(equipment)
                cur.execute('SELECT skill_slot,skill_slot_2nd FROM taiwan_cain_2nd.skill WHERE charac_no=%s', (cid,))
                skills = [blob_payload(blob) for blob in cur.fetchone()]
                cur.execute('SELECT charac_count,info FROM taiwan_cain.charac_view WHERE m_id=%s', (uid,))
                view_count, view_blob = cur.fetchone()
                view = blob_payload(view_blob)
                gear = [struct.unpack_from('<I', equipment_raw, slot * 61 + 2)[0] for slot in range(12)]
                eligible = eligible_equipment_by_slot(equipment_catalog, config, level, job, skills[0])
                facts['resources'].append({'uid': uid, 'cid': cid, 'level': level, 'job': job, 'grow': grow,
                    'money': money, 'coin': coin, 'capacity': capacity, 'inventory_bytes': len(inventory_raw),
                    'equipment_ids': gear, 'eligible_equipment_by_slot': {slot: len(ids) for slot, ids in eligible.items()},
                    'skill_bytes': list(map(len, skills)), 'view_count': view_count})
                check('resources_' + str(uid), mid == uid and config['level_min'] <= level <= config['level_max']
                      and job in config['jobs'] and grow in config['grow_types'] and bool(name)
                      and (money, coin, capacity) == (config['default_money'], config['default_coin'], config['inventory_capacity'])
                      and len(inventory_raw) == 249 * 61 and len(equipment_raw) == 12 * 61
                      and all(gear[slot - 1] in (ids or {0}) for slot, ids in eligible.items())
                      and all(any(raw) for raw in skills) and view_count == 1 and len(view) % 148 == 0
                      and [struct.unpack_from('<I', view, offset)[0] for offset in range(0, len(view), 148)
                           if struct.unpack_from('<I', view, offset)[0]] == [cid])
        browser.evaluate("refreshAll().then(()=>true)")
        rows = state()
        check('created_web_rows', {row['uid'] for row in rows.get('robots', [])} ==
              {row['uid'] for row in facts['roster_before'].get('robots', [])} | uids)
        selected_action('robotsOnlineAsync', 'online', True)
        browser.evaluate("refreshAll().then(()=>true)")
        try:
            frame = browser.call('Page.captureScreenshot', {'format': 'png'})
            (directory / 'created-online-web.png').write_bytes(base64.b64decode(frame['data']))
        except Exception as error:
            facts['optional_screenshot_error'] = str(error)
        selected_action('robotsLogoutAsync', 'logout', False)
        uid_targets = set(uids)
        if args.check_cid_purge:
            target = min(robots, key=lambda row: row['uid'])
            uid, cid = target['uid'], target['cid']
            before_cid = database('before-cid-purge')
            facts['cid_purge'] = {'uid': uid, 'cid': cid}
            save()
            operation = purge_one(browser, 'cid', cid)
            facts['cid_purge']['operation'] = operation
            check('cid_purge_confirmed', purge_success(operation, cid, 'cid'))
            after_cid = database('after-cid-purge')
            accounts = 'd_taiwan.accounts'
            check('cid_purge_kept_accounts', after_cid['tables'][accounts] == before_cid['tables'][accounts])
            for table, column, value in (('taiwan_cain.charac_info', 'charac_no', cid),
                                         ('d_starsky.dummylist', 'UID', uid),
                                         ('d_starsky.robot_registry', 'uid', uid)):
                initial = table_by_name(before_cid, table)
                index = initial['columns'].index(column)
                expected = [row for row in initial['rows'] if str(row[index]) != str(value)]
                check('cid_purge_scope_' + table, len(expected) + 1 == len(initial['rows'])
                      and table_by_name(after_cid, table)['rows'] == expected)
            uid_targets.remove(uid)
        for uid in sorted(uid_targets):
            operation = purge_one(browser, 'uid', uid)
            facts.setdefault('purge', []).append({'uid': uid, 'operation': operation})
            check('purge_' + str(uid), purge_success(operation, uid))
        check('exact_uid_purges', len(facts.get('purge', [])) == len(uid_targets))
        browser.evaluate("refreshAll().then(()=>true)")
        after_purge = database('after-purge')
        for name, keys in (('d_taiwan.accounts', ('UID', uid_targets)), ('taiwan_cain.charac_info', ('charac_no', cids)),
                           ('d_starsky.dummylist', ('UID', uids)), ('d_starsky.robot_registry', ('uid', uids))):
            table = table_by_name(after_purge, name)
            index = table['columns'].index(keys[0])
            check('purge_absent_' + name, not any(str(row[index]) in set(map(str, keys[1])) for row in table['rows']))
        facts['roster_after_purge'] = state()
        check('original_roster_preserved', {(row['uid'], row['cid']) for row in facts['roster_after_purge'].get('robots', [])} ==
              {(row['uid'], row['cid']) for row in facts['roster_before'].get('robots', [])})
    except Exception as error:
        facts['error'] = str(error)
    finally:
        try:
            if before is not None and facts['creation_submitted']:
                current_auto = auto()
                if current_auto.get('enabled') or current_auto.get('actors') or current_auto.get('running'):
                    raise ValueError('Created sessions still exist; drain them before restoring saved data')
                with conn.cursor() as cur:
                    cur.execute('SELECT COUNT(*) FROM taiwan_login.login_account_3 WHERE login_status<>0')
                    if cur.fetchone()[0]:
                        raise ValueError('An actual online account remains; preserve its data')
                current = database('before-restore')
                uids, cids, batches = allocations(before, current, config, args.count)
                facts['uids'], facts['cids'], facts['batch_ids'] = sorted(uids), sorted(cids), sorted(batches)
                facts['restored_new_rows'] = restore(conn, before, current, uids, cids, batches, config['robot_uid_guard'])
                final = database('restored')
                facts['fixture_restored'] = restored(before, final)
                facts['disk_after'] = disk_configuration(runtime, directory / 'config-after.private.ini')
                facts['checks']['configuration_preserved'] = facts['disk_before'] == facts['disk_after']
                facts['checks']['original_business_data_and_counters_restored'] = facts['fixture_restored']
        except Exception as error:
            facts['restoration_error'] = str(error)
        if browser is not None:
            facts['browser_exceptions'] = browser.exceptions
            facts['checks']['no_browser_exceptions'] = not browser.exceptions
            browser.close()
        conn.close()
        facts['passed'] = bool(facts['checks']) and all(facts['checks'].values()) and facts['fixture_restored'] and not facts.get('error') and not facts.get('restoration_error')
        purge_scope = 'exact UID and CID deletion' if args.check_cid_purge else 'exact UID deletion'
        facts['scope'] = ('Bounded create command via existing Web API, initialized resources and Web-selected online/logout, '
                          f'Purge unlock and {purge_scope}. All application tables/counters and column definitions guarded; '
                          'documented GM heartbeats and channel 3011 clock continue; original-ELF periodic telemetry stays append-only. '
                          'Does not prove all jobs/maps/pet variants, '
                          'client visuals, interrupted creation, full Cleanup/Purge modes or Windows equivalence.')
        facts['finished_at'] = datetime.now(timezone.utc).isoformat()
        save()
    print(json.dumps({key: facts.get(key) for key in
          ('passed', 'checks', 'fixture_restored', 'uids', 'cids', 'error', 'restoration_error')},
          ensure_ascii=False, indent=2))
    return 0 if facts['passed'] else 1


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
