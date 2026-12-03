"""Exercise the real native log viewer with small files in an isolated manifest.

No service or database is started; these controlled files test the viewer only.
The native_probe adapter verifies the actual binary against current sources.
"""
import argparse
import configparser
import ctypes
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--instance', required=True, type=Path)
    parser.add_argument('--gui', required=True, type=Path)
    parser.add_argument('--observation-dir', required=True, type=Path)
    args = parser.parse_args()
    root, source, output = args.workspace.resolve(), args.instance.resolve(), args.observation_dir.resolve()
    if os.name != 'nt' or output.exists() or not output.is_relative_to(root/'x/dnf-tool'):
        parser.error('Use Windows and a fresh owned observation directory')
    sys.path[:0] = [str(root/'src/dnf-native/tests'), str(root/'src/dnf-native/tools')]
    import gui_support as gui
    from runtime_support import tree_identity
    before = tree_identity(source/'data')
    source_manifest = (source/'services.ini').read_bytes()
    output.mkdir(parents=True)
    instance = output/'instance'
    instance.mkdir()
    cfg = configparser.RawConfigParser()
    cfg.read_string(source_manifest.decode('utf-16'))
    cfg.remove_section('client')
    if cfg.has_section('robot'):
        cfg.set('robot', 'enabled', '0')
    for index in range(cfg.getint('services', 'count')):
        cfg.set(cfg.get('services', 'service'+str(index)), 'automatic', '0')
    with (instance/'services.ini').open('w', encoding='utf-16') as stream:
        cfg.write(stream)
    log_dir = (instance / cfg.get('game','root') / cfg.get('game','cwd').lstrip('/\\') / 'log').resolve()
    if not log_dir.is_relative_to(instance):
        raise ValueError('Manifest game log directory escaped the file-only instance')
    log_dir.mkdir(parents=True)
    primary, secondary = log_dir/'viewer-primary.log', log_dir/'viewer-secondary.log'
    primary.write_text('日志原文一\n日志原文二\n', encoding='utf-8')
    secondary.write_text('independent second source\n', encoding='ascii')
    receipt = {'at':datetime.now(timezone.utc).isoformat(), 'passed':False, 'checks':{},
               'gui_sha256':hashlib.sha256(args.gui.read_bytes()).hexdigest(), 'forced_cleanup':False,
               'scope':'Actual Windows viewer with controlled file fixtures; no original ELF, stdout/stderr '
                       'or MySQL runtime is started. Original service log sources remain separate acceptance.'}
    checks = receipt['checks']
    process = subprocess.Popen([str(args.gui), '--instance', str(instance)],
                               env=dict(os.environ, LOCALAPPDATA=str(output/'profile')),
                               startupinfo=gui.hidden_startup())
    receipt['pid'] = process.pid
    window = None
    def check(name, condition):
        if not condition:
            raise ValueError('Viewer check failed: '+name)
        checks[name] = True

    try:
        window = gui.wait_for(lambda:next(iter(gui.windows(process.pid, 'DNFNativeController')),None), 'owned viewer', 15)
        gui.wait_for(lambda:len(gui.rows(window)) == cfg.getint('services','count'), 'cards', 10)
        game = next(i for i,row in enumerate(gui.rows(window)) if row.startswith('game'))
        gui.select(window, game)
        gui.choose_log_source(window, primary.name)
        view = gui.user.GetDlgItem(window, 206)
        gui.wait_for(lambda:gui.title(view)=='日志原文一\r\n日志原文二\r\n','unaltered UTF8',8)
        check('automatic_utf8_unprefixed_text', True)
        encoding = gui.user.GetDlgItem(window, 241)
        samples = [(1,'utf-8','显式 UTF8 原文'), (2,'gbk','简体编码原文'),
                   (3,'big5','繁體編碼原文'), (4,'cp949','한국어 원문')]
        receipt['encoding_samples'] = []
        for index, codepage, text in samples:
            primary.write_bytes((text+'\n').encode(codepage))
            gui.user.SendMessageW(encoding, 0x14E, index, 0)
            gui.user.SendMessageW(window, 0x111, 241 | (1<<16), encoding)
            gui.wait_for(lambda:gui.title(view)==text+'\r\n','codepage '+codepage,8)
            receipt['encoding_samples'].append({'codepage':codepage,'expected':text,'actual':gui.title(view)})
        check('explicit_utf8_gbk_big5_korean', True)
        gui.user.SendMessageW(encoding, 0x14E, 0, 0)
        gui.user.SendMessageW(window, 0x111, 241 | (1<<16), encoding)
        gui.choose_log_source(window, secondary.name)
        gui.wait_for(lambda:gui.title(view)=='independent second source\r\n','second source',8)
        primary.write_text('restored first source\n',encoding='utf-8')
        gui.choose_log_source(window, primary.name)
        gui.wait_for(lambda:gui.title(view)=='restored first source\r\n','source returns',8)
        check('source_switch_matches_selected_file', primary.name in gui.title(gui.user.GetDlgItem(window,210)))
        with primary.open('ab') as stream:
            stream.write(b'LIVE APPEND\n')
        gui.wait_for(lambda:'LIVE APPEND' in gui.title(view),'automatic append',8)
        check('automatic_append', True)
        primary.write_text('short\n',encoding='ascii')
        gui.wait_for(lambda:gui.title(view)=='short\r\n','truncate shorter file',8)
        check('shorter_file_replaces_old_content', True)
        primary.rename(primary.with_suffix('.previous'))
        primary.write_text('new file at same path\n',encoding='ascii')
        gui.wait_for(lambda:gui.title(view)=='new file at same path\r\n','file replacement',8)
        check('same_path_rotation_reopened', True)
        primary.write_bytes(b'old line\n'*40000+b'LATEST BOUNDED LINE\n')
        gui.wait_for(lambda:'LATEST BOUNDED LINE' in gui.title(view),'bounded current tail',8)
        check('bounded_256k_tail', len(gui.title(view)) < 300000 and '256 KiB' in gui.title(gui.user.GetDlgItem(window,210)))
        gui.user.ShowWindow(window,4)
        follow = gui.user.GetDlgItem(window,242)
        if gui.user.SendMessageW(follow,0xF0,0,0) != 1:
            gui.click(window,242)
        gui.click(window,243)
        gui.wait_for(lambda:gui.user.SendMessageW(view,0xCE,0,0)>100,'follow scroll',8)
        check('follow_scrolls_to_latest', True)
        gui.click(window,242)
        gui.user.SendMessageW(view,0xB1,0,10)
        # Selecting text does not scroll an EDIT control. Move the viewport to
        # that selection before testing a stable position away from the bottom.
        gui.user.SendMessageW(view,0xB7,0,0)
        gui.user.SendMessageW(view,0xB6,0,30)
        first_line = gui.user.SendMessageW(view,0xCE,0,0)
        check('paused_view_has_scroll_position', first_line>0)
        selection = gui.user.SendMessageW(view,0xB0,0,0)
        receipt['paused_before'] = {'first_line':first_line,'selection':selection,
                                    'follow_checked':gui.user.SendMessageW(follow,0xF0,0,0)}
        with primary.open('ab') as stream:
            stream.write(b'APPENDED WHILE PAUSED\n')
        gui.wait_for(lambda:'APPENDED WHILE PAUSED' in gui.title(view),'paused current content',8)
        receipt['paused_after'] = {'first_line':gui.user.SendMessageW(view,0xCE,0,0),
                                   'selection':gui.user.SendMessageW(view,0xB0,0,0),
                                   'follow_checked':gui.user.SendMessageW(follow,0xF0,0,0)}
        check('paused_follow_preserves_scroll_and_selection',
              gui.user.SendMessageW(view,0xCE,0,0)==first_line and gui.user.SendMessageW(view,0xB0,0,0)==selection)
        gui.screenshot(window,output/'viewer-paused.png')
        gui.click(window,242)
        gui.wait_for(lambda:gui.user.SendMessageW(view,0xCE,0,0)>first_line,'resume follow',8)
        check('follow_resumes', True)
        receipt['last_view_text_sha256'] = hashlib.sha256(gui.title(view).encode('utf-8')).hexdigest()
        receipt['cards_before_close'] = gui.rows(window)
        gui.user.PostMessageW(window,0x10,0,0)
        process.wait(timeout=20)
        check('normal_exit',process.returncode==0)
        receipt['passed'] = True
    except Exception as exc:
        receipt['error'] = type(exc).__name__+': '+str(exc)
        if window:
            gui.screenshot(window,output/'failure.png')
    finally:
        if process.poll() is None and window:
            gui.user.PostMessageW(window,0x10,0,0)
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                receipt['normal_stop_pending'] = True
                receipt['passed'] = False
        receipt['exit_code'] = process.poll()
        checks['source_database_and_manifest_unchanged'] = (tree_identity(source/'data')==before
                and (source/'services.ini').read_bytes()==source_manifest)
        receipt['passed'] = receipt['passed'] and checks['source_database_and_manifest_unchanged']
        (output/'receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(json.dumps(receipt,ensure_ascii=False))
    return 0 if receipt['passed'] else 1


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
