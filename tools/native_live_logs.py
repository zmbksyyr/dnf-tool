"""Read the current native GUI's real fresh game/stdout/stderr/MySQL sources in one running session."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import posixpath
import sys

from runtime_context import windows_session

LIMIT = 262144


def read_fresh_source(path, before, started_at, marker):
    old = before.get(str(path), {})
    info = path.stat()
    if info.st_mtime < started_at or info.st_mtime_ns == old.get('mtime_ns'):
        raise ValueError('Log was not written by the current launch')
    offset = old.get('size', 0) if info.st_size >= old.get('size', 0) else 0
    with path.open('rb') as stream:
        stream.seek(offset)
        fresh = stream.read(LIMIT)
        stream.seek(max(0, info.st_size - LIMIT))
        tail = stream.read(LIMIT)
    if marker not in fresh:
        raise ValueError('Fresh log segment lacks its actual source marker')
    return {'path': str(path), 'size': info.st_size, 'before_size': old.get('size', 0),
            'fresh_offset': offset, 'fresh': fresh, 'tail': tail}


def displayed_source_matches(path, selected, text, tail):
    normalize = lambda value: posixpath.normpath(str(value).replace('\\', '/')).casefold()
    if normalize(path) != normalize(selected):
        return False
    # Use original printable ASCII lines to avoid guessing the source codepage.
    lines = [line.strip() for line in tail.splitlines()
             if len(line.strip()) >= 16 and all(32 <= byte < 127 for byte in line.strip())]
    return any(line.decode('ascii') in text for line in lines[-10:])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--log-baseline', type=Path, help='Defaults to the log baseline recorded by this Windows session launch')
    parser.add_argument('--observation-dir', required=True, type=Path)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    directory = args.observation_dir.resolve()
    if not directory.is_relative_to(workspace / 'x/dnf-tool') or directory.exists():
        raise ValueError('Use a new observation directory below x/dnf-tool')
    directory.mkdir(parents=True)
    baseline_path = args.log_baseline
    if baseline_path is None:
        state = json.loads((workspace / 'x/dnf-tool/sessions/windows/state.json').read_text(encoding='utf-8'))
        if not state.get('log_baseline_path'):
            raise ValueError('This launch has no recorded log baseline; provide its actual pre-launch baseline explicitly')
        baseline_path = Path(state['log_baseline_path'])
    baseline = json.loads(baseline_path.read_text(encoding='utf-8'))
    runtime = windows_session(workspace)
    started = datetime.fromisoformat(runtime['started_at'])
    if datetime.fromisoformat(baseline['at']) >= started:
        raise ValueError('Log baseline must precede this actual launch')
    instance = Path(runtime['instance']).resolve()
    for value in baseline['files']:
        if not Path(value).resolve().is_relative_to(instance):
            raise ValueError('Log baseline belongs to another instance')
    sys.path.insert(0, str(workspace / 'src/dnf-native/tests'))
    import gui_support as gui
    window = next(iter(gui.windows(runtime['controller_pid'], 'DNFNativeController')), None)
    if not window:
        raise ValueError('The same controller is no longer present')
    facts = {'at': datetime.now(timezone.utc).isoformat(), 'runtime': runtime, 'sources': {}, 'passed': False,
             'scope': 'Current original game init/stdout/stderr/MySQL GUI sources and independent fresh bytes; not full log or product acceptance'}
    groups = {
        'init': (instance / 'home/neople/game/log', '*.init', b'server has been started successfully'),
        'stdout': (instance / 'service-logs', 'game-*.stdout.private.log', b'server has been started successfully'),
        'stderr': (instance / 'service-logs', 'game-*.stderr.private.log', b'ELF dependency private snapshot'),
        'mysql': (instance / '.mysql', '*server.private.log', b'ready for connections'),
    }
    try:
        gui.select(window, next(i for i, row in enumerate(gui.rows(window)) if row.startswith('game ')))
        for name, (folder, pattern, marker) in groups.items():
            candidates = sorted(folder.rglob(pattern), key=lambda p: p.stat().st_mtime, reverse=True)
            observed = None
            for path in candidates:
                try:
                    observed = read_fresh_source(path, baseline['files'], started.timestamp(), marker)
                    break
                except ValueError:
                    continue
            if observed is None:
                raise ValueError('No current fresh source for ' + name)
            path = Path(observed['path'])
            gui.choose_log_source(window, path.name)
            output = gui.user.GetDlgItem(window, gui.LOG_VIEW)
            label = gui.user.GetDlgItem(window, gui.LOG_PATH)
            facts['current_source'] = {'name': name, 'expected_path': str(path), 'selected_path': gui.title(label)}
            gui.wait_for(lambda: displayed_source_matches(path, gui.title(label), gui.title(output), observed['tail']),
                         'real selected ' + name + ' path and original file content', 15)
            display = gui.title(output)
            (directory / (name + '-display.private.txt')).write_text(display, encoding='utf-8')
            row = {key: value for key, value in observed.items() if key not in ('fresh', 'tail')}
            for part in ('fresh', 'tail'):
                data = observed[part]
                (directory / (name + '-' + part + '.private.bin')).write_bytes(data)
                row[part + '_sha256'] = hashlib.sha256(data).hexdigest()
            row.update(selected_path=gui.title(label), displayed_match=True)
            facts['sources'][name] = row
        facts['window_response_ms'] = gui.responsive(window)
        # Revalidate the same controller and original game after all source changes.
        after = windows_session(workspace)
        if (after['controller_pid'] != runtime['controller_pid'] or
                next(row for row in after['current_service_rows'] if row.startswith('game ')) !=
                next(row for row in runtime['current_service_rows'] if row.startswith('game '))):
            raise ValueError('Current game identity changed during source observations')
        facts['passed'] = set(facts['sources']) == set(groups)
    except Exception as exc:
        facts['error'] = str(exc)
        raise
    finally:
        (directory / 'facts.json').write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'passed': facts['passed'], 'sources': list(facts['sources']),
                      'controller_pid': runtime['controller_pid']}, ensure_ascii=False))
    return 0 if facts['passed'] else 1


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
