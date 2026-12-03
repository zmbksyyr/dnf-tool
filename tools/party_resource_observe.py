"""Correlate captured resource pairs with real Party room notifications.

This reads supplied evidence, never executes a new live acceptance run or proves
client receipt, loading recovery suspension, or the whole resource feature.
"""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import struct

from party_relay_observe import decode_capture


def room_transitions(debug, uid):
    status = debug.get('after', {})
    if status.get('state') != 'ready' or status.get('dropped') != 0:
        raise ValueError('Require a completed Party diagnostic with zero dropped events')
    started = datetime.fromisoformat(status['started_at'])
    if started.utcoffset() is None:
        raise ValueError('Diagnostic start must include a timezone')
    pattern = re.compile(r'^\+(\d+) R' + str(uid)
                         + r'>P0 RX type=(29|30) anti=(?:true|false) size=(\d+) B64\[\d+\]=([A-Za-z0-9+/=]+)$')
    pending, transitions = None, []
    for line in status.get('report_lines', []):
        match = pattern.fullmatch(line)
        if not match:
            continue
        offset, kind, size = map(int, match.group(1, 2, 3))
        encoded = match[4]
        raw = base64.b64decode(encoded + '=' * (-len(encoded) % 4), validate=True)
        if (len(raw) != size or len(raw) < 7 or raw[0] != 0
                or struct.unpack_from('<HI', raw, 1) != (kind, size)):
            raise ValueError('Room notification does not match its recorded packet')
        stamp = started.timestamp() + offset / 1000
        if kind == 29:
            pending = stamp
        elif pending is not None:
            if stamp < pending:
                raise ValueError('Room start precedes room loading')
            transitions.append({'loading_at': pending, 'started_at': stamp,
                                'loading_seconds': stamp - pending})
            pending = None
    if not transitions:
        raise ValueError('No matching real loading/start pair for the requested UID')
    return transitions


def resource_pairs(rows, uid):
    pairs = {}
    for row in rows:
        if row['src'] != uid or row['command'] not in (12, 13):
            continue
        if row['kind'] != 1:
            continue
        key = row['sequence']
        pair = pairs.setdefault(key, {'timestamp': row['timestamp'], 'sequence': key,
                                      'actor': row['actor']})
        field = 'hp' if row['command'] == 12 else 'mp'
        if (row['actor'] != pair['actor'] or not row['actor'].startswith('1101')
                or field in pair and pair[field] != row[field]):
            raise ValueError('Conflicting actor or resource in one reliable sequence')
        pair[field] = row[field]
    return sorted((pair for pair in pairs.values() if 'hp' in pair and 'mp' in pair),
                  key=lambda pair: pair['timestamp'])


def observe_retention(rows, debug, uid, max_hp, max_mp):
    if min(max_hp, max_mp) <= 0:
        raise ValueError('Positive observed resource maxima are required')
    transitions = room_transitions(debug, uid)
    pairs = resource_pairs(rows, uid)
    observations = []
    for transition in transitions:
        before = [pair for pair in pairs if pair['timestamp'] < transition['loading_at']]
        after = [pair for pair in pairs if pair['timestamp'] >= transition['started_at']]
        observation = dict(transition, retained=False)
        if not before or not after:
            observation['reason'] = 'Missing resource pair on one side of the transition'
        else:
            previous, following = before[-1], after[0]
            observation.update(before=previous, after=following)
            if (transition['loading_at'] - previous['timestamp'] > 5
                    or following['timestamp'] - transition['started_at'] > 5):
                observation['reason'] = 'Resource pair is too far from this transition'
            elif not (0 < previous['hp'] < max_hp and 0 <= previous['mp'] < max_mp):
                observation['reason'] = 'Both resources must be below their known maxima before loading'
            elif (previous['actor'], previous['hp'], previous['mp']) != (
                    following['actor'], following['hp'], following['mp']):
                observation['reason'] = 'The first post-start pair does not preserve the prior values'
            else:
                observation.update(retained=True, reason='Same actor and exact non-full HP/MP on both sides')
        observations.append(observation)
    return {'retention_observed': any(row['retained'] for row in observations),
            'uid': uid, 'max_hp': max_hp, 'max_mp': max_mp, 'transitions': observations,
            'scope': 'Supplied evidence only: exact non-full HP/MP retention across a room transition; '
                     'not a new live run, client receipt, loading recovery suspension, reentry, or full resource acceptance'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--pcap', type=Path, required=True)
    parser.add_argument('--debug-status', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--uid', type=int, required=True)
    parser.add_argument('--max-hp', type=int, required=True)
    parser.add_argument('--max-mp', type=int, required=True)
    args = parser.parse_args()
    root = args.workspace.resolve() / 'x/dnf-tool'
    if (not all(path.resolve().is_relative_to(root) for path in (args.pcap, args.debug_status, args.output))
            or args.output.exists()):
        parser.error('Use owned evidence and a fresh output under x/dnf-tool')
    if args.pcap.stat().st_size > 64 * 1024 * 1024 or args.debug_status.stat().st_size > 16 * 1024 * 1024:
        parser.error('Use bounded evidence files')
    raw, raw_debug = args.pcap.read_bytes(), args.debug_status.read_bytes()
    result = observe_retention(decode_capture(raw)['rows'], json.loads(raw_debug),
                               args.uid, args.max_hp, args.max_mp)
    result.update(at=datetime.now(timezone.utc).isoformat(),
                  evidence={str(path): hashlib.sha256(data).hexdigest()
                            for path, data in ((args.pcap, raw), (args.debug_status, raw_debug))})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'retention_observed': result['retention_observed'],
                      'transitions': len(result['transitions']), 'output': str(args.output)}))
    return 0 if result['retention_observed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
