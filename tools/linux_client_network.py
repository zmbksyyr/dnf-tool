"""Set reachable client-facing addresses in the owned Linux acceptance copy."""
import argparse
from datetime import datetime, timezone
import ipaddress
import hashlib
import json
from pathlib import Path
import re

from linux_session import isolated_root, owned_services
from runtime_context import file_hash


def client_facing_config(before, address):
    address = ipaddress.IPv4Address(address)
    if address.is_loopback or address.is_unspecified or address.is_multicast:
        raise ValueError("Use the reachable Linux IPv4 address")
    pattern = rb"(?m)^([ \t]*)(stun_ip|relay_ip)([ \t]*=[ \t]*)([^\s\r\n]+)"
    matches = list(re.finditer(pattern, before))
    if [match[2] for match in matches].count(b"stun_ip") != 3 or [match[2] for match in matches].count(b"relay_ip") != 1:
        raise ValueError("Expected exactly three STUN addresses and one relay address")
    after = re.sub(pattern, lambda match: match[1] + match[2] + match[3] + str(address).encode("ascii"), before)
    if after == before:
        raise ValueError("Client-facing addresses already match; no fixture change is needed")
    return after


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("apply", "restore"))
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--record", required=True, type=Path)
    parser.add_argument("--address")
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    record = args.record.resolve()
    output = workspace / "x/dnf-tool"
    if not record.is_relative_to(output) or record.suffix != ".json":
        raise ValueError("Keep the network fixture receipt under x/dnf-tool")
    state_path = output / "sessions/linux/state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    root = isolated_root(state["root"])
    if any(p["exe"] == str(root / "home/neople/game/df_game_r") for p in owned_services(root)):
        raise ValueError("Stop the owned game normally before changing its advertised addresses")
    config = root / "home/neople/game/cfg/siroco11.cfg"
    if not config.resolve().is_relative_to(root):
        raise ValueError("Configuration must belong to the independent Linux root")
    if args.action == "apply":
        address = ipaddress.IPv4Address(args.address or "")
        if record.exists() or record.with_suffix(".private.cfg").exists():
            raise ValueError("Use a new receipt; never overwrite an existing recovery point")
        before = config.read_bytes()
        after = client_facing_config(before, address)
        record.parent.mkdir(parents=True, exist_ok=True)
        backup = record.with_suffix(".private.cfg")
        backup.write_bytes(before)
        facts = {"at": datetime.now(timezone.utc).isoformat(), "status": "prepared", "config": str(config),
                 "address": str(address), "before_sha256": file_hash(config), "backup": str(backup),
                 "after_sha256": hashlib.sha256(after).hexdigest(),
                 "scope": "Client-facing STUN/relay routing only; ELF/PVF and internal service addresses unchanged"}
        record.write_text(json.dumps(facts, indent=2), encoding="utf-8")
        config.write_bytes(after)
        if file_hash(config) != facts["after_sha256"]:
            raise ValueError("Configuration write does not match the prepared receipt")
        facts.update(status="applied")
    else:
        facts = json.loads(record.read_text(encoding="utf-8"))
        if (facts["status"] not in ("prepared", "applied") or facts["config"] != str(config)
                or file_hash(config) not in (facts["before_sha256"], facts["after_sha256"])):
            raise ValueError("Refuse to restore an unrelated or subsequently changed configuration")
        backup = Path(facts["backup"])
        if not backup.resolve().is_relative_to(output) or file_hash(backup) != facts["before_sha256"]:
            raise ValueError("Recovery copy does not match its receipt")
        config.write_bytes(backup.read_bytes())
        if file_hash(config) != facts["before_sha256"]:
            raise ValueError("Restored configuration does not match its recovery point")
        facts.update(status="restored", restored_at=datetime.now(timezone.utc).isoformat())
    record.write_text(json.dumps(facts, indent=2), encoding="utf-8")
    state.setdefault("configuration_adjustments", []).append({"record": str(record), "status": facts["status"],
                                                               "config_sha256": file_hash(config)})
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: facts[key] for key in ("status", "config", "address", "before_sha256", "after_sha256")}))


if __name__ == "__main__":
    main()
