"""Run existing real GM grant/mail cases and independently verify their restoration."""
import argparse
import configparser
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

from gm_data_fixture import counter, encoded, fingerprint, scalar, source_fingerprints
from product_checks import run
from runtime_context import runtime_session
from owned_assets import is_owned_uid, is_owned_linux_database


CASES = ("item.grant_target_switch", "item.special_direct_guard", "item.special_mail_copies", "item.special_mail_rollback")
TABLES = {"postal": "receive_charac_no", "letter": "charac_no", "user_items": "charac_no", "creature_items": "charac_no"}


def restoration_matches(before, after):
    if (not isinstance(before, dict) or not isinstance(after, dict) or before != after
            or len(before.get("targets", [])) != 2 or not before.get("sources")
            or not before.get("datadir") or not before.get("triggers_sha256")
            or set(before.get("tables", {})) != set(TABLES)):
        return False
    return all(row.get("sha256") and row.get("columns") and "owned_rows" in row
               and "counter" in row and "count" in row for row in before["tables"].values())


def inspect(workspace, platform, runtime, targets=None):
    import pymysql
    cfg = configparser.RawConfigParser()
    cfg.read(workspace / "x/dnf-tool/sessions/gm/config/settings.ini", encoding="utf-8-sig")
    conn = pymysql.connect(host=cfg.get("db", "host"), port=cfg.getint("db", "port"),
                           user=cfg.get("db", "user"), password=cfg.get("db", "pwd"),
                           charset="utf8mb4", autocommit=True)
    try:
        with conn.cursor() as cur:
            datadir = str(scalar(cur, "SELECT @@datadir")).replace("\\", "/").rstrip("/")
            if platform == "linux" and not is_owned_linux_database(datadir):
                raise ValueError("Expected the owned Linux database")
            if platform == "windows" and not Path(datadir).resolve().is_relative_to(Path(runtime["instance"]).resolve()):
                raise ValueError("Expected the owned Windows database")
            cur.execute("SELECT charac_no,m_id FROM taiwan_cain.charac_info WHERE delete_flag=0 ORDER BY charac_no DESC LIMIT 2")
            actual_targets = [list(row) for row in cur.fetchall()]
            if len(actual_targets) != 2 or (targets is not None and actual_targets != targets):
                raise ValueError("The two expected offline grant targets changed or are unavailable")
            targets = actual_targets
            for cno, mid in targets:
                if scalar(cur, "SELECT COALESCE(MAX(login_status),0) FROM taiwan_login.login_account_3 WHERE m_id=%s", (mid,)):
                    raise ValueError("Grant regression targets must be offline")
            snapshot = {"datadir": datadir, "targets": targets, "tables": {},
                        "sources": {str(cno): source_fingerprints(cur, cno, mid) for cno, mid in targets}}
            for table, key in TABLES.items():
                full = "taiwan_cain_2nd." + table
                cur.execute("SELECT * FROM " + full + " ORDER BY 1")
                rows = cur.fetchall()
                cur.execute("SELECT * FROM " + full + " WHERE " + key + " IN (%s,%s) ORDER BY 1", tuple(row[0] for row in targets))
                owned_rows = cur.fetchall()
                columns = [column[0] for column in cur.description]
                snapshot["tables"][table] = {"count": len(rows), "sha256": fingerprint(rows),
                    "counter": counter(cur, full), "columns": columns,
                    "owned_rows": encoded(owned_rows)}
            cur.execute("SELECT TRIGGER_SCHEMA,TRIGGER_NAME,EVENT_MANIPULATION,EVENT_OBJECT_TABLE,ACTION_STATEMENT "
                        "FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA IN ('taiwan_cain','taiwan_cain_2nd') ORDER BY 1,2")
            snapshot["triggers_sha256"] = fingerprint(cur.fetchall())
            return snapshot
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--server-platform", required=True, choices=("windows", "linux"))
    parser.add_argument("--observation-dir", required=True, type=Path)
    args = parser.parse_args()
    workspace, directory = args.workspace.resolve(), args.observation_dir.resolve()
    if not directory.is_relative_to(workspace / "x/dnf-tool") or directory.exists():
        parser.error("Use a new observation directory under this workspace's x/dnf-tool")
    directory.mkdir(parents=True)
    settings = json.loads((workspace / "x/dnf-tool/environment.json").read_text(encoding="utf-8-sig"))
    sys.path[:0] = settings.get("python_dependency_paths", [])
    runtime = runtime_session(workspace, args.server_platform)
    facts = {"started_at": datetime.now(timezone.utc).isoformat(), "runtime": runtime,
             "passed": False, "collection_complete": False, "fixture_restored": False, "cases": {}}
    before = None
    try:
        before = inspect(workspace, args.server_platform, runtime)
        (directory / "before.private.json").write_text(json.dumps(before, ensure_ascii=False, indent=2), encoding="utf-8")
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
        env["PYTHONPATH"] = os.pathsep.join(settings.get("python_dependency_paths", []))
        command = [sys.executable, "-B", str(workspace / "src/dnf-tool/tools/product_checks.py"), "gm-regress",
                   "--workspace", str(workspace), "--server-platform", args.server_platform,
                   "--observation-dir", str(directory / "regress"), "--case-group", "all", "--collect"]
        for name in CASES:
            command += ["--case-prefix", name]
        driver = directory / "driver"
        driver.mkdir()
        facts["driver"] = run(command, workspace / "src/dnf-tool", driver, env)
        report = json.loads((directory / "regress/facts.json").read_text(encoding="utf-8"))
        facts.update({key: report[key] for key in ("cases", "counts", "gm_binary")})
        facts["collection_complete"] = report["collection_complete"] and set(report["cases"]) == set(CASES)
        facts["passed"] = report["passed"] and facts["collection_complete"]
    except Exception as error:
        facts["error"] = str(error)
    finally:
        if before is not None:
            try:
                after = inspect(workspace, args.server_platform, runtime, before["targets"])
                (directory / "after.private.json").write_text(json.dumps(after, ensure_ascii=False, indent=2), encoding="utf-8")
                facts["fixture_restored"] = restoration_matches(before, after)
            except Exception as error:
                facts["restoration_error"] = str(error)
        facts["passed"] = bool(facts["passed"] and facts["fixture_restored"])
        facts["collection_complete"] = bool(facts["collection_complete"] and facts["fixture_restored"])
        facts["finished_at"] = datetime.now(timezone.utc).isoformat()
        facts["scope"] = "Four existing real UI/data cases; both target sources, four full table hashes/counters and triggers unchanged after built-in fixture restoration. No online delivery or client claiming proven."
        (directory / "facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(facts, ensure_ascii=False, indent=2))
    return 0 if facts["collection_complete"] else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
