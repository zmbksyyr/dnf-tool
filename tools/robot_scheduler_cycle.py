"""Observe a bounded real Web scheduler cycle against the owned Linux server."""
import argparse
import base64
import configparser
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

from browser_cdp import Browser
from gm_data_fixture import fingerprint, source_fingerprints
from owned_assets import is_owned_linux_database
from robot_web_session import open_robot_page, wait
from runtime_context import robot_runtime_session


def observation_consistent(snapshot):
    auto, status = snapshot.get("auto", {}), snapshot.get("status", {})
    rows = status.get("robots", [])
    online = [row.get("uid") for row in rows if row.get("online") is True]
    database = snapshot.get("database_online", [])
    running = auto.get("running")
    return (isinstance(running, int) and running >= 0 and status.get("running") == running
            and len(online) == len(set(online)) == len(database) == running
            and set(online) == set(database) and snapshot.get("player_offline") is True
            and snapshot.get("roster_unchanged") is True
            and snapshot.get("rendered", {}).get("online") == f"{running} / {auto.get('target_online')}"
            and snapshot.get("rendered", {}).get("rows") == len(rows)
            and snapshot.get("rendered", {}).get("loaded") == len(rows)
            and all(row.get("uid") != snapshot.get("player_uid")
                    or (row.get("online") is False and row.get("actor_attached") is False) for row in rows))


def target_matches(snapshot, running, target, enabled):
    auto = snapshot.get("auto", {})
    expected = {"enabled": enabled, "target_online": target, "running": running,
                "connecting": 0, "actors": running, "leased": running, "recycling": 0}
    return observation_consistent(snapshot) and all(key in auto and auto[key] == value for key, value in expected.items())


def store_transition_uids(snapshot, target):
    """Only explicit busy store preparations may temporarily leave the game."""
    auto = snapshot.get("auto", {})
    if any(auto.get(key) != value for key, value in {"enabled": True, "target_online": target,
            "actors": target, "leased": target, "recycling": 0}.items()):
        return None
    status = snapshot.get("status", {})
    rows = status.get("robots", [])
    actors = [row for row in rows if row.get("actor_attached") is True]
    if len(actors) != target or len({row["uid"] for row in actors}) != target:
        return None
    online = [row["uid"] for row in rows if row.get("online") is True]
    database = snapshot.get("database_online", [])
    actor_uids = {row["uid"] for row in actors}
    if (len(online) != len(set(online)) or len(database) != len(set(database))
            or not set(online).issubset(actor_uids) or not set(database).issubset(actor_uids)
            or status.get("running") != len(online) or snapshot.get("player_offline") is not True
            or snapshot.get("roster_unchanged") is not True
            or any(row["uid"] == snapshot.get("player_uid") for row in actors)
            or snapshot.get("rendered", {}).get("rows") != len(rows)
            or snapshot.get("rendered", {}).get("loaded") != len(rows)
            or snapshot.get("rendered", {}).get("online") != f"{auto.get('running')} / {target}"):
        return None
    pending = [row for row in actors if row["uid"] not in set(online) or row["uid"] not in set(database)]
    if not isinstance(auto.get("running"), int) or not target - len(pending) <= auto["running"] <= target:
        return None
    if not isinstance(auto.get("connecting"), int) or not 0 <= auto["connecting"] <= len(pending):
        return None
    if any(row.get("actor_state") != "busy" or row.get("robot_state", {}).get("desired_state") != "store"
           or row.get("robot_state", {}).get("phase") != "executing" for row in pending):
        return None
    return {row["uid"] for row in pending}


def track_store_transitions(gaps, pending, recovered, now, limit):
    if any(now - started > limit for started in gaps.values()):
        raise RuntimeError("Store preparation did not recover its confirmed session within the fill policy")
    for uid in list(gaps):
        if uid not in pending:
            recovered.append({"uid": uid, "seconds": now - gaps.pop(uid)})
    for uid in pending:
        gaps.setdefault(uid, now)


def restore_candidate(conn, fixture, human_row):
    player = fixture["player_uid"]
    if fingerprint(human_row) != fixture["row_sha256"]:
        raise ValueError("The saved human candidate row no longer matches its receipt")
    with conn.cursor() as cur:
        cur.execute("SELECT @@datadir AS datadir")
        if not is_owned_linux_database(cur.fetchone()["datadir"]):
            raise ValueError("Expected the owned Linux database")
        uids = [row["uid"] for row in fixture["roster_before"]]
        cur.execute("SELECT COUNT(*) AS online FROM taiwan_login.login_account_3 WHERE login_status<>0 AND m_id IN (" + ",".join(["%s"] * len(uids)) + ")", tuple(uids))
        if cur.fetchone()["online"]:
            raise ValueError("Existing candidate sessions must be normally drained before restoring the fixture")
        sources = {cid: source_fingerprints(cur, int(cid), player) for cid in fixture["human_sources"]}
        if sources != fixture["human_sources"]:
            raise ValueError("The human source data changed; refuse automatic row restoration")
        cur.execute("SELECT * FROM d_starsky.Dummylist WHERE UID=%s", (player,))
        current = cur.fetchone()
        if current is not None and current != human_row:
            raise ValueError("The human candidate row was independently replaced")
        cur.execute("SELECT CAST(UID AS UNSIGNED) AS uid,CAST(CID AS UNSIGNED) AS cid FROM d_starsky.Dummylist ORDER BY CAST(UID AS UNSIGNED)")
        actual = cur.fetchall()
        excluded = [row for row in fixture["roster_before"] if row["uid"] != player]
        if actual not in (fixture["roster_before"], excluded):
            raise ValueError("Another operation changed the candidate identities")
        if current is None and human_row is not None:
            fields = list(human_row)
            cur.execute("INSERT INTO d_starsky.Dummylist (" + ",".join("`" + name + "`" for name in fields) + ") VALUES (" + ",".join(["%s"] * len(fields)) + ")", tuple(human_row[name] for name in fields))
        cur.execute("SELECT * FROM d_starsky.Dummylist WHERE UID=%s", (player,))
        if cur.fetchone() != human_row:
            raise ValueError("The human candidate row did not restore exactly")
    fixture.update(status="restored", restored_at=datetime.now(timezone.utc).isoformat())


def disk_configuration(runtime, destination=None):
    script = "import sys;from pathlib import Path;sys.stdout.buffer.write((Path(sys.argv[1])/'conf/robot_config.ini').read_bytes())"
    data = subprocess.check_output(["wsl.exe", "-d", "dnf-linux", "--", "python3", "-B", "-c", script, runtime["robot"]["config"]], timeout=20)
    if destination is not None:
        destination.write_bytes(data)
    parsed = configparser.RawConfigParser()
    parsed.read_string(data.decode("utf-8-sig"))
    values = {section: dict(parsed[section]) for section in parsed.sections()}
    return {"sha256": hashlib.sha256(data).hexdigest(), "values_sha256": fingerprint(values)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--observation-dir", type=Path, required=True)
    parser.add_argument("--restore-candidate", action="store_true", help="After normal drain/config restoration, verify and restore the saved human candidate only")
    args = parser.parse_args()
    workspace, directory = args.workspace.resolve(), args.observation_dir.resolve()
    if not directory.is_relative_to(workspace / "x/dnf-tool") or (directory.exists() and not args.restore_candidate):
        parser.error("Use a new observation directory under x/dnf-tool")
    if not args.restore_candidate:
        directory.mkdir(parents=True)
    settings = json.loads((workspace / "x/dnf-tool/environment.json").read_text(encoding="utf-8-sig"))
    sys.path[:0] = settings.get("python_dependency_paths", [])
    import pymysql
    profile = json.loads((workspace / "src/dnf-tool/acceptance-profile.json").read_text(encoding="utf-8"))
    target = profile["scheduler_target_count"]
    lower = target // 2
    if not args.restore_candidate and not 1 <= lower < target <= 20:
        parser.error("This cycle requires the bounded 2..20 scheduler profile")
    timeout = profile["scheduler_observation_seconds"]
    runtime = robot_runtime_session(workspace, "linux")
    client = json.loads((workspace / "x/dnf-tool/sessions/client/state.json").read_text(encoding="utf-8"))
    login_name = str(client["account"])
    cfg = configparser.RawConfigParser()
    cfg.read(workspace / "x/dnf-tool/sessions/gm/config/settings.ini", encoding="utf-8-sig")
    conn = pymysql.connect(host=cfg.get("db", "host"), port=cfg.getint("db", "port"),
                           user=cfg.get("db", "user"), password=cfg.get("db", "pwd"),
                           charset="utf8mb4", autocommit=True, cursorclass=pymysql.cursors.DictCursor)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT @@datadir AS datadir")
            if not is_owned_linux_database(cur.fetchone()["datadir"]):
                raise ValueError("Expected the owned Linux database")
            cur.execute("SELECT UID AS uid FROM d_taiwan.accounts WHERE accountname=%s", (login_name,))
            accounts = cur.fetchall()
            if len(accounts) != 1 or int(accounts[0]["uid"]) <= 0:
                raise ValueError("The recorded client login must resolve to one owned account")
            player = int(accounts[0]["uid"])
    except Exception:
        conn.close()
        raise
    if args.restore_candidate:
        browser = None
        try:
            saved = json.loads((directory / "facts.json").read_text(encoding="utf-8"))
            if saved["fixture"]["player_uid"] != player:
                raise ValueError("Saved fixture belongs to another client")
            browser = Browser(workspace / "x/dnf-tool/browser-profile")
            open_robot_page(browser, runtime["web_url"])
            state = browser.evaluate("api('autoStatus').then(resultOf)")
            if any(state.get(key) != value for key, value in {"enabled": False, "actors": 0, "leased": 0, "running": 0, "connecting": 0, "recycling": 0}.items()):
                raise ValueError("Use the existing Web stop action and confirm a normal drain before fixture restoration")
            if disk_configuration(runtime)["values_sha256"] != saved["disk_before"]["values_sha256"]:
                raise ValueError("Persisted settings have not been restored; refuse to overwrite them")
            row = json.loads((directory / "player-row.private.json").read_text(encoding="utf-8"))
            restore_candidate(conn, saved["fixture"], row)
            saved["fixture_restored"] = True
            saved.setdefault("explicit_candidate_restorations", []).append(datetime.now(timezone.utc).isoformat())
            (directory / "facts.json").write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8")
            print(json.dumps({"candidate_restored": True, "batch_passed": saved["passed"], "evidence": str(directory / "facts.json")}))
            return 0
        finally:
            if browser is not None:
                browser.close()
            conn.close()
    browser = None
    human_row = None
    source_before = None
    config_before = None
    touched = False
    facts = {"started_at": datetime.now(timezone.utc).isoformat(), "runtime": runtime,
             "target": target, "lower": lower, "checks": {}, "passed": False,
             "fixture_restored": False, "phases": {}}

    def save():
        (directory / "facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding="utf-8")

    def roster():
        with conn.cursor() as cur:
            cur.execute("SELECT CAST(UID AS UNSIGNED) AS uid,CAST(CID AS UNSIGNED) AS cid FROM d_starsky.Dummylist ORDER BY CAST(UID AS UNSIGNED)")
            return cur.fetchall()

    def player_state():
        with conn.cursor() as cur:
            cur.execute("SELECT MAX(login_status) AS online FROM taiwan_login.login_account_3 WHERE m_id=%s", (player,))
            return cur.fetchone()["online"] == 0

    def disk_auto():
        script = ("import configparser,json,sys;from pathlib import Path;"
                  "p=Path(sys.argv[1])/'conf/robot_config.ini';c=configparser.RawConfigParser();c.read(p,encoding='utf-8-sig');"
                  "print(json.dumps({'enabled':c.getboolean('auto','auto_actions'),'target':c.getint('auto','auto_target_online_count')}))")
        output = subprocess.check_output(["wsl.exe", "-d", "dnf-linux", "--", "python3", "-B", "-c", script, runtime["robot"]["config"]], timeout=20)
        return json.loads(output.decode("utf-8"))

    def disk_snapshot(name):
        return disk_configuration(runtime, directory / (name + ".private.ini"))

    def snapshot(phase):
        browser.evaluate("refreshAll().then(()=>true)")
        auto = browser.evaluate("api('autoStatus').then(resultOf)")
        status = browser.evaluate("api('robotsStatus',{count:1000}).then(resultOf)")
        rows = [{key: row.get(key) for key in ("uid", "cid", "online", "actor_attached", "actor_state", "robot_state")}
                for row in status.get("robots", [])]
        with conn.cursor() as cur:
            cur.execute("SELECT DISTINCT l.m_id AS uid FROM taiwan_login.login_account_3 l "
                        "JOIN d_starsky.Dummylist d ON d.UID=l.m_id WHERE l.login_status<>0 ORDER BY l.m_id")
            database = [row["uid"] for row in cur.fetchall()]
        value = {"at": datetime.now(timezone.utc).isoformat(), "phase": phase, "auto": auto,
                 "scheduler": browser.evaluate("api('schedulerStatus').then(resultOf)"),
                 "status": {"running": status.get("running"), "robots": rows}, "database_online": database,
                 "rendered": browser.evaluate("({online:byId('mOnline').textContent,rows:document.querySelectorAll('#tbl tbody tr').length,loaded:currentRows.length})"),
                 "player_uid": player, "player_offline": player_state(), "roster_unchanged": roster() == expected_roster}
        with (directory / "samples.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(value, ensure_ascii=False) + "\n")
        facts["last_sample"] = value
        save()
        return value

    def await_target(phase, count, configured, enabled, stable_seconds=4):
        deadline, since = time.monotonic() + timeout, None
        while True:
            current = snapshot(phase)
            matches = target_matches(current, count, configured, enabled)
            since = (since or time.monotonic()) if matches else None
            if since is not None and time.monotonic() - since >= stable_seconds:
                facts["phases"][phase] = {"passed": True, "stable_seconds": time.monotonic() - since, "sample": current}
                save()
                return current
            if time.monotonic() >= deadline:
                facts["phases"][phase] = {"passed": False, "sample": current}
                raise RuntimeError("Scheduler state did not reach its bounded target: " + phase)
            time.sleep(2)

    def auto_form(count, enabled):
        nonlocal touched
        touched = True
        browser.evaluate("openAutoDialog().then(()=>true)")
        wait(browser, "!!document.getElementById('autoTarget')&&!busy")
        browser.evaluate("byId('autoTarget').value=" + str(count) + ";byId('autoEnabled').checked=" + str(enabled).lower() + ";true")
        browser.evaluate("document.querySelector('#modalFoot button" + (".primary" if enabled else "") + "').click();true")
        wait(browser, "!busy")
        after = browser.evaluate("api('robotConfigGet').then(resultOf).then(x=>x.config)")
        if after["auto_actions"] is not enabled or after["auto_target_online_count"] != count:
            raise RuntimeError("Web settings did not save the selected automatic mode/target")
        if disk_auto() != {"enabled": enabled, "target": count}:
            raise RuntimeError("Persisted scheduler configuration differs from Web settings")

    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM d_starsky.Dummylist WHERE UID=%s", (player,))
            human_row = cur.fetchone()
            cur.execute("SELECT charac_no FROM taiwan_cain.charac_info WHERE m_id=%s AND delete_flag=0 ORDER BY charac_no", (player,))
            human_cids = [row["charac_no"] for row in cur.fetchall()]
            if not human_cids or not player_state():
                raise ValueError("Expected an offline owned client with existing characters")
            source_before = {str(cid): source_fingerprints(cur, cid, player) for cid in human_cids}
        browser = Browser(workspace / "x/dnf-tool/browser-profile")
        open_robot_page(browser, runtime["web_url"])
        browser.evaluate("byId('autoRefreshInterval').value='off';toggleAutoRefresh();true")
        initial = browser.evaluate("api('autoStatus').then(resultOf)")
        state = browser.evaluate("api('robotsStatus',{count:1000}).then(resultOf)")
        if initial.get("enabled") or initial.get("actors") or initial.get("running") or any(row.get("online") for row in state.get("robots", [])):
            raise ValueError("Scheduler cycle requires manual mode with no existing sessions")
        config_before = browser.evaluate("api('robotConfigGet').then(resultOf).then(x=>x.config)")
        facts["disk_before"] = disk_snapshot("robot-config-before")
        facts["before_auto"] = initial
        facts["before_config"] = config_before
        before_roster = roster()
        expected_roster = [row for row in before_roster if row["uid"] != player]
        if len(expected_roster) < target or any(row["uid"] <= 0 or row["cid"] <= 0 for row in expected_roster):
            raise ValueError("Enough existing real Robot candidates are required; this cycle does not create fixtures")
        facts["expected_roster"] = expected_roster
        facts["fixture"] = {"player_uid": player, "status": "prepared", "row_present": human_row is not None,
                            "row_sha256": fingerprint(human_row), "human_sources": source_before, "roster_before": before_roster}
        (directory / "player-row.private.json").write_text(json.dumps(human_row, ensure_ascii=False, indent=2), encoding="utf-8")
        save()
        if human_row is not None:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM d_starsky.Dummylist WHERE UID=%s", (player,))
                if cur.rowcount != 1:
                    raise ValueError("Human candidate changed before fixture exclusion")
        facts["fixture"]["status"] = "applied"
        save()
        auto_form(target, True)
        await_target("fill", target, target, True)
        print("scheduler fill reached", file=sys.stderr, flush=True)
        stable_start = time.monotonic()
        recovery_limit = min(timeout, facts["last_sample"]["scheduler"]["online_fill_timeout_sec"])
        if recovery_limit <= 0:
            raise ValueError("Missing bounded scheduler fill policy")
        gaps = {}
        recovered = []
        samples = 0
        while True:
            current = snapshot("stable")
            for retry in range(3):
                if observation_consistent(current):
                    break
                time.sleep(0.2)
                current = snapshot("stable-coherency-retry")
            pending = store_transition_uids(current, target)
            if pending is None:
                raise RuntimeError("Unaccounted or inconsistent scheduler session loss during steady observation")
            now = time.monotonic()
            track_store_transitions(gaps, pending, recovered, now, recovery_limit)
            samples += 1
            facts["store_transitions"] = {"recovery_limit_seconds": recovery_limit, "recovered": recovered, "pending_uids": sorted(gaps)}
            if now - stable_start >= timeout and not gaps:
                break
            if now - stable_start > timeout + recovery_limit:
                raise RuntimeError("Steady observation ended with unresolved store session transitions")
            time.sleep(2)
        facts["checks"]["target_maintained_with_bounded_store_transitions"] = True
        facts["stable_observation"] = {"seconds": time.monotonic() - stable_start, "samples": samples}
        try:
            screen = browser.call("Page.captureScreenshot", {"format": "png"})
            (directory / "stable-web.png").write_bytes(base64.b64decode(screen["data"]))
        except Exception as error:
            facts["optional_screenshot_error"] = str(error)
        auto_form(lower, True)
        await_target("lower", lower, lower, True)
        print("scheduler lower reached", file=sys.stderr, flush=True)
        auto_form(target, True)
        await_target("refill", target, target, True)
        print("scheduler refill reached", file=sys.stderr, flush=True)
        auto_form(config_before["auto_target_online_count"], False)
        await_target("drain", 0, config_before["auto_target_online_count"], False)
        facts["checks"].update({"fill_lower_refill_drain": True, "no_new_characters": facts["last_sample"]["auto"]["created"] == initial["created"]})
    except Exception as error:
        facts["error"] = str(error)
    finally:
        try:
            if browser is not None and config_before is not None and touched:
                auto_form(config_before["auto_target_online_count"], False)
                await_target("cleanup_drain", 0, config_before["auto_target_online_count"], False)
            if browser is not None and config_before is not None:
                facts["config_after"] = browser.evaluate("api('robotConfigGet').then(resultOf).then(x=>x.config)")
                facts["disk_after"] = disk_snapshot("robot-config-after")
                facts["checks"]["configuration_restored"] = facts["disk_after"]["values_sha256"] == facts["disk_before"]["values_sha256"]
            if facts.get("fixture", {}).get("status") in ("prepared", "applied"):
                restore_candidate(conn, facts["fixture"], human_row)
                facts["fixture_restored"] = True
        except Exception as error:
            facts["restoration_error"] = str(error)
        if browser is not None:
            facts["browser_exceptions"] = browser.exceptions
            facts["checks"]["no_browser_exceptions"] = not browser.exceptions
            browser.close()
        conn.close()
        facts["passed"] = bool(facts["checks"]) and all(facts["checks"].values()) and facts["fixture_restored"] and not facts.get("error") and not facts.get("restoration_error")
        facts["scope"] = "Real Web fill/steady/lower/refill/stop, actor state and independent database logins, with restored human candidate exclusion; not capacity, restart persistence, market or complete scheduler acceptance"
        facts["finished_at"] = datetime.now(timezone.utc).isoformat()
        save()
    print(json.dumps(facts, ensure_ascii=False, indent=2))
    return 0 if facts["passed"] else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
