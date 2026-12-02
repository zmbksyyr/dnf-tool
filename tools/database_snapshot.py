"""Export owned Windows game databases and restore the same snapshot on Linux."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import socket
import time

from runtime_context import file_hash, windows_session


def sql_literal(text):
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"


def export_access(workspace, folder):
    state = json.loads((workspace / "x/dnf-tool/sessions/windows/state.json").read_text(encoding="utf-8"))
    if os.name != "nt" or state["phase"] != "stopped":
        raise ValueError("Export access only from the normally stopped owned Windows instance")
    output = folder / "access.private.sql"
    if output.exists():
        raise ValueError("Access snapshot already exists; reuse it")
    instance = Path(state["instance"])
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 3307))
    defaults = "--defaults-extra-file=" + str(instance / "client.private.cnf")
    client = [str(instance / "mysql/bin/mysql.exe"), defaults, "--protocol=TCP", "--host=127.0.0.1", "--port=3307",
              "--batch", "--skip-column-names", "--raw"]
    admin = [str(instance / "mysql/bin/mysqladmin.exe"), defaults, "--protocol=TCP", "--host=127.0.0.1", "--port=3307"]
    process = None
    with (folder / "access-export.private.log").open("ab") as log:
        try:
            process = subprocess.Popen([str(instance / "mysql/bin/mysqld.exe"),
                                        "--defaults-file=" + str(instance / "server.cnf"),
                                        "--basedir=" + str(instance / "mysql"), "--datadir=" + str(instance / "data"),
                                        "--port=3307", "--pid-file=" + str(folder / "access-export.pid"),
                                        "--log-error=" + str(folder / "access-export.private.error.log")],
                                       stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
            (folder / "access-export-process.json").write_text(json.dumps({"pid": process.pid,
                "executable": str(instance / "mysql/bin/mysqld.exe"), "port": 3307}), encoding="utf-8")
            deadline = time.monotonic() + 60
            while subprocess.run(admin + ["ping"], stdout=log, stderr=log).returncode:
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError("Private Windows access export database did not become ready")
                time.sleep(0.2)
            query = "SELECT User,Host,plugin,authentication_string FROM mysql.user WHERE User IN ('dnf_game','dnf_bridge','dnf_frida','game') ORDER BY User,Host"
            rows = subprocess.check_output(client + ["-e", query], stderr=log).decode("utf-8").splitlines()
            sql, names = [], set()
            for row in rows:
                user, host, plugin, hashed = row.split("\t")
                if plugin != "mysql_native_password":
                    raise ValueError("Unsupported access snapshot authentication plugin")
                account = sql_literal(user) + "@" + sql_literal(host)
                sql += ["CREATE USER IF NOT EXISTS " + account + " IDENTIFIED WITH mysql_native_password AS " + sql_literal(hashed) + ";",
                        "ALTER USER " + account + " IDENTIFIED WITH mysql_native_password AS " + sql_literal(hashed) + ";",
                        "REVOKE ALL PRIVILEGES, GRANT OPTION FROM " + account + ";"]
                grants = subprocess.check_output(client + ["-e", "SHOW GRANTS FOR " + account], stderr=log).decode("utf-8")
                sql.extend(line.rstrip(";") + ";" for line in grants.splitlines())
                names.add(user)
            if names != {"dnf_game", "dnf_bridge", "dnf_frida", "game"}:
                raise ValueError("Application access snapshot is incomplete")
            output.write_text("\n".join(sql) + "\n", encoding="utf-8")
            return {"sha256": file_hash(output), "accounts": len(rows)}
        finally:
            if process and process.poll() is None:
                subprocess.run(admin + ["shutdown"], stdout=log, stderr=log, check=True)
                process.wait(timeout=120)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("export", "export-access", "restore-linux", "restore-access-linux"))
    parser.add_argument("--workspace", required=True, type=Path)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    folder = workspace / "x/dnf-tool/fixtures/database"
    folder.mkdir(parents=True, exist_ok=True)
    dump, receipt = folder / "game.private.sql", folder / "snapshot.json"
    if args.action == "export-access":
        result = export_access(workspace, folder)
        record = json.loads(receipt.read_text(encoding="utf-8"))
        record["access"] = result
        receipt.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(result))
        return 0
    if args.action == "export":
        if os.name != "nt":
            raise ValueError("Export the owned Windows instance on Windows")
        if dump.exists() or receipt.exists():
            raise ValueError("Snapshot already exists; preserve it and choose an explicit new fixture before replacing")
        runtime = windows_session(workspace)
        instance = Path(runtime["instance"])
        defaults = "--defaults-extra-file=" + str(instance / "client.private.cnf")
        client = instance / "mysql/bin/mysql.exe"
        databases = subprocess.check_output([str(client), defaults, "--batch", "--skip-column-names",
                                            "-e", "SHOW DATABASES"], text=True, encoding="utf-8").splitlines()
        databases = sorted(set(databases) - {"information_schema", "performance_schema", "mysql", "sys"})
        if not {"d_taiwan", "taiwan_cain", "taiwan_cain_2nd"}.issubset(databases):
            raise ValueError("Expected game databases are missing")
        command = [str(instance / "mysql/bin/mysqldump.exe"), defaults, "--lock-all-tables", "--routines",
                   "--events", "--triggers", "--hex-blob", "--set-gtid-purged=OFF", "--databases", *databases]
        with dump.open("wb") as output, (folder / "export.private.stderr.txt").open("wb") as errors:
            subprocess.run(command, stdout=output, stderr=errors, check=True)
        record = {"exported_at": datetime.now(timezone.utc).isoformat(), "runtime": runtime,
                  "databases": databases, "bytes": dump.stat().st_size, "sha256": file_hash(dump),
                  "scope": "Locked logical snapshot of independent game databases; no system accounts exported"}
        receipt.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        record = json.loads(receipt.read_text(encoding="utf-8"))
        if file_hash(dump) != record["sha256"]:
            raise ValueError("Database snapshot identity changed")
        state_path = workspace / "x/dnf-tool/sessions/linux/state.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        mysql = state["mysql"]
        if mysql.get("phase") != "running":
            raise ValueError("Start the independent Linux database first")
        pid = mysql["pid"]
        if not Path(f"/proc/{pid}/exe").exists():
            raise ValueError("Recorded Linux database process is missing")
        # Confirm both executable and datadir; a PID alone does not prove ownership.
        executable = Path(f"/proc/{pid}/exe").resolve(strict=True)
        command_line = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        if executable != Path("/opt/mysql57/bin/mysqld") or ("--defaults-file=" + mysql["config"]).encode() not in command_line:
            raise ValueError("Recorded process does not own the private Linux database")
        if args.action == "restore-linux" and mysql.get("snapshot_sha256"):
            raise ValueError("Database already restored; reuse its recorded baseline")
        client = ["/opt/mysql57/bin/mysql", "--no-defaults", "--protocol=SOCKET", "--user=root",
                  "--socket=" + str(Path(mysql["root"]) / "mysql.sock")]
        if args.action == "restore-access-linux":
            access = folder / "access.private.sql"
            if file_hash(access) != record["access"]["sha256"]:
                raise ValueError("Access snapshot identity changed")
            with access.open("rb") as source, (folder / "access-restore-linux.private.log").open("ab") as errors:
                subprocess.run(client, stdin=source, stdout=subprocess.DEVNULL, stderr=errors, check=True)
            mysql["access_sha256"] = record["access"]["sha256"]
            state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
            print(json.dumps({"action": args.action, "accounts": record["access"]["accounts"],
                              "sha256": mysql["access_sha256"]}))
            return 0
        with dump.open("rb") as source, (folder / "restore-linux.private.stderr.txt").open("wb") as errors:
            subprocess.run(client, stdin=source, stdout=subprocess.DEVNULL, stderr=errors, check=True)
        mysql.update(snapshot_sha256=record["sha256"], restored_at=datetime.now(timezone.utc).isoformat())
        state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"action": args.action, "snapshot_sha256": record["sha256"],
                      "bytes": record["bytes"], "databases": record["databases"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
