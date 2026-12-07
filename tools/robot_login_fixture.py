"""A reversible stale-login flag for real Web logout confirmation failures."""
import argparse
import configparser
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path

from gm_data_fixture import fingerprint
from owned_assets import is_owned_uid, is_owned_linux_database


TABLE = "taiwan_login.login_account_3"


def restore_guard(record, row):
    if record["status"] not in ("prepared", "applied") or row is None:
        raise ValueError("Stale-login fixture is not awaiting restoration")
    other = {key: value for key, value in row.items() if key != "login_status"}
    if (fingerprint(other) != record["other_fields_sha256"]
            or int(row["login_status"]) not in (record["before"], record["applied"])):
        raise ValueError("Login row changed outside the fixture; refuse to overwrite it")


def gm_database(workspace):
    import pymysql

    cfg = configparser.RawConfigParser()
    cfg.read(workspace / "x/dnf-tool/sessions/gm/config/settings.ini", encoding="utf-8-sig")
    return pymysql.connect(host=cfg.get("db", "host"), port=cfg.getint("db", "port"),
                           user=cfg.get("db", "user"), password=cfg.get("db", "pwd"),
                           charset="utf8mb4", autocommit=True, cursorclass=pymysql.cursors.DictCursor)


def owned_database_path(cur, runtime):
    cur.execute("SELECT @@datadir AS datadir")
    datadir = cur.fetchone()["datadir"].replace("\\", "/").rstrip("/")
    if runtime["platform"] == "linux":
        owned = is_owned_linux_database(datadir)
    else:
        owned = Path(datadir).resolve().is_relative_to(Path(runtime["instance"]).resolve())
    if not owned:
        raise ValueError("Fixture database identity does not match the owned runtime")
    return datadir


def recorded_client_uid(workspace, cur):
    path = workspace / "x/dnf-tool/sessions/client/state.json"
    if not path.is_file():
        return 0
    account = json.loads(path.read_text(encoding="utf-8"))["account"]
    cur.execute("SELECT UID AS uid FROM d_taiwan.accounts WHERE accountname=%s", (str(account),))
    rows = cur.fetchall()
    if len(rows) != 1 or int(rows[0]["uid"]) <= 0:
        raise ValueError("The recorded client login must resolve to one owned account")
    return int(rows[0]["uid"])


def resolve_client_uid(workspace, runtime):
    if not (workspace / "x/dnf-tool/sessions/client/state.json").is_file():
        return 0
    with gm_database(workspace) as conn, conn.cursor() as cur:
        owned_database_path(cur, runtime)
        return recorded_client_uid(workspace, cur)


def change(workspace, runtime, path, action, uid=None, robot_status=None):
    """Write a receipt first; restoration changes only the selected status field."""
    path = path.resolve()
    if not path.is_relative_to(workspace.resolve() / "x/dnf-tool"):
        raise ValueError("Keep the fixture receipt under x/dnf-tool")
    record = json.loads(path.read_text(encoding="utf-8")) if action == "restore" else None
    uid = record["uid"] if record else uid
    if not uid or not is_owned_uid(uid):
        raise ValueError("Use an owned test Robot, excluding the real client")
    if action == "apply":
        target = next((row for row in robot_status.get("robots", []) if row["uid"] == uid), None)
        if path.exists() or not target or target.get("online"):
            raise ValueError("A new receipt and an offline loaded Robot are required")
    conn = gm_database(workspace)
    try:
        with conn.cursor() as cur:
            datadir = owned_database_path(cur, runtime)
            if record and (record["datadir"] != datadir or record["platform"] != runtime["platform"]):
                raise ValueError("Fixture database identity does not match the owned runtime")
            if uid == recorded_client_uid(workspace, cur):
                raise ValueError("Use an owned test Robot, excluding the real client")

            def current():
                cur.execute(f"SELECT * FROM {TABLE} WHERE m_id=%s", (uid,))
                rows = cur.fetchall()
                if len(rows) != 1:
                    raise ValueError("Fixture needs exactly one existing login row")
                return rows[0]

            before = current()
            if action == "apply":
                if int(before["login_status"]) != 0:
                    raise ValueError("Fixture account is not offline in the database")
                record = {"status": "prepared", "uid": uid, "before": 0, "applied": 1,
                          "platform": runtime["platform"], "datadir": datadir,
                          "other_fields_sha256": fingerprint({key: value for key, value in before.items() if key != "login_status"}),
                          "created_at": datetime.now(timezone.utc).isoformat(),
                          "scope": "Controlled stale database flag, not a real online session; tests real logout failure feedback"}
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(record, indent=2), encoding="utf-8")
                cur.execute(f"UPDATE {TABLE} SET login_status=1 WHERE m_id=%s AND login_status=0", (uid,))
                if cur.rowcount != 1:
                    raise ValueError("Fixture login flag changed before application")
                restore_guard(record, current())
                if int(current()["login_status"]) != 1:
                    raise ValueError("Stale-login flag readback failed")
                record["status"] = "applied"
            else:
                restore_guard(record, before)
                cur.execute(f"UPDATE {TABLE} SET login_status=%s WHERE m_id=%s AND login_status=%s",
                            (record["before"], uid, record["applied"]))
                after = current()
                restore_guard(record, after)
                if int(after["login_status"]) != record["before"]:
                    raise ValueError("Login status did not restore")
                record.update(status="restored", restored_at=datetime.now(timezone.utc).isoformat())
            path.write_text(json.dumps(record, indent=2), encoding="utf-8")
            return record
    finally:
        conn.close()


@contextmanager
def stale_login(workspace, runtime, path, uid, robot_status):
    if path.exists():
        raise ValueError("Use a new fixture receipt; restore an existing receipt explicitly")
    try:
        change(workspace, runtime, path, "apply", uid, robot_status)
        yield
    finally:
        if path.exists():
            record = json.loads(path.read_text(encoding="utf-8"))
            if record["status"] in ("prepared", "applied"):
                change(workspace, runtime, path, "restore")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Restore a recorded stale-login Web fixture")
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--record", required=True, type=Path)
    parser.add_argument("--server-platform", choices=("windows", "linux"), required=True)
    args = parser.parse_args()
    from runtime_context import robot_runtime_session
    result = change(args.workspace, robot_runtime_session(args.workspace, args.server_platform), args.record, "restore")
    print(json.dumps({key: result[key] for key in ("status", "uid", "before")}))
