"""Prepare and restore bounded character-number and mail fixtures for real GM regressions."""
import argparse
import base64
import configparser
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import sys

from runtime_context import runtime_session
from owned_assets import is_owned_uid, is_owned_linux_database


CHAR = "taiwan_cain.charac_info"
POSTAL = "taiwan_cain_2nd.postal"


def encoded(value):
    if isinstance(value, bytes):
        return {"bytes": base64.b64encode(value).decode("ascii")}
    if isinstance(value, (datetime, date, Decimal)):
        return {type(value).__name__: str(value)}
    if isinstance(value, (list, tuple)):
        return [encoded(item) for item in value]
    if isinstance(value, dict):
        return {key: encoded(item) for key, item in value.items()}
    return value


def fingerprint(value):
    return hashlib.sha256(json.dumps(encoded(value), sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def scalar(cur, sql, args=()):
    cur.execute(sql, args)
    return cur.fetchone()[0]


def counter(cur, table):
    schema, name = table.split(".")
    return int(scalar(cur, "SELECT AUTO_INCREMENT FROM information_schema.TABLES "
                       "WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s", (schema, name)))


def source_fingerprints(cur, charac_no, mid):
    result = {}
    for table, column, identifier in ((CHAR, "charac_no", charac_no),
                                      ("taiwan_cain_2nd.inventory", "charac_no", charac_no),
                                      ("taiwan_cain.charac_view", "m_id", mid)):
        cur.execute(f"SELECT * FROM {table} WHERE {column}=%s", (identifier,))
        result[table] = fingerprint(cur.fetchall())
    return result


def restore_guard(record, actual):
    """A fixture may only remove its own unchanged row and untouched reservation."""
    if record["status"] not in ("prepared", "applied"):
        raise ValueError("The fixture is not awaiting restoration")
    if actual["source"] != record["source"]:
        raise ValueError("Source character data changed; investigate before restoring the fixture")
    if actual["reserved_characters"]:
        raise ValueError("Reserved character numbers still contain rows")
    for name in ("character_counter", "postal_counter"):
        if actual[name] not in (record["before"][name], record["applied"][name]):
            raise ValueError("An unrelated operation advanced a fixture counter")
    if actual["postal"] not in (None, record["postal"]):
        raise ValueError("Fixture mail changed; refuse to delete another operation's data")


def run_batch(args, workspace, record_path):
    """Keep fixture lifecycle and real UI checks in one reviewable observation."""
    if not args.case_prefix or not args.observation_dir or record_path.exists():
        raise ValueError("A fixture batch needs explicit cases, output and a new receipt")
    from product_checks import run
    output = args.observation_dir.resolve()
    if not output.is_relative_to(workspace / "x/dnf-tool"):
        raise ValueError("Keep fixture batch output under x/dnf-tool")
    if any((output / name).exists() for name in ("prepare", "regress", "regress-driver", "restore", "facts.json")):
        raise ValueError("Use a new observation directory; old results cannot establish this batch")
    output.mkdir(parents=True, exist_ok=True)
    settings = json.loads((workspace / "x/dnf-tool/environment.json").read_text(encoding="utf-8-sig"))
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    env["PYTHONPATH"] = os.pathsep.join(settings.get("python_dependency_paths", []) +
                                       ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
    common = ["--workspace", str(workspace), "--server-platform", args.server_platform,
              "--record", str(record_path)]
    script = str(Path(__file__).resolve())
    cwd = workspace / "src/dnf-tool"
    facts = {"passed": False, "collection_complete": False, "fixture_restored": False,
             "cases": {}, "fixture_commands": {}}

    def step(name, command):
        directory = output / name
        directory.mkdir()
        result = run(command, cwd, directory, env)
        facts["fixture_commands"][name] = result
        return result["returncode"] == 0

    try:
        if step("prepare", [sys.executable, "-B", script, "prepare", *common,
                            "--charac-no", str(args.charac_no), "--reserve-through", str(args.reserve_through)]):
            command = [sys.executable, "-B", str(cwd / "tools/product_checks.py"), "gm-regress",
                       "--workspace", str(workspace), "--server-platform", args.server_platform,
                       "--observation-dir", str(output / "regress"), "--collect"]
            for prefix in args.case_prefix:
                command += ["--case-prefix", prefix]
            step("regress-driver", command)
            result_path = output / "regress/facts.json"
            if result_path.is_file():
                facts.update(json.loads(result_path.read_text(encoding="utf-8")))
    finally:
        if record_path.is_file():
            facts["fixture_restored"] = step("restore", [sys.executable, "-B", script, "restore", *common])
        facts["passed"] = bool(facts.get("passed") and facts["fixture_restored"])
        facts["collection_complete"] = bool(facts.get("collection_complete") and facts["fixture_restored"])
        (output / "facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(facts, ensure_ascii=False, indent=2))
    return 0 if facts["collection_complete"] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "restore", "run"))
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--record", required=True, type=Path)
    parser.add_argument("--charac-no", type=int)
    parser.add_argument("--reserve-through", type=int, help="Last unused number needed by existing cases")
    parser.add_argument("--server-platform", choices=("linux", "windows"), default="linux")
    parser.add_argument("--case-prefix", action="append", default=[])
    parser.add_argument("--observation-dir", type=Path)
    args = parser.parse_args()
    workspace, path = args.workspace.resolve(), args.record.resolve()
    if not path.is_relative_to(workspace / "x/dnf-tool"):
        raise ValueError("Fixture receipts belong under x/dnf-tool")
    if args.action == "run":
        return run_batch(args, workspace, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    runtime = runtime_session(workspace, args.server_platform)
    cfg = configparser.RawConfigParser()
    cfg.read(workspace / "x/dnf-tool/sessions/gm/config/settings.ini", encoding="utf-8-sig")
    import pymysql
    conn = pymysql.connect(host=cfg.get("db", "host"), port=cfg.getint("db", "port"),
                           user=cfg.get("db", "user"), password=cfg.get("db", "pwd"),
                           charset="utf8mb4", autocommit=True)
    try:
        with conn.cursor() as cur:
            datadir = str(scalar(cur, "SELECT @@datadir")).replace("\\", "/").rstrip("/")
            if args.server_platform == "linux":
                if not is_owned_linux_database(datadir):
                    raise ValueError("GM does not target the owned Linux database")
            elif not Path(datadir).resolve().is_relative_to(Path(runtime["instance"]).resolve()):
                raise ValueError("GM does not target the owned Windows database")
            cur.execute("SET SESSION sql_mode=REPLACE(REPLACE(@@SESSION.sql_mode,"
                        "'NO_ZERO_IN_DATE',''),'NO_ZERO_DATE','')")
            if args.action == "prepare":
                if path.exists() or not args.charac_no or not args.reserve_through:
                    raise ValueError("Use a new receipt, explicit character and reservation")
                no, reserve = args.charac_no, args.reserve_through
                if no <= 0 or reserve < 1 or reserve > 1000000:
                    raise ValueError("Invalid bounded fixture identifiers")
                maximum = scalar(cur, f"SELECT MAX(charac_no) FROM {CHAR} WHERE delete_flag=0")
                if no != maximum:
                    raise ValueError("Existing GM regressions select the highest active character")
                mid = scalar(cur, f"SELECT m_id FROM {CHAR} WHERE charac_no=%s", (no,))
                if scalar(cur, "SELECT COALESCE(MAX(login_status),0) FROM "
                          "taiwan_login.login_account_3 WHERE m_id=%s", (mid,)):
                    raise ValueError("Fixture character account must be offline")
                if scalar(cur, f"SELECT COUNT(*) FROM {POSTAL} WHERE receive_charac_no=%s", (no,)):
                    raise ValueError("This minimal fixture requires a character without existing mail")
                before = {"character_counter": counter(cur, CHAR), "postal_counter": counter(cur, POSTAL)}
                new_character_counter = max(before["character_counter"], reserve + 1, no + 2)
                postal_id = before["postal_counter"]
                applied = {"character_counter": new_character_counter, "postal_counter": postal_id + 1}
                # Derive all legacy defaults without touching the persistent table.
                cur.execute(f"CREATE TEMPORARY TABLE taiwan_cain_2nd.dnf_tool_postal_fixture LIKE {POSTAL}")
                cur.execute("INSERT INTO taiwan_cain_2nd.dnf_tool_postal_fixture "
                            "(postal_id,occ_time,send_charac_no,send_charac_name,receive_charac_no,gold) "
                            "VALUES (%s,'2020-01-01 00:00:00',%s,'dnf-tool',%s,1)", (postal_id, no, no))
                cur.execute("SELECT * FROM taiwan_cain_2nd.dnf_tool_postal_fixture")
                postal_row = cur.fetchone()
                postal_columns = [column[0] for column in cur.description]
                cur.execute("DROP TEMPORARY TABLE taiwan_cain_2nd.dnf_tool_postal_fixture")
                record = {"status": "prepared", "at": datetime.now(timezone.utc).isoformat(),
                          "platform": args.server_platform, "datadir": datadir, "runtime": runtime,
                          "charac_no": no, "mid": mid, "before": before, "applied": applied,
                          "source": source_fingerprints(cur, no, mid), "postal_id": postal_id,
                          "postal": encoded(postal_row)}
                # The recovery receipt exists before either table is changed.
                path.write_text(json.dumps(record, indent=2), encoding="utf-8")
                cur.execute(f"ALTER TABLE {CHAR} AUTO_INCREMENT=%s", (new_character_counter,))
                column_sql = ",".join(f"`{name}`" for name in postal_columns)
                values_sql = ",".join(["%s"] * len(postal_row))
                cur.execute(f"INSERT INTO {POSTAL} ({column_sql}) VALUES ({values_sql})", postal_row)
                cur.execute(f"SELECT * FROM {POSTAL} WHERE postal_id=%s", (postal_id,))
                if encoded(cur.fetchone()) != record["postal"]:
                    raise ValueError("Inserted fixture mail does not match its recovery receipt")
                record["status"] = "applied"
                path.write_text(json.dumps(record, indent=2), encoding="utf-8")
                if counter(cur, CHAR) != applied["character_counter"] or counter(cur, POSTAL) != applied["postal_counter"]:
                    raise ValueError("Fixture counter preparation did not match its receipt")
            else:
                record = json.loads(path.read_text(encoding="utf-8"))
                if record["platform"] != args.server_platform or record["datadir"] != datadir:
                    raise ValueError("Fixture receipt belongs to another database")
                no, mid = record["charac_no"], record["mid"]
                cur.execute(f"SELECT charac_no FROM {CHAR} WHERE charac_no>=%s AND charac_no<%s",
                            (record["before"]["character_counter"], record["applied"]["character_counter"]))
                reserved = cur.fetchall()
                cur.execute(f"SELECT * FROM {POSTAL} WHERE postal_id=%s", (record["postal_id"],))
                row = cur.fetchone()
                columns = [column[0] for column in cur.description]
                restore_guard(record, {"source": source_fingerprints(cur, no, mid),
                                       "reserved_characters": reserved, "postal": encoded(row),
                                       "character_counter": counter(cur, CHAR), "postal_counter": counter(cur, POSTAL)})
                if row is not None:
                    predicate = " AND ".join(f"`{name}` <=> %s" for name in columns)
                    cur.execute(f"DELETE FROM {POSTAL} WHERE {predicate}", row)
                    if cur.rowcount != 1:
                        raise ValueError("Fixture mail changed during restoration")
                for table, name in ((CHAR, "character_counter"), (POSTAL, "postal_counter")):
                    cur.execute(f"ALTER TABLE {table} AUTO_INCREMENT=%s", (record["before"][name],))
                    if counter(cur, table) != record["before"][name]:
                        raise ValueError("Fixture counter did not restore exactly")
                record.update(status="restored", restored_at=datetime.now(timezone.utc).isoformat())
                path.write_text(json.dumps(record, indent=2), encoding="utf-8")
            print(json.dumps({key: record[key] for key in ("status", "charac_no", "postal_id", "before", "applied")}))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
