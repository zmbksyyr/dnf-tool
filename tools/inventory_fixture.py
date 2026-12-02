"""Inspect and repair explicitly selected invalid inventory slots in the owned Linux fixture."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import zlib

from linux_session import isolated_root, owned_services


SLOT_BYTES = 61


def unpack_inventory(blob):
    if len(blob) < 6:
        raise ValueError("Inventory blob is truncated")
    expected = struct.unpack_from("<I", blob)[0]
    if not expected or expected > 1024 * 1024 or expected % SLOT_BYTES:
        raise ValueError("Unexpected inventory length header")
    stream = zlib.decompressobj()
    plain = stream.decompress(blob[4:], expected + 1)
    if len(plain) != expected or not stream.eof or stream.unused_data or stream.unconsumed_tail:
        raise ValueError("Inventory compressed payload does not match its header")
    return plain


def occupied(plain):
    result = []
    for offset in range(0, len(plain), SLOT_BYTES):
        item = plain[offset:offset + SLOT_BYTES]
        code = int.from_bytes(item[2:6], "little")
        if code:
            result.append({"slot": offset // SLOT_BYTES, "type": item[1], "id": code})
    return result


def remove_slots(blob, selected, known_ids):
    original = unpack_inventory(blob)
    plain = bytearray(original)
    if not selected:
        raise ValueError("Select explicit slot:expected_id pairs")
    for slot, code in selected.items():
        if slot < 0 or slot >= len(plain) // SLOT_BYTES or code <= 0:
            raise ValueError("Invalid slot or item identifier")
        offset = slot * SLOT_BYTES
        actual = int.from_bytes(plain[offset + 2:offset + 6], "little")
        if actual != code:
            raise ValueError("Selected slot no longer contains the expected item")
        if code in known_ids:
            raise ValueError("Refuse to remove a PVF catalog item as an invalid fixture")
        plain[offset:offset + SLOT_BYTES] = bytes(SLOT_BYTES)
    changed = [i for i in range(len(plain) // SLOT_BYTES)
               if original[i * SLOT_BYTES:(i + 1) * SLOT_BYTES] != plain[i * SLOT_BYTES:(i + 1) * SLOT_BYTES]]
    if set(changed) != set(selected):
        raise ValueError("Inventory changes do not match the selected slots")
    return blob[:4] + zlib.compress(plain)


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def linux_client(workspace, writing):
    if os.name != "posix":
        raise ValueError("Run this fixture operation in the existing Linux environment")
    state = json.loads((workspace / "x/dnf-tool/sessions/linux/state.json").read_text(encoding="utf-8"))
    root = isolated_root(state["root"])
    mysql = state["mysql"]
    database_root = root.parent / "mysql"
    if Path(mysql["root"]) != database_root or Path(mysql["config"]) != database_root / "server.cnf":
        raise ValueError("Unexpected fixture database location")
    proc = Path("/proc") / str(int(mysql["pid"]))
    if ((proc / "exe").resolve(strict=True) != Path("/opt/mysql57/bin/mysqld")
            or ("--defaults-file=" + mysql["config"]).encode() not in (proc / "cmdline").read_bytes().split(b"\0")):
        raise ValueError("Database process does not belong to the isolated fixture")
    if writing and owned_services(root):
        raise ValueError("Stop the owned game services normally before changing fixture inventory")
    return ["/opt/mysql57/bin/mysql", "--no-defaults", "--protocol=SOCKET", "--user=root",
            "--socket=" + str(database_root / "mysql.sock"), "--batch", "--skip-column-names"], root


def query(client, sql, errors):
    with errors.open("ab") as stream:
        result = subprocess.run(client, input=sql.encode("ascii"), stdout=subprocess.PIPE, stderr=stream)
    if result.returncode:
        raise RuntimeError("Fixture database operation failed; inspect its private error file")
    return result.stdout.decode("ascii").strip()


def read_blob(client, charac_no, errors):
    result = query(client, f"SELECT HEX(inventory) FROM taiwan_cain_2nd.inventory WHERE charac_no={charac_no};", errors)
    if not result or result == "NULL" or "\n" in result:
        raise ValueError("Expected exactly one inventory row")
    return bytes.fromhex(result)


def replace_blob(client, charac_no, before, after, errors):
    result = query(client, f"UPDATE taiwan_cain_2nd.inventory SET inventory=0x{after.hex()} "
                   f"WHERE charac_no={charac_no} AND inventory=0x{before.hex()}; SELECT ROW_COUNT();", errors)
    if result != "1" or read_blob(client, charac_no, errors) != after:
        raise ValueError("Fixture inventory changed; replacement was not verified")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("inspect", "repair", "restore"))
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--charac-no", type=int)
    parser.add_argument("--remove", action="append", default=[], metavar="SLOT:EXPECTED_ID")
    parser.add_argument("--record", required=True, type=Path)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    record_path = args.record.resolve()
    if not record_path.is_relative_to(workspace / "x/dnf-tool"):
        raise ValueError("Keep fixture records under x/dnf-tool")
    record_path.parent.mkdir(parents=True, exist_ok=True)
    errors = record_path.with_suffix(".private.stderr.txt")
    client, root = linux_client(workspace, args.action != "inspect")
    now = datetime.now(timezone.utc).isoformat()
    if args.action == "restore":
        record = json.loads(record_path.read_text(encoding="utf-8"))
        if record["root"] != str(root) or record["status"] not in ("applied", "prepared"):
            raise ValueError("This record does not describe an applied repair of this fixture")
        before, after = bytes.fromhex(record["before_hex"]), bytes.fromhex(record["after_hex"])
        if digest(before) != record["before_sha256"] or digest(after) != record["after_sha256"]:
            raise ValueError("Fixture backup integrity check failed")
        replace_blob(client, record["charac_no"], after, before, errors)
        record.update(status="restored", restored_at=now)
    else:
        if args.charac_no is None or args.charac_no <= 0 or record_path.exists():
            raise ValueError("Select a positive character number and a new record path")
        blob = read_blob(client, args.charac_no, errors)
        record = {"at": now, "root": str(root), "charac_no": args.charac_no,
                  "before_sha256": digest(blob), "occupied_before": occupied(unpack_inventory(blob))}
        if args.action == "inspect":
            record["status"] = "inspected"
        else:
            catalog = workspace / "x/dnf-tool/sessions/windows/instance/robot/pvf"
            manifest = json.loads((catalog / "pvf_manifest.json").read_text(encoding="utf-8"))
            pvf = root / "home/neople/game/Script.pvf"
            pvf_hash = hashlib.md5()
            with pvf.open("rb") as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    pvf_hash.update(block)
            if manifest["size"] != pvf.stat().st_size or manifest["md5"] != pvf_hash.hexdigest():
                raise ValueError("Inventory catalogs do not match the running fixture PVF")
            ids = set()
            for name in ("equipment_catalog.json", "stackable_catalog.json"):
                ids.update(item["id"] for item in json.loads((catalog / name).read_text(encoding="utf-8")))
            selected = {}
            for value in args.remove:
                slot, code = map(int, value.split(":"))
                if slot in selected:
                    raise ValueError("A removal slot was specified twice")
                selected[slot] = code
            after = remove_slots(blob, selected, ids)
            record.update(status="prepared", before_hex=blob.hex(), after_hex=after.hex(),
                          after_sha256=digest(after), occupied_after=occupied(unpack_inventory(after)),
                          removed=selected, pvf_md5=manifest["md5"])
            # Save the exact original compressed bytes before any database write.
            record_path.write_text(json.dumps(record, indent=2), encoding="utf-8")
            replace_blob(client, args.charac_no, blob, after, errors)
            record.update(status="applied", applied_at=now)
    record_path.write_text(json.dumps(record, indent=2), encoding="utf-8")
    if args.action != "inspect":
        state_path = workspace / "x/dnf-tool/sessions/linux/state.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        state.setdefault("database_adjustments", []).append({
            "at": now, "record": str(record_path), "status": record["status"],
            "charac_no": record["charac_no"], "before_sha256": record["before_sha256"],
            "after_sha256": record["after_sha256"]})
        state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    print(json.dumps({key: record[key] for key in ("status", "charac_no", "before_sha256", "after_sha256", "removed", "occupied_before", "occupied_after") if key in record}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
