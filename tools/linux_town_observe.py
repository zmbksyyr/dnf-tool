"""Read the original Linux ELF's town users without pausing or calling game code."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import struct
import time

from linux_session import isolated_root, runtime_facts


ELF_SHA256 = 'da417c5e65918f655afcddb6edfdaf2fa1e77b2f208e5aa397f021fa23b79979'
# Original ELF: G_GameWorld -> inst_ptr; find_user_from_world_byaccid_loop;
# get_acc_id/get_unique_id/get_state; getCurCharacVill/get_area/set_position.
WORLD_POINTER = 0x093FA7D4


def town_users(read, requested):
    """A bounded libstdc++ i386 user map walk; reject stale or corrupt samples."""
    def uint(address):
        return struct.unpack('<I', read(address, 4))[0]

    world = uint(WORLD_POINTER)
    if not world:
        raise ValueError('Original game world is not initialized')
    header = world + 0x138
    before = read(header, 20)
    _, root, _, _, count = struct.unpack('<IIIII', before)
    if count > 1000:
        raise ValueError('User map exceeds the bounded observer profile')
    pending, visited, rows, identities = [root] if root else [], set(), [], set()
    while pending:
        node = pending.pop()
        if node in visited or len(visited) >= count:
            raise ValueError('Cyclic or concurrently changed user map')
        visited.add(node)
        raw = read(node, 24)
        left, right = struct.unpack_from('<II', raw, 8)
        unique_id = struct.unpack_from('<H', raw, 16)[0]
        user = struct.unpack_from('<I', raw, 20)[0]
        if left:
            pending.append(left)
        if right:
            pending.append(right)
        uid = uint(user + 0x704AC)
        actual_unique = struct.unpack('<H', read(user + 0x704A8, 2))[0]
        if unique_id != actual_unique or uid in identities:
            raise ValueError('User identity no longer matches the original map')
        identities.add(uid)
        if uid not in requested:
            continue
        charac = uint(user + 0x10)
        if not charac:
            raise ValueError('Requested user has no active character')
        x, y, movement = struct.unpack('<HHB', read(user + 0x8CFFC, 5))
        row = {'uid': uid, 'cid': uint(charac), 'unique_id': unique_id, 'user_pointer': hex(user),
               'village': read(charac + 0x22, 1)[0], 'area': uint(user + 0x8CFBC),
               'x': x, 'y': y, 'movement': movement, 'state': uint(user + 0x8CFC4)}
        rows.append(row)
        if uid != uint(user + 0x704AC) or actual_unique != struct.unpack('<H', read(user + 0x704A8, 2))[0]:
            raise ValueError('Requested user changed during sampling')
    if len(visited) != count or read(header, 20) != before or uint(WORLD_POINTER) != world:
        raise ValueError('User map changed during observation; sample is invalid')
    return sorted(rows, key=lambda row: row['uid'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--uid', required=True, type=int, action='append')
    parser.add_argument('--samples', type=int, default=1)
    parser.add_argument('--interval', type=float, default=.2)
    args = parser.parse_args()
    if not 1 <= len(set(args.uid)) <= 6 or min(args.uid) <= 0:
        parser.error('Use one to six positive account UIDs')
    if not 1<=args.samples<=100 or not .05<=args.interval<=1 or args.samples*args.interval>20:
        parser.error('Use one to 100 samples and at most 20 seconds')
    state = json.loads((args.workspace / 'x/dnf-tool/sessions/linux/state.json').read_text(encoding='utf-8'))
    runtime = runtime_facts(args.workspace, state)
    if runtime['game_sha256'] != ELF_SHA256:
        raise ValueError('Town layout is supported only for the verified original ELF')
    executable = isolated_root(runtime['server_root']) / 'home/neople/game/df_game_r'
    pid = runtime['game_pid']
    process = Path('/proc') / str(pid)
    if (process / 'exe').resolve(strict=True) != executable:
        raise ValueError('Original game ownership changed')
    stat_before = (process / 'stat').read_text().rsplit(')', 1)[1].split()[19]
    with (process / 'mem').open('rb', buffering=0) as memory:
        def read(address, size):
            if not 0x10000 <= address <= 0xFFFFFFFF - size or not 1 <= size <= 64:
                raise ValueError('Out-of-bounds original-game read')
            value = os.pread(memory.fileno(), size, address)
            if len(value) != size:
                raise ValueError('Incomplete original-game read')
            return value
        samples=[]
        started=time.monotonic()
        for index in range(args.samples):
            rows = town_users(read, set(args.uid))
            samples.append({'seconds':time.monotonic()-started,'users':rows})
            if index+1<args.samples:
                time.sleep(args.interval)
    if stat_before != (process / 'stat').read_text().rsplit(')', 1)[1].split()[19]:
        raise ValueError('Original game process identity changed')
    print(json.dumps({'at': datetime.now(timezone.utc).isoformat(), 'game_pid': pid,
                      'game_sha256': ELF_SHA256, 'requested': sorted(set(args.uid)), 'users': rows, 'samples':samples,
                      'scope': 'Read-only original-ELF town state; not movement quality or chat receipt'}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
