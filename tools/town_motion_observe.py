"""Correlate supplied original-ELF town samples; never run a new live scenario."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path


ELF_SHA256 = 'da417c5e65918f655afcddb6edfdaf2fa1e77b2f208e5aa397f021fa23b79979'
DIRECTIONS = {1: (-1, 1), 2: (0, 1), 3: (1, 1), 4: (-1, 0),
              6: (1, 0), 7: (-1, -1), 8: (0, -1), 9: (1, -1)}


def validated_samples(observation):
    stamp = datetime.fromisoformat(observation['at'])
    if (stamp.utcoffset() is None or observation.get('game_sha256') != ELF_SHA256
            or type(observation.get('game_pid')) is not int or observation['game_pid'] <= 0):
        raise ValueError('Require the verified original ELF and a timestamp with timezone')
    samples = observation.get('samples', [])
    if not 2 <= len(samples) <= 100:
        raise ValueError('Require two to 100 original samples')
    previous = -1
    for sample in samples:
        seconds = sample['seconds']
        if (type(seconds) not in (int, float) or not previous < seconds <= 25
                or seconds < 0):
            raise ValueError('Sample offsets must be finite, increasing and bounded')
        previous = seconds
        rows = sample['users']
        if len({row['uid'] for row in rows}) != len(rows):
            raise ValueError('Duplicate UID in one sample')
        for row in rows:
            limits = {'uid': (1, 0xffffffff), 'cid': (1, 0xffffffff),
                      'unique_id': (1, 65535), 'village': (1, 255), 'area': (0, 255),
                      'x': (0, 65535), 'y': (0, 65535), 'movement': (0, 9), 'state': (0, 100)}
            if any(type(row.get(key)) is not int or not low <= row[key] <= high
                   for key, (low, high) in limits.items()):
                raise ValueError('Invalid original-user fields')
    return samples


def identity(row):
    return row['uid'], row['cid'], row['unique_id'], row.get('user_pointer')


def position(row):
    return tuple(row[key] for key in ('village', 'area', 'x', 'y'))


def observe_motion(observation, uids, player_uid, player_cid):
    if (not 1 <= len(uids) <= 5 or len(set(uids)) != len(uids) or min(uids) <= 0
            or player_uid in uids or player_uid <= 0 or player_cid <= 0):
        raise ValueError('Require distinct Robot UIDs and a separate owned player')
    samples = validated_samples(observation)
    requested = {*uids, player_uid}
    if not requested.issubset(set(observation.get('requested', []))):
        raise ValueError('The original observer did not request these users')
    traces = {uid: [next((row for row in sample['users'] if row['uid'] == uid), None)
                    for sample in samples] for uid in requested}
    player = traces[player_uid]
    player_unchanged = (all(row is not None and row['cid'] == player_cid
                            and row['state'] == 3 and row['movement'] == 5 for row in player)
                        and len({identity(row) for row in player if row}) == 1
                        and len({position(row) for row in player if row}) == 1)
    robots = {}
    for uid in uids:
        trace = traces[uid]
        rows = [row for row in trace if row]
        complete = len(rows) == len(samples)
        stable = bool(rows) and len({identity(row) for row in rows}) == 1
        town = bool(rows) and all(row['state'] == 3 for row in rows)
        moving = [i for i, row in enumerate(trace) if row and row['movement'] in DIRECTIONS]
        stopped = bool(moving) and any(row and row['movement'] == 5 for row in trace[moving[0] + 1:])
        consistent, advances = True, 0
        for previous, following in zip(trace, trace[1:]):
            if not previous or not following or previous['movement'] not in DIRECTIONS:
                continue
            if position(previous)[:2] != position(following)[:2]:
                continue
            dx, dy = following['x'] - previous['x'], following['y'] - previous['y']
            if not (dx or dy):
                continue
            sx, sy = DIRECTIONS[previous['movement']]
            if (sx == 0 and dx != 0 or sy == 0 and dy != 0 or dx * sx < 0 or dy * sy < 0):
                consistent = False
            else:
                advances += 1
        positions = len({position(row) for row in rows})
        observed = complete and stable and town and positions >= 3 and advances > 0 and stopped and consistent
        robots[str(uid)] = {'complete': complete, 'identity_stable': stable, 'town_state': town,
                            'positions': positions, 'moving_samples': len(moving),
                            'direction_consistent': consistent, 'advancing_pairs': advances,
                            'stop_after_motion': stopped, 'motion_observed': observed,
                            'first': rows[0] if rows else None, 'last': rows[-1] if rows else None}
    return {'motion_observed': player_unchanged and all(row['motion_observed'] for row in robots.values()),
            'player_unchanged': player_unchanged, 'robots': robots,
            'scope': 'Supplied original-ELF state and displacement only; natural appearance, Web/config causation, '
                     'new live execution, assets/recovery and full acceptance require separate evidence'}


def observe_destination(before, after, uids, village, area):
    if (not 1 <= len(uids) <= 5 or len(set(uids)) != len(uids) or min(uids) <= 0
            or type(village) is not int or not 1 <= village <= 255
            or type(area) is not int or not 0 <= area <= 255):
        raise ValueError('Require distinct positive UIDs and a real town destination')
    previous, following = validated_samples(before), validated_samples(after)
    elapsed = (datetime.fromisoformat(after['at']) - datetime.fromisoformat(before['at'])).total_seconds()
    if before['game_pid'] != after['game_pid'] or not 0 < elapsed <= 180:
        raise ValueError('Destination evidence must concern the same live game within 180 seconds')
    results = {}
    for uid in uids:
        old = next((row for row in previous[-1]['users'] if row['uid'] == uid), None)
        new = next((row for row in following[0]['users'] if row['uid'] == uid), None)
        end = next((row for row in following[-1]['users'] if row['uid'] == uid), None)
        results[str(uid)] = bool(old and new and end and identity(old) == identity(new) == identity(end)
                                 and old['state'] == new['state'] == end['state'] == 3
                                 and position(old)[:2] != (village, area)
                                 and position(new)[:2] == position(end)[:2] == (village, area))
    return {'destination_observed': bool(uids) and all(results.values()), 'robots': results,
            'destination': [village, area], 'elapsed_seconds': elapsed,
            'scope': 'Same actors observed on either side; configuration and follow-account rule require separate evidence'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--observation', required=True, type=Path)
    parser.add_argument('--before', type=Path)
    parser.add_argument('--uid', required=True, action='append', type=int)
    parser.add_argument('--player-uid', required=True, type=int)
    parser.add_argument('--player-cid', required=True, type=int)
    parser.add_argument('--village', type=int)
    parser.add_argument('--area', type=int)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    root = (args.workspace/'x/dnf-tool').resolve()
    paths = [args.observation, args.output, *([args.before] if args.before else [])]
    if any(not path.resolve().is_relative_to(root) for path in paths) or args.output.exists():
        parser.error('Use evidence under x/dnf-tool and a new output file')
    if args.before and (args.village is None or args.area is None):
        parser.error('Destination correlation requires village and area')
    for path in [args.observation, *([args.before] if args.before else [])]:
        if not path.is_file() or path.stat().st_size > 4*1024*1024:
            parser.error('Input observations must be existing bounded JSON files')
    observation = json.loads(args.observation.read_text(encoding='utf-8'))
    result = observe_motion(observation, args.uid, args.player_uid, args.player_cid)
    result['evidence'] = {str(path.resolve()): hashlib.sha256(path.read_bytes()).hexdigest()
                          for path in (args.observation, *([args.before] if args.before else []))}
    if args.before:
        before = json.loads(args.before.read_text(encoding='utf-8'))
        result['transition'] = observe_destination(before, observation, args.uid, args.village, args.area)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result['motion_observed'] and result.get('transition', {}).get('destination_observed', True) else 1


if __name__ == '__main__':
    raise SystemExit(main())
