"""Read owned Linux auction/point process identities and their listening ports."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import socket

from linux_session import isolated_root, owned_services, runtime_facts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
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
        services[name] = {"bin": str(binary), "pids": pids, "port": port, "listening": listening}
    print(json.dumps({"checked_at": datetime.now(timezone.utc).isoformat(),
                      "game_pid": runtime["game_pid"], "services": services}, indent=2))


if __name__ == "__main__":
    main()
