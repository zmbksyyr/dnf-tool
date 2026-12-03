"""Read captured relay motion/state/resource fields; no automatic business acceptance."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import socket
import struct


def checksum(payload):
    value = 0xffffffff
    for byte in payload:
        value ^= byte
        for _ in range(8):
            value = (value >> 1) ^ (0x4db89129 if value & 1 else 0)
    result = bytearray(struct.pack('<I', value ^ 0xffffffff))
    result[0] ^= result[1] ^ result[2] ^ result[3] ^ 0x18
    return bytes(result)


def reassemble(parts):
    """Reject gaps and conflicting retransmissions, retaining packet times."""
    start = min(parts)
    stream, stamps = bytearray(), []
    for sequence, (stamp, piece) in sorted(parts.items()):
        offset = sequence - start
        if offset > len(stream):
            raise ValueError('TCP gap; capture cannot establish a complete stream')
        overlap = min(len(piece), len(stream) - offset)
        if stream[offset:offset + overlap] != piece[:overlap]:
            raise ValueError('Conflicting TCP retransmission')
        if overlap < len(piece):
            stamps.append((len(stream), stamp))
            stream.extend(piece[overlap:])
    return stream, stamps


def tcp_flows(raw, relay_port):
    variants = {b'\xd4\xc3\xb2\xa1': 1e6, b'\x4d\x3c\xb2\xa1': 1e9}
    if len(raw) < 24 or raw[:4] not in variants:
        raise ValueError('Use a little-endian classic PCAP')
    scale = variants[raw[:4]]
    link = struct.unpack_from('<I', raw, 20)[0]
    header = {276: 20, 113: 16, 1: 14}.get(link)
    if header is None:
        raise ValueError('Unsupported PCAP link type')
    position, flows = 24, defaultdict(dict)
    while position < len(raw):
        if len(raw) - position < 16:
            raise ValueError('Truncated PCAP packet header')
        seconds, fraction, size, original = struct.unpack_from('<IIII', raw, position)
        position += 16
        if size != original or size > len(raw) - position:
            raise ValueError('Truncated packet; capture with full snap length')
        packet = raw[position:position + size]
        position += size
        ip = packet[header:]
        if len(ip) < 20 or ip[0] >> 4 != 4 or ip[9] != 6:
            continue
        ip_size = struct.unpack_from('!H', ip, 2)[0]
        ip_header = (ip[0] & 15) * 4
        if ip_header < 20 or not ip_header <= ip_size <= len(ip):
            raise ValueError('Invalid IPv4 length')
        if struct.unpack_from('!H', ip, 6)[0] & 0x3fff:
            raise ValueError('Fragmented IPv4 capture is unsupported')
        tcp = ip[ip_header:ip_size]
        if len(tcp) < 20:
            raise ValueError('Truncated TCP header')
        source, destination, sequence = struct.unpack_from('!HHI', tcp)
        tcp_header = (tcp[12] >> 4) * 4
        if not 20 <= tcp_header <= len(tcp):
            raise ValueError('Invalid TCP length')
        payload = tcp[tcp_header:]
        # Decode each original submission once, not its relay-forwarded copy.
        if destination != relay_port or not payload:
            continue
        key = (socket.inet_ntoa(ip[12:16]), source, socket.inet_ntoa(ip[16:20]), destination)
        parts = flows[key]
        stamp = seconds + fraction / scale
        if sequence in parts:
            previous = parts[sequence][1]
            if previous[:len(payload)] != payload[:len(previous)]:
                raise ValueError('Conflicting TCP retransmission')
            if len(previous) >= len(payload):
                continue
        parts[sequence] = stamp, payload
    return flows


def frame_bodies(payload):
    position = 0
    while position < len(payload):
        kind = payload[position]
        if kind == 0:
            size = 8
        elif kind in (1, 2) and len(payload) - position >= 9:
            size = 9 + struct.unpack_from('<H', payload, position + 5)[0]
        else:
            raise ValueError('Invalid transport frame')
        if size > len(payload) - position:
            raise ValueError('Incomplete transport frame')
        frame = payload[position:position + size]
        position += size
        if kind == 0:
            continue
        sequence = struct.unpack_from('<I', frame, 1)[0]
        pending = frame[9:]
        if kind == 2:
            yield kind, sequence, pending
        else:
            while pending:
                if len(pending) < 2:
                    raise ValueError('Incomplete reliable body length')
                size = struct.unpack_from('<H', pending)[0]
                if size == 0 or size + 2 > len(pending):
                    raise ValueError('Incomplete reliable body')
                yield kind, sequence, pending[2:2 + size]
                pending = pending[2 + size:]


def motion_fields(payload):
    if not payload or payload[0] == 0:
        raise ValueError('Empty motion record')
    position, records = 1, []
    for _ in range(payload[0]):
        header = payload[position:position + 14]
        if len(header) != 14:
            raise ValueError('Incomplete motion header')
        position += 14
        modes = int.from_bytes(header[11:14], 'little')
        record = {'actor': header[:4].hex(), 'controller': header[4:8].hex(),
                  'flags': header[8:11].hex(), 'modes': hex(modes), 'values': {}, 'speed': {}}
        for group in (9, 6, 3, 0):
            for field in range(group, group + 3):
                if modes >> (field * 2) & 3:
                    continue
                if len(payload) - position < 4:
                    raise ValueError('Incomplete motion field')
                value = struct.unpack_from('<f' if field >= 9 else '<I', payload, position)[0]
                position += 4
                if field >= 9 and not math.isfinite(value):
                    raise ValueError('Non-finite motion position')
                record['values'][str(field)] = value
        for field in (6, 7):
            mode = modes >> (field * 2) & 3
            value = (struct.unpack('<f', struct.pack('<I', record['values'][str(field)]))[0]
                     if mode == 0 else 0.0 if mode == 1 else None)
            if value is not None and not math.isfinite(value):
                raise ValueError('Non-finite motion velocity')
            record['speed'][str(field)] = value
        records.append(record)
    if position != len(payload):
        raise ValueError('Trailing motion bytes')
    return records


def resource_fields(command, payload):
    sizes = {12: 16, 13: 8, 20: 44, 25: 11}
    if command not in sizes or len(payload) != sizes[command]:
        raise ValueError('Invalid resource body length')
    hp = command in (12, 20)
    actor_offset = 4 if command == 20 else 0
    value_offset = 30 if command == 20 else 6 if command == 25 else 4
    value = struct.unpack_from('<i', payload, value_offset)[0]
    if not hp and value < 0:
        raise ValueError('Wrapped negative MP is not a valid resource observation')
    result = {'actor': payload[actor_offset:actor_offset + 4].hex(), 'hp' if hp else 'mp': value}
    if command == 25:
        result.update(skill=payload[4], level=payload[5])
    if command == 20:
        result['attacker'] = payload[:4].hex()
    return result


def decode_capture(raw, relay_port=7200):
    rows, counts, flows = [], Counter(), []
    for key, parts in tcp_flows(raw, relay_port).items():
        stream, stamps = reassemble(parts)
        position, stamp_index, packets = 0, 0, 0
        while position < len(stream):
            if len(stream) - position < 12:
                raise ValueError('Incomplete relay header; begin capture at a packet boundary')
            kind, size, source, destination = struct.unpack_from('<HHII', stream, position)
            if kind not in (0, 1, 2, 3) or not 12 <= size <= 4096 or position + size > len(stream):
                raise ValueError('Invalid or incomplete relay packet')
            while stamp_index + 1 < len(stamps) and stamps[stamp_index + 1][0] <= position:
                stamp_index += 1
            stamp = stamps[stamp_index][1]
            payload = stream[position + 12:position + size]
            position += size
            packets += 1
            if kind not in (1, 3):
                continue
            for frame_kind, sequence, body in frame_bodies(payload):
                if len(body) < 7:
                    continue
                command = struct.unpack_from('<H', body, 1)[0]
                counts[f'{source}:{command}'] += 1
                if command not in (4, 5, 12, 13, 20, 25):
                    continue
                plain = bytes(value ^ 0x7e for value in body[7:])
                check = checksum(plain)
                if body[0] not in (1, 2) or body[3] != check[0] or body[0] == 1 and body[3:7] != check:
                    raise ValueError('Motion/state/resource checksum mismatch')
                row = {'timestamp': stamp, 'at': datetime.fromtimestamp(stamp, timezone.utc).isoformat(),
                       'src': source, 'dst': destination, 'kind': frame_kind, 'sequence': sequence,
                       'command': command, 'body_hex': body.hex(), 'plain_hex': plain.hex()}
                if command == 4:
                    row['motion'] = motion_fields(plain)
                elif command == 5:
                    if len(plain) < 9 or len(plain) != 9 + struct.unpack_from('<H', plain, 5)[0]:
                        raise ValueError('Invalid state body')
                    row.update(actor=plain[:4].hex(), state=plain[4])
                else:
                    row.update(resource_fields(command, plain))
                rows.append(row)
        flows.append({'flow': key, 'segments': len(parts), 'bytes': len(stream), 'relay_packets': packets})
    if not rows:
        raise ValueError('No validated motion/state/resource records in this capture')
    rows.sort(key=lambda row: row['timestamp'])
    return {'flows': flows, 'counts': dict(counts), 'rows': rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--pcap', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    root = args.workspace.resolve() / 'x/dnf-tool'
    if not args.pcap.resolve().is_relative_to(root) or not args.output.resolve().is_relative_to(root) or args.output.exists():
        parser.error('Use an owned capture and fresh output under x/dnf-tool')
    if args.pcap.stat().st_size > 64 * 1024 * 1024:
        parser.error('Use a bounded capture of at most 64 MiB')
    raw = args.pcap.read_bytes()
    result = decode_capture(raw)
    result.update(source=str(args.pcap), source_sha256=hashlib.sha256(raw).hexdigest(),
                  at=datetime.now(timezone.utc).isoformat(),
                  scope='CRC-checked relay TCP motion/state/resource records; requires separate real visual/business observation')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'records': len(result['rows']), 'flows': len(result['flows']), 'output': str(args.output)}))


if __name__ == '__main__':
    main()
