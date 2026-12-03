"""Correlate stopped ordinary attacks at zero MP with a later paid skill.

Only analyzes supplied CRC-validated capture evidence. Live enemies, enabled
skills, actual hits, client behavior and restoration require separate evidence.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re

from party_relay_observe import decode_capture


def own_records(rows, uid, peer, actor):
    seen, selected, duplicates, last_reliable = {}, [], 0, -1
    for row in sorted(rows, key=lambda row: row['timestamp']):
        if row['src'] != uid or row['dst'] != peer:
            continue
        own = dict(row)
        if row['command'] == 4:
            own['motion'] = [m for m in row['motion'] if m['actor'] == actor]
            if not own['motion']:
                continue
        elif row.get('actor') != actor:
            continue
        if not math.isfinite(row['timestamp']):
            raise ValueError('Non-finite capture timestamp')
        key = row['kind'], row['sequence'], row['command']
        payload = {k: v for k, v in own.items() if k not in ('at', 'timestamp')}
        if key in seen:
            if seen[key] != payload:
                raise ValueError('Conflicting retransmission for the selected actor')
            duplicates += 1
            continue
        if row['kind'] == 1:
            if row['sequence'] < last_reliable:
                raise ValueError('Reliable sequence regression; require one session with first transmissions')
            last_reliable = row['sequence']
        seen[key] = payload
        selected.append(own)
    return selected, duplicates


def observe_low_mp(rows, uid, peer, actor, started, finished, skill):
    if (uid <= 0 or peer <= 0 or uid == peer
            or not re.fullmatch(r'1101[0-9a-f]{4}', actor)
            or not all(math.isfinite(v) for v in (started, finished))
            or not 0 < finished - started <= 60 or not 0 <= skill <= 255):
        raise ValueError('Require distinct UIDs, an exact player actor and a bounded input interval')
    records, duplicates = own_records(rows, uid, peer, actor)
    records = [r for r in records if started <= r['timestamp'] <= finished + 15]
    frames = {}
    for row in records:
        frames.setdefault((row['kind'], row['sequence']), []).append(row)

    def stopped(frame):
        motions = [m for r in frame if r['command'] == 4 for m in r['motion']]
        return (len(motions) == 1 and motions[0]['controller'] == actor
                and motions[0]['speed'] == {'6': 0.0, '7': 0.0})

    def prior_mp(action):
        prior = [r for r in records if r['command'] in (13, 25)
                 and r['timestamp'] <= action['timestamp']
                 and (r['kind'] != 1 or r['sequence'] < action['sequence'])]
        if not prior:
            return None
        latest = max(prior, key=lambda r: (r['timestamp'], r['sequence']))
        if latest['kind'] != 1 or action['timestamp'] - latest['timestamp'] > 2:
            return None
        return latest

    def reference(row):
        return {k: row[k] for k in ('timestamp', 'sequence', 'command', 'mp', 'skill', 'level') if k in row}

    attacks, skills = [], []
    for row in records:
        if row['kind'] != 1:
            continue
        frame = frames[(1, row['sequence'])]
        previous = prior_mp(row)
        if row['command'] == 5 and row['state'] == 8 and row['timestamp'] <= finished:
            if (previous and previous['mp'] == 0 and stopped(frame)
                    and not any(r['command'] in (13, 25) for r in frame)):
                attacks.append({'attack': reference(row), 'prior_mp': reference(previous),
                                'stopped_in_same_frame': True})
        elif (row['command'] == 25 and row['skill'] == skill and row['level'] > 0
              and row['timestamp'] > finished):
            if (previous and previous['mp'] > row['mp'] >= 0 and stopped(frame)
                    and not any(r['command'] == 13 for r in frame)
                    and any(r['command'] == 5 and r['state'] not in (0, 8) for r in frame)):
                skills.append({'cast': reference(row), 'prior_mp': reference(previous),
                               'observed_cost': previous['mp'] - row['mp'],
                               'stopped_in_same_frame': True})
    return {'fallback_sequence_observed': bool(attacks and skills),
            'uid': uid, 'peer': peer, 'actor': actor, 'skill': skill,
            'input_started': started, 'input_finished': finished,
            'zero_mp_attacks': attacks, 'later_paid_skills': skills,
            'duplicate_records_ignored': duplicates,
            'scope': 'Supplied capture only: recent prior reliable MP0, stopped ordinary attack, '
                     'then a paid skill after the finite input interval. Does not prove a new live run, '
                     'natural depletion, live enemies, enabled skill selection, actual hits, client '
                     'receipt, restoration, loading suspension or full resource acceptance.'}


def aware_timestamp(value):
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError('Evidence times must include a timezone')
    return stamp.timestamp()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--pcap', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--uid', type=int, required=True)
    parser.add_argument('--peer', type=int, required=True)
    parser.add_argument('--actor', required=True)
    parser.add_argument('--started-at', required=True)
    parser.add_argument('--finished-at', required=True)
    parser.add_argument('--skill', type=int, required=True)
    args = parser.parse_args()
    root = args.workspace.resolve() / 'x/dnf-tool'
    if (not all(p.resolve().is_relative_to(root) for p in (args.pcap, args.output))
            or args.output.exists() or args.pcap.stat().st_size > 64 * 1024 * 1024):
        parser.error('Use a bounded owned capture and fresh output under x/dnf-tool')
    raw = args.pcap.read_bytes()
    result = observe_low_mp(decode_capture(raw)['rows'], args.uid, args.peer, args.actor,
                            aware_timestamp(args.started_at), aware_timestamp(args.finished_at), args.skill)
    result.update(at=datetime.now(timezone.utc).isoformat(), source=str(args.pcap),
                  source_sha256=hashlib.sha256(raw).hexdigest())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'fallback_sequence_observed': result['fallback_sequence_observed'],
                      'zero_mp_attacks': len(result['zero_mp_attacks']),
                      'later_paid_skills': len(result['later_paid_skills']), 'output': str(args.output)}))
    return 0 if result['fallback_sequence_observed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
