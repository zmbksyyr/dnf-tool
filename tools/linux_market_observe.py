"""Read owned Linux auction/point process identities and their listening ports."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import socket
import subprocess

from linux_session import isolated_root, owned_services, runtime_facts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--iteminfo-backup-dir", type=Path,
                        help="Save the three private ItemInfo files and independent empty-stock counts")
    args = parser.parse_args()
    state = json.loads((args.workspace / "x/dnf-tool/sessions/linux/state.json").read_text(encoding="utf-8"))
    runtime = runtime_facts(args.workspace, state)
    root = isolated_root(state["root"])
    processes = owned_services(root)
    services = {}
    for name, image, port in (("auction", "df_auction_r", 30803), ("point", "df_point_r", 30603)):
        binary = (root / "home/neople" / name / image).resolve(strict=True)
        pids = [row["pid"] for row in processes if Path(row["exe"]) == binary]
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                listening = True
        except OSError:
            listening = False
        services[name] = {"bin": str(binary), "pids": pids, "port": port, "listening": listening,
                          "process_roots": [row["process_root"] for row in processes if row["pid"] in pids]}
    facts = {"checked_at": datetime.now(timezone.utc).isoformat(),
             "game_pid": runtime["game_pid"], "services": services}
    if args.iteminfo_backup_dir:
        folder = args.iteminfo_backup_dir.resolve()
        if not folder.is_relative_to((args.workspace / "x/dnf-tool").resolve()):
            raise ValueError("Keep ItemInfo evidence inside x/dnf-tool")
        folder.mkdir(parents=True, exist_ok=False)
        facts["iteminfo"] = []
        for name, path in (("auction", root / "home/neople/auction/iteminfo.dat"),
                           ("point", root / "home/neople/point/iteminfo.dat"),
                           ("source", Path("/root/dnf-tool/robot-runtime/config/pvf/iteminfo.dat"))):
            data = path.read_bytes()
            backup = folder / (name + ".dat")
            shutil.copy2(path, backup)
            if backup.read_bytes() != data:
                raise ValueError("ItemInfo backup differs from source")
            facts["iteminfo"].append({"name": name, "path": str(path), "backup": str(backup),
                                      "sha256": hashlib.sha256(data).hexdigest(),
                                      "size": len(data), "mode": path.stat().st_mode & 0o777})
        sql = ("SELECT @@datadir; SELECT COUNT(*) FROM taiwan_cain_auction_gold.auction_main;"
               " SELECT COUNT(*) FROM taiwan_cain_auction_cera.auction_main;")
        result = subprocess.run(["/opt/mysql57/bin/mysql", "--no-defaults", "--user=root",
                                 "--protocol=SOCKET", "--socket=" + str(root.parent / "mysql/mysql.sock"),
                                 "--batch", "--skip-column-names", "--execute", sql],
                                capture_output=True, check=True, timeout=10)
        lines = result.stdout.decode().splitlines()
        if len(lines) != 3 or Path(lines[0]).resolve() != (root.parent / "mysql/data").resolve():
            raise ValueError("Unexpected market database identity or result")
        facts["stock_counts"] = {"auction": int(lines[1]), "point": int(lines[2])}
        (folder / "snapshot.json").write_text(json.dumps(facts, indent=2), encoding="utf-8")
    print(json.dumps(facts, indent=2))


if __name__ == "__main__":
    main()
