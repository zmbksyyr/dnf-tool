"""Install or restore the GUI-exported GM bridge in the owned Linux game copy."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess

from inventory_fixture import linux_client, query
from linux_session import isolated_root, owned_services


TABLES = {f"dnf_gm_{kind}_v{version}" for version in range(1, 12) for kind in ("hosts", "online")} | {"dnf_gm_event_hosts_v1"}
RELATIVE_FILES = ("dp2/df_game_r.lua", "dp2/dnf-gm-online.lua", "dp2/gm-online.private.json")


def digest(value):
    return hashlib.sha256(value).hexdigest()


def restore_allowed(actual, before, after):
    return actual == before or actual == after


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("apply", "probe", "restore"))
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--record", required=True, type=Path)
    parser.add_argument("--export-directory", type=Path)
    args = parser.parse_args()
    workspace, record_path = args.workspace.resolve(), args.record.resolve()
    if not record_path.is_relative_to(workspace / "x/dnf-tool"):
        parser.error("Keep the fixture record under this workspace's x/dnf-tool")
    record_path.parent.mkdir(parents=True, exist_ok=True)
    state_path = workspace / "x/dnf-tool/sessions/linux/state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    root = isolated_root(state["root"])
    client, database_root = linux_client(workspace, writing=False)
    assert database_root == root
    errors = record_path.with_suffix(".private.stderr.txt")

    def sql(text):
        return query(client, text, errors)

    def tables():
        result = sql("SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA='d_taiwan' AND LEFT(TABLE_NAME,7)='dnf_gm_' ORDER BY TABLE_NAME")
        return set(result.splitlines()) if result else set()

    def game_stopped():
        if any(row["exe"] == str(root / "home/neople/game/df_game_r") for row in owned_services(root)):
            raise ValueError("Normally stop the owned game before changing bridge files or tables")
        if sql("SELECT COUNT(*) FROM taiwan_login.login_account_3 WHERE login_status<>0") != "0":
            raise ValueError("An online account remains; preserve its state")

    def file_path(relative):
        result = root / relative
        if not result.resolve().is_relative_to(root):
            raise ValueError("Bridge file escaped the owned copy")
        return result

    now = datetime.now(timezone.utc).isoformat()
    if args.action == "apply":
        game_stopped()
        if record_path.exists() or args.export_directory is None:
            raise ValueError("Use a new receipt and an actual successful GUI export")
        export = args.export_directory.resolve(strict=True)
        exported = json.loads((export.parent / "facts.json").read_text(encoding="utf-8"))
        if not exported.get("passed") or not all(exported.get("checks", {}).values()):
            raise ValueError("The source GUI export did not pass")
        source = workspace / "src/dnf-gm"
        commit = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
        script = (export / "dnf-gm-online.lua").read_bytes()
        config = (export / "gm-online.private.json").read_bytes()
        if (exported["gm_binary"]["source_commit"] != commit or script != (source / "src/gm_bridge.lua").read_bytes()
                or digest(config) != exported["files"]["gm-online.private.json"]["sha256"]):
            raise ValueError("Export source/configuration identity changed")
        if tables():
            raise ValueError("This bootstrap fixture requires no existing GM bridge tables")
        startup = file_path(RELATIVE_FILES[0]).read_bytes()
        if b"dnf-gm-online.lua" in startup:
            raise ValueError("The existing entry already mentions the GM bridge")
        backup = record_path.parent / (record_path.stem + "-backup")
        backup.mkdir()
        record = {"status": "prepared", "created_at": now, "root": str(root), "source_commit": commit,
                  "export_facts": str(export.parent / "facts.json"), "files": [], "tables_before": []}
        contents = (startup + b"\n-- Temporary owned acceptance fixture; original entry is backed up.\n"
                    b"dofile('/dp2/dnf-gm-online.lua')\n", script, config)
        for index, (relative, content) in enumerate(zip(RELATIVE_FILES, contents)):
            target = file_path(relative)
            existed = target.exists()
            original = target.read_bytes() if existed else None
            saved = backup / str(index)
            if existed:
                saved.write_bytes(original)
                saved.chmod(0o600)
            record["files"].append({"relative": relative, "existed": existed,
                "before_sha256": digest(original) if existed else None, "after_sha256": digest(content),
                "backup": str(saved) if existed else None, "mode": target.stat().st_mode & 0o777 if existed else None})
        save(record_path, record)
        for row, content in zip(record["files"], contents):
            target = file_path(row["relative"])
            current = digest(target.read_bytes()) if target.exists() else None
            if current != row["before_sha256"]:
                raise ValueError("A bridge file changed after its backup")
            temporary = target.with_name(target.name + ".dnf-tool-new")
            with temporary.open("xb") as stream:
                stream.write(content)
            temporary.chmod(row["mode"] if row["mode"] is not None else (0o600 if target.suffix == ".json" else 0o644))
            temporary.replace(target)
        record.update(status="applied", applied_at=now)
    else:
        record = json.loads(record_path.read_text(encoding="utf-8"))
        if record["root"] != str(root) or record["status"] not in ("prepared", "applied", "active"):
            raise ValueError("The receipt does not describe a pending fixture of this copy")
        actual_tables = tables()
        if not actual_tables.issubset(TABLES):
            raise ValueError("Unexpected GM tables appeared; preserve the fixture for inspection")
        if args.action == "probe":
            if actual_tables != TABLES:
                raise ValueError("The loaded bridge has not created all expected versioned tables")
            ages = {}
            for version in range(1, 12):
                age = sql(f"SELECT TIMESTAMPDIFF(MICROSECOND,seen,NOW(6)) FROM d_taiwan.dnf_gm_hosts_v{version} WHERE channel_no=3011")
                if not age or not 0 <= int(age) <= 5000000:
                    raise ValueError("A required bridge version has no fresh channel heartbeat")
                ages[str(version)] = int(age)
            record.update(status="active", observed_at=now, heartbeat_age_us=ages,
                          table_schemas={name: digest(sql("SHOW CREATE TABLE d_taiwan." + name).encode()) for name in sorted(TABLES)})
        else:
            game_stopped()
            for row in record["files"]:
                target = file_path(row["relative"])
                actual = digest(target.read_bytes()) if target.exists() else None
                if not restore_allowed(actual, row["before_sha256"], row["after_sha256"]):
                    raise ValueError("A bridge file changed outside this fixture; do not overwrite it")
                if row["existed"] and digest(Path(row["backup"]).read_bytes()) != row["before_sha256"]:
                    raise ValueError("The bridge backup identity changed")
            for name in actual_tables:
                if name.startswith("dnf_gm_online_") and sql(
                    "SELECT COUNT(*) FROM d_taiwan." + name + " WHERE state NOT IN ('done','rejected')") != "0":
                    raise ValueError("Unresolved GM commands remain; do not drop their evidence")
                expected_schema = record.get("table_schemas", {}).get(name)
                if expected_schema and digest(sql("SHOW CREATE TABLE d_taiwan." + name).encode()) != expected_schema:
                    raise ValueError("A bridge table schema changed outside the fixture")
            for row in record["files"]:
                target = file_path(row["relative"])
                if row["existed"]:
                    target.write_bytes(Path(row["backup"]).read_bytes())
                    target.chmod(row["mode"])
                elif target.exists():
                    target.unlink()
            if actual_tables:
                sql("DROP TABLE " + ",".join("d_taiwan." + name for name in sorted(actual_tables)))
            if tables():
                raise ValueError("Bridge table cleanup was not confirmed")
            record.update(status="restored", restored_at=now, dropped_created_tables=sorted(actual_tables))
    for row in record["files"]:
        target = file_path(row["relative"])
        actual = digest(target.read_bytes()) if target.exists() else None
        expected = row["before_sha256"] if record["status"] == "restored" else row["after_sha256"]
        if actual != expected:
            raise ValueError("Bridge file readback did not match the fixture receipt")
    save(record_path, record)
    adjustment = {"record": str(record_path), "status": record["status"], "kind": "temporary-gm-online-bridge",
                  "source_commit": record["source_commit"]}
    state["configuration_adjustments"] = [row for row in state.get("configuration_adjustments", []) if row.get("record") != str(record_path)] + [adjustment]
    save(state_path, state)
    print(json.dumps({"record": str(record_path), "status": record["status"], "files_verified": len(record["files"]),
                      "fresh_host_versions": len(record.get("heartbeat_age_us", {}))}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
