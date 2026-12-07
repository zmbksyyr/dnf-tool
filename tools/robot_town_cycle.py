"""Exercise selected Robot town movement and shouts beside an owned real client."""
import argparse
import configparser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import time

from browser_cdp import Browser
from gm_data_fixture import encoded, fingerprint
from robot_create_cycle import snapshot, canonical, HEARTBEAT, PERIODIC_LOG, additions, channel_clock_matches
from robot_scheduler_cycle import disk_configuration
from robot_web_session import open_robot_page, operation_result, operation_success, wait
from runtime_context import robot_runtime_session
from owned_assets import owned_uid_range, is_owned_uid, is_owned_linux_database

DUMMY_REQUIRED = ('UID', 'CID', 'function_type', 'curvill', 'curarea', 'curx', 'cury')
DUMMY_POSITION = ('curvill', 'curarea', 'curx', 'cury')


def valid_town_targets(uids, supplied_count, player_uid):
    return (len(uids) == supplied_count and 1 <= len(uids) <= 5
            and all(is_owned_uid(uid) for uid in uids) and player_uid not in uids)


def dummylist_layout(columns):
    """Map required fields while retaining every actual column for restoration guards."""
    names = tuple(columns)
    lowered = [str(name).lower() for name in names]
    if len(set(lowered)) != len(lowered):
        raise ValueError('Dummylist has ambiguous case-insensitive column names')
    indices = {name: lowered.index(name.lower()) for name in DUMMY_REQUIRED
               if name.lower() in lowered}
    missing = [name for name in DUMMY_REQUIRED if name not in indices]
    if missing:
        raise ValueError('Dummylist is missing required columns: ' + ','.join(missing))
    return names, indices


def dummylist_columns(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT COLUMN_NAME FROM information_schema.COLUMNS "
                    "WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s ORDER BY ORDINAL_POSITION",
                    ('d_starsky', 'Dummylist'))
        columns = [row[0] for row in cur.fetchall()]
    return dummylist_layout(columns)[0]


def dummylist_projection(columns):
    names, _ = dummylist_layout(columns)
    return ','.join('`' + name.replace('`', '``') + '`' for name in names)


def candidate_position_restore_plan(columns, original, current):
    """Reject any non-position change before returning guarded coordinate updates."""
    names, indices = dummylist_layout(columns)
    uid_index = indices['UID']
    position_indices = [indices[name] for name in DUMMY_POSITION]
    stable_indices = [index for index in range(len(names)) if index not in position_indices]

    def keyed(rows):
        result = {}
        for row in rows:
            if len(row) != len(names) or row[uid_index] in result:
                raise ValueError('Dummylist candidate identity or column count changed')
            result[row[uid_index]] = tuple(row)
        return result

    old, now = keyed(original), keyed(current)
    if not old or set(old) != set(now):
        raise ValueError('Dummylist candidate identity changed')
    plan = []
    for uid in old:
        before, after = old[uid], now[uid]
        if tuple(before[index] for index in stable_indices) != tuple(after[index] for index in stable_indices):
            raise ValueError('Non-position candidate data changed; preserve it')
        old_position = tuple(before[index] for index in position_indices)
        new_position = tuple(after[index] for index in position_indices)
        if old_position != new_position:
            plan.append((*old_position, uid, *new_position))
    return plan



def town_action_success(response, uids):
    envelope = response.get('result', {})
    result = envelope.get('result', {})
    robots = result.get('robots', [])
    return (response.get('ok') is True and envelope.get('ok') is True
            and all(result.get(key) == value for key, value in
                    {'requested': len(uids), 'accepted': len(uids), 'confirmed': len(uids), 'failed': 0}.items())
            and len(robots) == len(uids) and {row.get('uid') for row in robots} == set(uids)
            and all(row.get('ok') is True for row in robots))


def character_location_plan(original, current, applied_village):
    """Restore only this town fixture, preserving login-time/resource fields."""
    old = {row[0]: tuple(row[1:]) for row in original}
    now = {row[0]: tuple(row[1:]) for row in current}
    if not old or len(old) != len(original) or len(now) != len(current) or set(now) != set(old):
        raise ValueError('Character location identity changed')
    plan = []
    for cid, destination in old.items():
        if len(destination) != 2 or len(now[cid]) != 2:
            raise ValueError('Incomplete character location')
        if any(value not in (previous, applied_village) for value, previous in zip(now[cid], destination)):
            raise ValueError('Character moved outside this fixture; preserve it')
        if now[cid] != destination:
            plan.append((*destination, cid, *now[cid]))
    return plan


def restore_character_locations(conn, original, applied_village):
    cids = sorted(row[0] for row in original)
    holders = ','.join(['%s'] * len(cids))
    with conn.cursor() as cur:
        cur.execute('SELECT * FROM taiwan_cain.charac_stat WHERE charac_no IN (' + holders + ') ORDER BY charac_no', cids)
        before = cur.fetchall()
        columns = [column[0] for column in cur.description]
        indices = [columns.index(key) for key in ('charac_no', 'village', 'village_prev')]
        current = [tuple(row[index] for index in indices) for row in before]
        for update in character_location_plan(original, current, applied_village):
            cur.execute('UPDATE taiwan_cain.charac_stat SET village=%s,village_prev=%s '
                        'WHERE charac_no=%s AND village=%s AND village_prev=%s', update)
            if cur.rowcount != 1:
                raise ValueError('Character location changed during restoration')
        cur.execute('SELECT * FROM taiwan_cain.charac_stat WHERE charac_no IN (' + holders + ') ORDER BY charac_no', cids)
        after = cur.fetchall()
    if [tuple(row[index] for index in indices) for row in after] != sorted(map(tuple, original)):
        raise ValueError('Character locations were not restored')
    stable = [i for i in range(len(columns)) if i not in indices[1:]]
    if [[row[i] for i in stable] for row in before] != [[row[i] for i in stable] for row in after]:
        raise ValueError('Restoration changed non-location character fields')
    return True


def town_data_unchanged(before, after, uids, cids):
    """Keep all business fields, allowing only observed login/telemetry metadata."""
    if before['schema_sha256'] != after['schema_sha256'] or set(before['tables']) != set(after['tables']):
        return False
    metadata = {
        'd_taiwan.member_join_info': ('m_id', uids, {'login_time'}),
        'taiwan_cain.charac_stat': ('charac_no', cids, {'last_play_time', 'total_play_time'}),
        'taiwan_cain.event_dungeon_clear': ('charac_no', cids, {'update_time'}),
        'taiwan_game_event.event_1306_account_reward': ('charac_no', cids, {'occ_date'}),
        'taiwan_login.login_account_3': ('m_id', uids, {'last_login_date'}),
        'taiwan_login.member_login': ('m_id', uids, {'login_time','expire_time','last_play_time'}),
        'taiwan_login.member_play_info': ('m_id', uids, {'play_time','play_count','last_play_time','ting_count'}),
        'taiwan_cain_log.dnf_hack_log': ('charac_no', cids, {'last_time','cnt','occ_date'}),
    }
    for name, old in before['tables'].items():
        new = after['tables'][name]
        if any(old[key] != new[key] for key in ('columns','engine','collation')):
            return False
        if HEARTBEAT.fullmatch(name):
            continue
        if PERIODIC_LOG.fullmatch(name):
            try:
                additions(old['rows'],new['rows'])
            except ValueError:
                return False
            continue
        if old['counter'] != new['counter']:
            return False
        if name == 'taiwan_cain.game_channel':
            if not channel_clock_matches(old,new):
                return False
        elif name in metadata:
            identity, targets, fields = metadata[name]
            identity_index = old['columns'].index(identity)
            fields = {old['columns'].index(field) for field in fields}
            def stable(rows):
                return sorted((canonical([None if i in fields and row[identity_index] in targets else value
                                          for i,value in enumerate(row)]) for row in rows))
            if stable(old['rows']) != stable(new['rows']):
                return False
        elif old['sha256'] != new['sha256']:
            return False
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--observation-dir', required=True, type=Path)
    parser.add_argument('--uid', required=True, action='append', type=int)
    parser.add_argument('--player-uid', required=True, type=int)
    parser.add_argument('--player-cid', required=True, type=int)
    args = parser.parse_args()
    workspace, directory = args.workspace.resolve(), args.observation_dir.resolve()
    uids = set(args.uid)
    if not valid_town_targets(uids, len(args.uid), args.player_uid):
        parser.error('Use one to five distinct Robot UIDs, excluding the real client')
    if not directory.is_relative_to(workspace / 'x/dnf-tool') or directory.exists():
        parser.error('Use a fresh observation directory under x/dnf-tool')
    runtime = robot_runtime_session(workspace, 'linux')
    settings = json.loads((workspace / 'x/dnf-tool/environment.json').read_text(encoding='utf-8-sig'))
    sys.path[:0] = settings.get('python_dependency_paths', [])
    import pymysql
    cfg = configparser.RawConfigParser()
    cfg.read(workspace / 'x/dnf-tool/sessions/gm/config/settings.ini', encoding='utf-8-sig')
    conn = pymysql.connect(host=cfg.get('db','host'), port=cfg.getint('db','port'), user=cfg.get('db','user'),
                           password=cfg.get('db','pwd'), charset='utf8mb4', autocommit=True)
    dummy_columns = dummylist_columns(conn)
    dummy_projection = dummylist_projection(dummy_columns)
    _, dummy_index = dummylist_layout(dummy_columns)
    directory.mkdir(parents=True)
    facts = {'started_at': datetime.now(timezone.utc).isoformat(), 'runtime': runtime,
             'uids': sorted(uids), 'player_uid': args.player_uid, 'player_cid': args.player_cid,
             'checks': {}, 'fixture_restored': False, 'passed': False,
             'visual_review_required': True, 'actions': {}, 'samples': []}
    browser = None
    original_rows = None
    original_locations = None
    template_before = None
    applied_rows = None
    holders = ','.join(['%s'] * len(uids))

    def save():
        (directory / 'facts.json').write_text(json.dumps(facts,ensure_ascii=False,indent=2),encoding='utf-8')

    def query(sql, params=()):
        with conn.cursor() as cur:
            cur.execute(sql,params)
            return cur.fetchall()

    def check(name, value):
        facts['checks'][name] = bool(value)
        save()
        if not value:
            raise ValueError('Acceptance failed: ' + name)

    def wsl(script, *values):
        return subprocess.check_output(['wsl.exe','-d','dnf-linux','--','python3','-B','-c',script,*values],timeout=25)

    def template_read():
        return wsl('from pathlib import Path;import sys;sys.stdout.buffer.write(Path(sys.argv[1]).read_bytes())',template_path)

    def template_write(value):
        subprocess.run(['wsl.exe','-d','dnf-linux','--','python3','-B','-c',
                        'from pathlib import Path;import sys;Path(sys.argv[1]).write_bytes(sys.stdin.buffer.read())',
                        template_path],input=value,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=25)

    def original_game(samples=1, interval=.2):
        value = workspace.as_posix()
        root = '/mnt/' + value[0].lower() + value[2:]
        argv = ['wsl.exe','-d','dnf-linux','--','python3','-B',root+'/src/dnf-tool/tools/linux_town_observe.py',
                '--workspace',root,'--samples',str(samples),'--interval',str(interval)]
        for uid in [args.player_uid,*sorted(uids)]:
            argv.extend(['--uid',str(uid)])
        return json.loads(subprocess.check_output(argv,timeout=25))

    def status():
        return browser.evaluate("api('robotsStatus',{count:1000}).then(resultOf)")

    def select():
        browser.evaluate("refreshRobots().then(()=>true)")
        browser.evaluate("toggleAll(false);"+json.dumps(sorted(uids))+".forEach(uid=>{const row=[...document.querySelectorAll('#tbl tbody tr')].find(r=>r.children[1].textContent===String(uid));if(!row)throw new Error('Target missing');row.querySelector('input').click()});true")

    def selected_action(command, online):
        previous = max((op['id'] for op in browser.evaluate("api('operationStatus').then(resultOf)")),default=0)
        select()
        selector = '[onclick="' + ('openOnlineDialog()' if online else "runAction('robotsLogoutAsync')") + '"]'
        browser.evaluate('document.querySelector('+json.dumps(selector)+').click();true')
        deadline = time.monotonic()+90
        while True:
            operation = operation_result(browser.evaluate("api('operationStatus').then(resultOf)"),command,previous)
            rows = status()
            target_rows = [row for row in rows['robots'] if row['uid'] in uids]
            online_uids = {row['uid'] for row in rows['robots'] if row.get('online')}
            attached_uids = {row['uid'] for row in rows['robots'] if row.get('actor_attached')}
            db_online = {row[0] for row in query('SELECT m_id FROM taiwan_login.login_account_3 WHERE login_status<>0')}
            expected = uids if online else set()
            matched = (len(target_rows)==len(uids) and online_uids==attached_uids==expected
                       and db_online == expected | {args.player_uid} and rows['running']==len(expected))
            facts['actions'][command] = {'operation':operation,'matched':matched}
            save()
            if operation.get('state') in ('done','failed') and matched:
                break
            if time.monotonic()>=deadline:
                raise TimeoutError('Inspect same submitted operation: '+command)
            time.sleep(.25)
        check(command,operation_success(operation,len(uids)) and matched)

    def client_frames(label, count, interval=.25):
        result=subprocess.run([sys.executable,'-B',str(workspace/'src/dnf-tool/tools/client_observe.py'),
                        '--workspace',str(workspace),'--server-platform','linux','--observation-dir',str(directory/label),
                        '--samples',str(count),'--interval',str(interval)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=35)
        (directory/(label+'.stdout.txt')).write_bytes(result.stdout)
        (directory/(label+'.stderr.txt')).write_bytes(result.stderr)
        facts.setdefault('capture_commands',[]).append({'argv':result.args,'returncode':result.returncode})
        result.check_returncode()

    template_path = runtime['robot']['config']+'/templates/robot_shout_templates.json'
    try:
        check('isolated_database',is_owned_linux_database(query('SELECT @@datadir')[0][0]))
        check('only_real_client_online',{row[0] for row in query('SELECT m_id FROM taiwan_login.login_account_3 WHERE login_status<>0')}=={args.player_uid})
        current = original_game()
        player = next((row for row in current['users'] if row['uid']==args.player_uid),{})
        check('real_client_in_town',player.get('cid')==args.player_cid and player.get('state')==3
              and 0<player.get('village',0)<256 and 0<=player.get('area',-1)<256)
        check('verified_shared_public_town',(player['village'],player['area'])==(1,0))
        facts['player_before']=player
        browser=Browser(workspace/'x/dnf-tool/browser-profile')
        open_robot_page(browser,runtime['web_url'])
        browser.evaluate("byId('autoRefreshInterval').value='off';toggleAutoRefresh();true")
        auto=browser.evaluate("api('autoStatus').then(resultOf)")
        check('manual_no_actors',not auto.get('enabled') and auto.get('actors')==0 and auto.get('running')==0)
        config=browser.evaluate("api('robotConfigGet').then(resultOf).then(x=>x.config)")
        check('actual_shout_transport_enabled',config.get('shout_send_enabled') is True)
        facts['disk_before']=disk_configuration(runtime,directory/'config-before.private.ini')
        before=snapshot(conn)
        (directory/'before.private.json').write_text(json.dumps(before,ensure_ascii=False,indent=2),encoding='utf-8')
        original_rows=query('SELECT '+dummy_projection+' FROM d_starsky.Dummylist WHERE UID IN ('+holders+') ORDER BY CAST(UID AS UNSIGNED)',tuple(sorted(uids)))
        check('owned_normal_candidates',len(original_rows)==len(uids) and all(str(row[dummy_index['function_type']])=='0' for row in original_rows))
        facts['original_candidates']=encoded(original_rows)
        cids = sorted(int(row[dummy_index['CID']]) for row in original_rows)
        cid_holders = ','.join(['%s'] * len(cids))
        owners = query('SELECT charac_no,m_id FROM taiwan_cain.charac_info WHERE charac_no IN ('+cid_holders+') ORDER BY charac_no',tuple(cids))
        check('candidate_character_ownership',dict(owners)=={int(row[dummy_index['CID']]):int(row[dummy_index['UID']]) for row in original_rows})
        original_locations=query('SELECT charac_no,village,village_prev FROM taiwan_cain.charac_stat WHERE charac_no IN ('+cid_holders+') ORDER BY charac_no',tuple(cids))
        check('complete_character_locations',len(original_locations)==len(uids))
        facts['original_character_locations']=encoded(original_locations)
        template_before=template_read()
        (directory/'template-before.private.json').write_bytes(template_before)
        template=json.loads(template_before.decode('utf-8-sig'))
        facts['marker']='DNFTOOL'+datetime.now(timezone.utc).strftime('%m%d%H%M%S')
        template['messages']=[facts['marker']]
        template_applied=json.dumps(template,ensure_ascii=False,indent=2).encode('utf-8')
        facts['template_applied_sha256']=fingerprint(template_applied)
        save()
        template_write(template_applied)
        with conn.cursor() as cur:
            for index,uid in enumerate(sorted(uids)):
                cur.execute('UPDATE d_starsky.Dummylist SET curvill=%s,curarea=%s,curx=%s,cury=%s WHERE UID=%s',
                            (str(player['village']),str(player['area']),str(max(0,player['x']+(-60 if index%2==0 else 60))),str(player['y']+10),str(uid)))
        applied_rows=query('SELECT '+dummy_projection+' FROM d_starsky.Dummylist WHERE UID IN ('+holders+') ORDER BY CAST(UID AS UNSIGNED)',tuple(sorted(uids)))
        facts['applied_candidates']=encoded(applied_rows)
        save()
        selected_action('robotsOnlineAsync',True)
        deadline=time.monotonic()+30
        while True:
            ready_rows=[row for row in status()['robots'] if row['uid'] in uids]
            facts.setdefault('actor_ready_samples',[]).append({'at':datetime.now(timezone.utc).isoformat(),
                'actors':[{key:row.get(key) for key in ('uid','actor_state','actor_busy','online')} for row in ready_rows]})
            save()
            if len(ready_rows)==len(uids) and all(row.get('actor_state')=='running' and not row.get('actor_busy') for row in ready_rows):
                break
            if time.monotonic()>=deadline:
                raise TimeoutError('Online operation ended but selected actors did not become ready')
            time.sleep(.25)
        browser.evaluate("window.__townApi=[];const oldFetch=fetch;window.fetch=async(...args)=>{const r=await oldFetch(...args);if(args[0]==='/api/call'&&args[1]?.body){const request=JSON.parse(args[1].body);if(['robotsMove','robotsShout'].includes(request.command))window.__townApi.push({request,response:await r.clone().json()})}return r};true")
        facts['game_before_move']=original_game()
        client_frames('online-client',2)
        select()
        move_selector='[onclick="runAction(\'robotsMove\')"]'
        with ThreadPoolExecutor(max_workers=1) as observers:
            motion = observers.submit(original_game,100,.2)
            browser.evaluate("window.__townResult=null;const oldWrite=writeLog;window.writeLog=x=>{window.__townResult=x;oldWrite(x)};document.querySelector("+json.dumps(move_selector)+").click();true")
            started=time.monotonic()
            client_frames('moving-client',32,.45)
            facts['continuous_game_motion']=motion.result(timeout=25)
            save()
        deadline=started+45
        while True:
            sample={'seconds':round(time.monotonic()-started,3),'web':status(),'game':original_game()}
            facts['samples'].append(sample)
            save()
            if not browser.evaluate('busy'):
                break
            if time.monotonic()>=deadline:
                raise TimeoutError('Original Move request remains active; preserve it')
            time.sleep(.25)
        facts['move_response']=browser.evaluate('window.__townResult')
        facts['game_after_move']=original_game()
        facts['status_after_move']=status()
        client_frames('stopped-client',6)
        select()
        shout_selector='[onclick="runAction(\'robotsShout\')"]'
        browser.evaluate("window.__townResult=null;document.querySelector("+json.dumps(shout_selector)+").click();true")
        wait(browser,'!busy',40)
        facts['shout_response']=browser.evaluate('window.__townResult')
        facts['action_api_responses']=browser.evaluate('window.__townApi')
        client_frames('shout-client',4)
        chat=subprocess.run([sys.executable,'-B',str(workspace/'src/dnf-tool/tools/client_session.py'),
                             'status','--workspace',str(workspace),'--server-platform','linux','--window','chat',
                             '--label',directory.name+'-town-chat'],capture_output=True,timeout=25)
        (directory/'chat.stdout.txt').write_bytes(chat.stdout)
        (directory/'chat.stderr.txt').write_bytes(chat.stderr)
        chat.check_returncode()
        chat_state=json.loads(chat.stdout.decode('utf-8'))
        if chat_state.get('screenshot'):
            (directory/'received-chat.png').write_bytes(Path(chat_state['screenshot']).read_bytes())
        facts['game_after_shout']=original_game()
        facts['status_after_shout']=status()
        facts['checks']['no_browser_exceptions']=not browser.exceptions
        facts['browser_exceptions']=browser.exceptions
        for command,label in (('robotsMove','move_command'),('robotsShout','shout_command')):
            responses=[row['response'] for row in facts['action_api_responses'] if row['request']['command']==command]
            response=responses[0] if len(responses)==1 else {}
            facts['checks'][label]=town_action_success(response,uids)
        before_positions={row['uid']:(row['x'],row['y']) for row in facts['game_before_move']['users'] if row['uid'] in uids}
        after_positions={row['uid']:(row['x'],row['y']) for row in facts['game_after_move']['users'] if row['uid'] in uids}
        facts['checks']['selected_original_game_positions_changed']=(set(before_positions)==set(after_positions)==uids and all(before_positions[uid]!=after_positions[uid] for uid in uids))
        motion=facts['continuous_game_motion']['samples']
        facts['checks']['each_robot_has_actual_motion_direction']=all(any(row['uid']==uid and row['movement'] in (1,2,3,4,6,7,8,9) for sample in motion for row in sample['users']) for uid in uids)
        final={row['uid']:row for row in facts['game_after_move']['users']}
        web={row['uid']:row for row in facts['status_after_move']['robots'] if row['uid'] in uids}
        facts['checks']['stopped_and_position_confirmed']=all(uid in final and uid in web and final[uid]['movement']==5 and (final[uid]['x'],final[uid]['y'])==(web[uid]['x'],web[uid]['y']) for uid in uids)
        facts['checks']['real_player_position_preserved']=all((row['x'],row['y'],row['village'],row['area'])==(player['x'],player['y'],player['village'],player['area']) for sample in motion for row in sample['users'] if row['uid']==args.player_uid)
    except Exception as error:
        facts['error']=str(error)
    finally:
        try:
            if browser is not None and original_rows is not None:
                current=status()
                if any(row.get('actor_attached') for row in current['robots'] if row['uid'] in uids):
                    selected_action('robotsLogoutAsync',False)
                check('target_accounts_offline',not query('SELECT m_id FROM taiwan_login.login_account_3 WHERE login_status<>0 AND m_id IN ('+holders+')',tuple(sorted(uids))))
                actual=query('SELECT '+dummy_projection+' FROM d_starsky.Dummylist WHERE UID IN ('+holders+') ORDER BY CAST(UID AS UNSIGNED)',tuple(sorted(uids)))
                restore_plan = candidate_position_restore_plan(dummy_columns, original_rows, actual)
                with conn.cursor() as cur:
                    for update in restore_plan:
                        cur.execute('UPDATE d_starsky.Dummylist SET curvill=%s,curarea=%s,curx=%s,cury=%s '
                                    'WHERE UID=%s AND curvill<=>%s AND curarea<=>%s AND curx<=>%s AND cury<=>%s', update)
                        if cur.rowcount != 1:
                            raise ValueError('Candidate position changed during restoration')
                check('candidate_positions_restored',query('SELECT '+dummy_projection+' FROM d_starsky.Dummylist WHERE UID IN ('+holders+') ORDER BY CAST(UID AS UNSIGNED)',tuple(sorted(uids)))==original_rows)
                if original_locations is not None:
                    check('character_locations_restored',restore_character_locations(conn,original_locations,player['village']))
            if template_before is not None:
                actual=template_read()
                if actual not in (template_before,template_applied):
                    raise ValueError('Shout template changed independently; preserve it')
                template_write(template_before)
                check('template_bytes_restored',template_read()==template_before)
            if 'before' in locals():
                deadline=time.monotonic()+45
                while True:
                    channel={'columns':before['tables']['taiwan_cain.game_channel']['columns'],
                             'rows':encoded(query('SELECT * FROM taiwan_cain.game_channel'))}
                    facts.setdefault('channel_settle_samples',[]).append({'at':datetime.now(timezone.utc).isoformat(),
                        'rows_sha256':fingerprint(channel['rows'])})
                    if channel_clock_matches(before['tables']['taiwan_cain.game_channel'],channel):
                        break
                    if time.monotonic()>=deadline:
                        raise TimeoutError('Original channel statistics did not return after logout')
                    time.sleep(.5)
                after=snapshot(conn)
                (directory/'after.private.json').write_text(json.dumps(after,ensure_ascii=False,indent=2),encoding='utf-8')
                check('business_and_non_targets_preserved',town_data_unchanged(before,after,uids,set(cids)))
                facts['disk_after']=disk_configuration(runtime,directory/'config-after.private.ini')
                check('configuration_preserved',facts['disk_before']==facts['disk_after'])
            facts['fixture_restored']=bool(original_rows) and all(facts['checks'].get(key) for key in ('candidate_positions_restored','character_locations_restored','template_bytes_restored','configuration_preserved','target_accounts_offline'))
        except Exception as error:
            facts['restoration_error']=str(error)
        if browser is not None:
            browser.close()
        conn.close()
        facts['scope']='Selected Web actions, actual original-ELF town/position and captures. Natural motion, stop quality and chat receipt require explicit visual review; not automatic full acceptance.'
        facts['finished_at']=datetime.now(timezone.utc).isoformat()
        facts['machine_checks_passed']=bool(facts['fixture_restored'] and facts['checks'] and all(facts['checks'].values()) and not facts.get('error') and not facts.get('restoration_error'))
        save()
    print(json.dumps({key:facts.get(key) for key in ('checks','error','restoration_error','fixture_restored','marker','machine_checks_passed','passed','visual_review_required')},ensure_ascii=False))
    return 0 if facts['machine_checks_passed'] else 1


if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
