"""Exercise stopped native service-IP settings using copied real configuration files.

Copies the manifest, auto.cnf initialization marker and small cfg files only.
No database or service starts; running-state rejection and network use are separate.
"""
import argparse
import configparser
import ctypes
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys


ADDRESS_KEYS = ('this_ip', 'bridge_ip', 'monitor_ip', 'ip', 'ipg_ip', 'nxj_ipg_ip',
                'relay_ip', 'logserver_ip', 'stun_ip', 'exchange_server_ip',
                'auction_server_ip', 'cera_auction_server_ip', 'community_server_ip', 'monitor_server_ip')
ASSIGNMENT = re.compile(rb'^(\s*(?:' + b'|'.join(k.encode() for k in ADDRESS_KEYS)
                        + rb'|udp_ip_of_[A-Za-z0-9_]+)\s*=\s*)([^\s;#]+)(.*)$')
POSITIONAL = re.compile(rb'^(\s*(?:5\.Define_DBMW_TCP_IP|7\.Define_MANAGER_TCP_IP|DBMW|Manager|Relay)\s+.*?)'
                        rb'((?:\d{1,3}\.){3}\d{1,3})(\s.*|)$')


def check_changes(before, after, address):
    """Require all service endpoints to change and every other byte to stay."""
    old_lines, new_lines = before.splitlines(keepends=True), after.splitlines(keepends=True)
    if len(old_lines) != len(new_lines):
        return False, 0
    count = 0
    for old, new in zip(old_lines, new_lines):
        raw = old.rstrip(b'\r\n')
        match = ASSIGNMENT.fullmatch(raw) or POSITIONAL.fullmatch(raw)
        if match:
            end = old[len(raw):]
            if new != match[1] + address.encode('ascii') + match[3] + end:
                return False, count
            count += 1
        elif new != old:
            return False, count
    return True, count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--instance', type=Path, required=True)
    parser.add_argument('--gui', type=Path, required=True)
    parser.add_argument('--observation-dir', type=Path, required=True)
    args = parser.parse_args()
    root, source, output = args.workspace.resolve(), args.instance.resolve(), args.observation_dir.resolve()
    if os.name != 'nt' or output.exists() or not output.is_relative_to(root/'x/dnf-tool'):
        parser.error('Use Windows and a fresh owned output')
    sys.path[:0] = [str(root/'src/dnf-native/tests'), str(root/'src/dnf-native/tools')]
    import gui_support as gui
    from runtime_support import tree_identity
    output.mkdir(parents=True)
    instance = output/'instance'
    instance.mkdir()
    manifest = (source/'services.ini').read_bytes()
    database_before = tree_identity(source/'data')
    cfg = configparser.RawConfigParser()
    cfg.read_string(manifest.decode('utf-16'))
    source_files = {}
    for i in range(cfg.getint('services', 'count')):
        service = cfg.get('services', 'service'+str(i))
        folder = (source/cfg.get(service, 'root')/cfg.get(service, 'cwd').lstrip('/\\')/'cfg').resolve()
        if not folder.is_relative_to(source):
            raise ValueError('Service cfg path escapes source instance')
        for path in folder.glob('*.cfg'):
            source_files[path.relative_to(source)] = path.read_bytes()
        cfg.set(service, 'automatic', '0')
    if not source_files:
        raise ValueError('No actual service configurations to exercise')
    for relative, data in source_files.items():
        target = instance/relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    (instance/'data').mkdir()
    shutil.copy2(source/'data/auto.cnf', instance/'data/auto.cnf')
    cfg.remove_section('client')
    if cfg.has_section('robot'): cfg.set('robot', 'enabled', '0')
    with (instance/'services.ini').open('w', encoding='utf-16') as stream: cfg.write(stream)
    receipt = {'at': datetime.now(timezone.utc).isoformat(), 'passed': False, 'checks': {},
               'gui_sha256': hashlib.sha256(args.gui.read_bytes()).hexdigest(), 'forced_cleanup': False,
               'copied_cfg_count': len(source_files),
               'scope': 'Stopped Windows GUI with actual copied service cfg files and auto.cnf marker only. '
                        'No database copy/start or service start; running-state rejection, rollback failure '
                        'and subsequent network use remain separate acceptance.'}
    checks, window, process = receipt['checks'], None, None
    address = '192.0.2.42'
    try:
        env = dict(os.environ, LOCALAPPDATA=str(output/'profile'))
        def launch():
            nonlocal process, window
            process = subprocess.Popen([str(args.gui), '--instance', str(instance)], env=env,
                                       startupinfo=gui.hidden_startup())
            window = gui.wait_for(lambda: next(iter(gui.windows(process.pid, 'DNFNativeController')), None), 'IP GUI', 15)
            gui.wait_for(lambda: gui.user.IsWindowEnabled(gui.user.GetDlgItem(window, 251)), 'stopped IP controls', 10)
            receipt.setdefault('pids', []).append(process.pid)
        def close():
            gui.user.PostMessageW(window, 0x10, 0, 0)
            process.wait(timeout=20)
            if process.returncode != 0: raise ValueError('Native GUI did not exit normally')
        def intact(): return all((instance/p).read_bytes() == data for p, data in source_files.items())
        def set_ip(value):
            text = ctypes.create_unicode_buffer(value)
            result = gui.user.SendMessageW(gui.user.GetDlgItem(window, 250), 0x000C, 0, ctypes.addressof(text))
            if not result or gui.title(gui.user.GetDlgItem(window, 250)) != value:
                raise ValueError('Owned IP edit did not accept the supplied text')
            return result
        def check(name, value):
            if not value: raise ValueError('IP check failed: '+name)
            checks[name] = True
        launch()
        receipt['initial_address'] = gui.title(gui.user.GetDlgItem(window, 250))
        channel_address = re.search(rb'(?m)^\s*this_ip\s*=\s*([^\s;#]+)',
                                    (instance/'home/neople/channel/cfg/channel.cfg').read_bytes())
        check('initial_address_from_channel_config', channel_address is not None and
              receipt['initial_address'].encode('ascii') == channel_address[1])
        for invalid in ('0.0.0.0', '255.255.255.255', '999.1.2.3', '::1'):
            baseline = len(gui.log_text(window))
            changed = set_ip(invalid)
            receipt.setdefault('invalid_attempts', []).append({'requested': invalid, 'set_result': changed,
                    'actual': gui.title(gui.user.GetDlgItem(window, 250))})
            gui.click(window, 251)
            gui.wait_for(lambda: '服务 IP 必须是有效的 IPv4 地址' in gui.log_text(window)[baseline:], 'invalid IP feedback', 5)
            check('invalid_addresses_rejected_without_writes', intact() and not (instance/'.settings').exists())
        baseline = len(gui.log_text(window))
        set_ip(address)
        gui.click(window, 251)
        gui.ready(window, '服务 IP 已更新', 15, since=baseline)
        gui.wait_for(lambda: gui.user.IsWindowEnabled(gui.user.GetDlgItem(window, 251)), 'IP worker complete', 10)
        samples, changed, endpoints = [], [], 0
        for relative, old in source_files.items():
            current = (instance/relative).read_bytes()
            valid, count = check_changes(old, current, address)
            check('all_endpoints_updated_other_bytes_preserved', valid)
            endpoints += count
            if old != current:
                changed.append(relative)
            samples.append({'path': relative.as_posix(), 'endpoints': count, 'changed': old != current,
                            'before_sha256': hashlib.sha256(old).hexdigest(),
                            'after_sha256': hashlib.sha256(current).hexdigest()})
        check('actual_configuration_changes_present', bool(changed) and endpoints > 0)
        backups = list((instance/'.settings').glob('ip-*'))
        check('one_backup_group', len(backups) == 1)
        recorded = [Path(path).resolve() for path in (backups[0]/'paths.txt').read_text(encoding='utf-8').splitlines()]
        receipt['backup_paths'] = [str(path) for path in recorded]
        check('all_changed_originals_backed_up', len(recorded) == len(changed)
              and set(recorded) == {(instance/p).resolve() for p in changed}
              and all((backups[0]/(str(i)+'.cfg')).read_bytes() == source_files[path.relative_to(instance)]
                      for i, path in enumerate(recorded)))
        receipt['configuration_samples'] = samples
        receipt['updated_endpoints'] = endpoints
        receipt['updated_cfg_count'] = len(changed)
        applied = {p: (instance/p).read_bytes() for p in source_files}
        baseline = len(gui.log_text(window))
        gui.click(window, 251)
        gui.ready(window, '服务配置已使用此 IP，无需修改', 15, since=baseline)
        check('same_address_is_noop', list((instance/'.settings').glob('ip-*')) == backups
              and all((instance/p).read_bytes() == data for p, data in applied.items()))
        close()
        launch()
        check('configured_address_survives_reopen', gui.title(gui.user.GetDlgItem(window, 250)) == address)
        gui.screenshot(window, output/'ip-reopened.png')
        close()
        check('normal_exit', True)
        receipt['passed'] = True
    except Exception as error:
        receipt['error'] = type(error).__name__+': '+str(error)
        if window and gui.user.IsWindow(window):
            receipt['failure_ip_text'] = gui.title(gui.user.GetDlgItem(window, 250))
            receipt['failure_console'] = gui.log_text(window)
    finally:
        if process is not None and process.poll() is None and window:
            gui.user.PostMessageW(window, 0x10, 0, 0)
            try: process.wait(timeout=20)
            except subprocess.TimeoutExpired: receipt['normal_stop_pending'] = True
        checks['source_data_manifest_and_cfg_unchanged'] = (tree_identity(source/'data') == database_before
                and (source/'services.ini').read_bytes() == manifest
                and all((source/p).read_bytes() == data for p, data in source_files.items()))
        receipt['exit_code'] = process.poll() if process else None
        receipt['passed'] = bool(receipt['passed'] and checks['source_data_manifest_and_cfg_unchanged']
                                 and receipt['exit_code'] == 0 and not receipt.get('normal_stop_pending'))
        (output/'receipt.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(receipt, ensure_ascii=False))
    return 0 if receipt['passed'] else 1


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
