"""Verify a bounded ordinary attachment increment and prepare its exact slot removal.

Offline inventory evidence only: no database writes, mail/UI assertions or new
live acceptance. Preserve all current bytes outside newly occupied owned slots.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import struct
import sys
import zlib

from inventory_fixture import SLOT_BYTES, unpack_inventory


def item_slots(plain, item_id):
    return [{'slot':offset//SLOT_BYTES, 'type':plain[offset+1],
             'quantity':struct.unpack_from('<I', plain, offset+7)[0]}
            for offset in range(0, len(plain), SLOT_BYTES)
            if struct.unpack_from('<I', plain, offset+2)[0] == item_id]


def remove_received_attachment(before, current, item_id, quantity):
    if any(type(value) is not int or not 0 < value <= 0xffffffff for value in (item_id, quantity)):
        raise ValueError('Require positive uint32 item and quantity')
    original, present = unpack_inventory(before), unpack_inventory(current)
    if len(original) != len(present) or item_slots(original, item_id):
        raise ValueError('Require equal inventory sizes and an initially absent ordinary item')
    received = item_slots(present, item_id)
    if (not received or any(row['type'] not in (2, 3) or row['quantity'] <= 0 for row in received)
            or sum(row['quantity'] for row in received) != quantity):
        raise ValueError('Received ordinary item increment is missing, duplicated or unexpected')
    cleaned = bytearray(present)
    for row in received:
        offset = row['slot'] * SLOT_BYTES
        if any(original[offset:offset+SLOT_BYTES]):
            raise ValueError('Received slot was not initially empty; refuse to overwrite another item')
        cleaned[offset:offset+SLOT_BYTES] = bytes(SLOT_BYTES)
    return current[:4] + zlib.compress(cleaned), received


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--before', required=True, type=Path, help='Raw compressed inventory before sending')
    parser.add_argument('--received', required=True, type=Path, help='Raw inventory after actual persistence')
    parser.add_argument('--restored', type=Path, help='Optional independent readback after actual restoration')
    parser.add_argument('--item-id', required=True, type=int)
    parser.add_argument('--quantity', required=True, type=int)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    evidence = args.workspace.resolve() / 'x/dnf-tool'
    paths = {key:path.resolve() for key,path in {'before':args.before, 'received':args.received,
             'restored':args.restored}.items() if path is not None}
    output = args.output.resolve()
    if output.exists() or not output.is_relative_to(evidence):
        parser.error('Use a fresh output under x/dnf-tool')
    if any(not path.is_relative_to(evidence) or path.stat().st_size > 2*1024*1024 for path in paths.values()):
        parser.error('Use bounded raw inventory evidence under x/dnf-tool')
    blobs = {key:path.read_bytes() for key,path in paths.items()}
    proposed, received = remove_received_attachment(blobs['before'], blobs['received'], args.item_id, args.quantity)
    if 'restored' in blobs and unpack_inventory(blobs['restored']) != unpack_inventory(proposed):
        raise ValueError('Restoration changed bytes beyond the exact received slots or retained an attachment')
    facts = {'at':datetime.now(timezone.utc).isoformat(), 'item_id':args.item_id, 'quantity':args.quantity,
             'received_slots':received, 'increment_verified':True,
             'restoration_verified':True if 'restored' in blobs else None,
             'preserved_current_bytes_outside_received_slots':True,
             'inputs':{key:{'path':str(paths[key]),'sha256':hashlib.sha256(blob).hexdigest()}
                       for key,blob in blobs.items()},
             'scope':'Offline inventory delta and optional independent restoration readback; '
                     'does not prove actual GM send, client claim, mail ownership, reentry or a new live run.'}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(facts, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(facts))
    return 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
