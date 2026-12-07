"""Use the real GM GUI against an active client; retain client frames for review."""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from owned_assets import is_owned_linux_database


def cycle_matches(facts):
    """Require independent UI commands, game acknowledgements and exact asset restoration."""
    try:
        if facts["queue_clear"] is not True:
            return False
        uid, target, other = facts["uid"], facts["target_cid"], facts["other_cid"]
        before, changed, after = facts["before"], facts["changed"], facts["after"]
        amount = before[str(target)]["coin"] + 2
        expected = deepcopy(before)
        expected[str(target)]["coin"] = amount
        wrong, applied, restored = (facts["commands"][key] for key in ("wrong_active", "change", "restore"))
        if (target == other or set(before) != {str(target), str(other)} or facts["wrong_after"] != before
                or changed != expected or after != before or before[str(target)]["coin"] <= 0):
            return False
        if any(not {"money", "coin", "inventory_sha256"}.issubset(row) or not isinstance(row["inventory_sha256"], str)
               or len(row["inventory_sha256"]) != 64 for row in before.values()):
            return False
        if len({row["token"] for row in (wrong, applied, restored) if row.get("token")}) != 3:
            return False
        for row, cid in ((wrong, other), (applied, target), (restored, target)):
            if row["m_id"] != uid or row["charac_no"] != cid or row["operation"] != "set_coin":
                return False
        return (wrong["state"] == "rejected" and wrong["note"] == "wrong_active_character"
                and wrong["amount"] == before[str(other)]["coin"] + 2
                and any("wrong_active_character" in line and "未执行" in line for line in wrong["ui_log"])
                and all(row["state"] == "done" and row["note"] == "saved" for row in (applied, restored))
                and all(any("设置复活币 完成" in line for line in row["ui_log"]) for row in (applied, restored))
                and (applied["amount"], applied["before_value"], applied["after_value"]) == (amount, before[str(target)]["coin"], amount)
                and (restored["amount"], restored["before_value"], restored["after_value"]) == (before[str(target)]["coin"], amount, before[str(target)]["coin"]))
    except (KeyError, TypeError, AttributeError):
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--server-platform", required=True, choices=("windows", "linux"))
    parser.add_argument("--uid", required=True, type=int)
    parser.add_argument("--target-cid", required=True, type=int)
    parser.add_argument("--other-cid", required=True, type=int)
    parser.add_argument("--observation-dir", required=True, type=Path)
    args = parser.parse_args()
    workspace, directory = args.workspace.resolve(), args.observation_dir.resolve()
    if (not directory.is_relative_to(workspace / "x/dnf-tool") or (directory / "facts.json").exists()
            or min(args.uid, args.target_cid, args.other_cid) <= 0 or args.target_cid == args.other_cid):
        parser.error("Use distinct existing characters and a fresh owned observation directory")
    directory.mkdir(parents=True, exist_ok=True)
    settings = json.loads((workspace / "x/dnf-tool/environment.json").read_text(encoding="utf-8-sig"))
    sys.path[:0] = settings.get("python_dependency_paths", [])
    from inventory_fixture import unpack_inventory
    from product_checks import gm_build_identity, sha256
    from runtime_context import runtime_session
    runtime = runtime_session(workspace, args.server_platform)
    source = workspace / "src/dnf-gm"
    if subprocess.check_output(["git", "-C", str(source), "status", "--porcelain"], text=True).strip():
        raise ValueError("Use a verified clean GM source and binary")
    commit = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    identity = gm_build_identity(Path(settings["gm_build"]), commit)
    build = workspace / "x/dnf-tool/sessions/gm"
    if sha256(build / "DNF_GM.exe") != identity["sha256"]:
        raise ValueError("The GM session binary differs from its verified build")
    os.environ["DNF_GM_BUILD"] = str(build)
    sys.path.insert(0, str(source / "tools"))
    from regress import core
    from regress.cases_char import _first_row_xy, _log_mark, _log_since
    client_state = json.loads((workspace / "x/dnf-tool/sessions/client/state.json").read_text(encoding="utf-8"))
    if str(client_state["account"]) != str(args.uid) or len(client_state.get("game_pids", [])) != 1:
        raise ValueError("The recorded actual client does not match the target account")
    client_pid = client_state["game_pids"][0]
    connection = core.db()
    cursor = connection.cursor()
    process = window = None
    facts = {"started_at": datetime.now(timezone.utc).isoformat(), "runtime": runtime, "gm_binary": identity,
             "uid": args.uid, "target_cid": args.target_cid, "other_cid": args.other_cid,
             "client_pid": client_pid, "commands": {}, "frames": {}, "backend_passed": False,
             "fixture_restored": False, "client_visual_review_required": True}

    def save():
        (directory / "facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding="utf-8")

    def snapshot():
        cursor.execute("SELECT charac_no,money,coin,inventory FROM taiwan_cain_2nd.inventory WHERE charac_no IN (%s,%s)", (args.target_cid, args.other_cid))
        return {str(cid): {"money": money, "coin": coin, "inventory_sha256": hashlib.sha256(unpack_inventory(blob)).hexdigest()}
                for cid, money, coin, blob in cursor.fetchall()}

    def tokens():
        cursor.execute("SELECT token FROM d_taiwan.dnf_gm_online_v1 WHERE m_id=%s", (args.uid,))
        return {row[0] for row in cursor.fetchall()}

    def command(cid, amount, label):
        cursor.execute("SELECT charac_name FROM taiwan_cain.charac_info WHERE charac_no=%s AND m_id=%s AND delete_flag=0", (cid, args.uid))
        row = cursor.fetchone()
        if row is None:
            raise ValueError("The selected character no longer belongs to this account")
        name = core.game_text(row[0])
        core.set_text(core.u.GetDlgItem(window, 108), name)
        core.press(core.u.GetDlgItem(window, 109), 0)
        if not core.wait_until(lambda: core.rows(core.u.GetDlgItem(window, 113)) == 1, 15, .1):
            raise RuntimeError("Character name did not select one actual list row")
        listing = core.u.GetDlgItem(window, 113)
        core.switch(window, 8)
        def selected():
            if core.txt(core.ctl(window, 1801), 64) == name and core.u.IsWindowEnabled(core.ctl(window, 1806)):
                return True
            if core.rows(listing) == 1:
                core.click_at(listing, *_first_row_xy(listing), .2)
            return False
        if not core.wait_until(selected, 15, .3):
            raise RuntimeError("The exact selected character has no ready online coin control")
        existing, mark = tokens(), _log_mark()
        facts["attempt"] = {"label": label, "cid": cid, "amount": amount, "at": datetime.now(timezone.utc).isoformat()}
        save()
        control = core.ctl(window, 1806)
        core.set_text(control, str(amount))
        core.u.SendMessageW(control, core.WM_KILLFOCUS, 0, 0)
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            cursor.execute("SELECT token,m_id,charac_no,operation,amount,state,note,before_value,after_value "
                           "FROM d_taiwan.dnf_gm_online_v1 WHERE m_id=%s AND operation='set_coin'", (args.uid,))
            rows = [dict(zip(("token", "m_id", "charac_no", "operation", "amount", "state", "note", "before_value", "after_value"), row))
                    for row in cursor.fetchall() if row[0] not in existing]
            if len(rows) > 1:
                raise RuntimeError("Multiple online coin commands appeared; do not repeat the action")
            if rows and rows[0]["state"] in ("done", "rejected", "unknown"):
                result = rows[0]
                core.wait_until(lambda: ("wrong_active_character" in _log_since(mark) if result["state"] == "rejected"
                                       else "复活币" in _log_since(mark)), 3, .1)
                result["ui_status"] = core.txt(core.u.GetDlgItem(window, 191), 1024)
                result["ui_log"] = [line for line in _log_since(mark).splitlines() if "复活币" in line or "wrong_active_character" in line][-6:]
                facts["commands"][label] = result
                save()
                return result
            time.sleep(.1)
        raise TimeoutError("The submitted online command has no terminal acknowledgement; inspect it before retrying")

    def capture(label):
        identifier = "gm-coin-" + hashlib.sha256(str(directory).encode()).hexdigest()[:8] + "-" + label
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=os.pathsep.join(settings.get("python_dependency_paths", [])))
        result = subprocess.run([sys.executable, "-B", str(workspace / "src/dnf-tool/tools/client_session.py"), "status",
            "--workspace", str(workspace), "--server-platform", args.server_platform, "--label", identifier],
            capture_output=True, check=True, env=env, timeout=30)
        state = json.loads(result.stdout.decode("utf-8"))
        if state.get("game_pids") != [client_pid] or state.get("phase") != "running" or not state.get("screenshot"):
            raise RuntimeError("The same owned client did not supply a real frame")
        path = Path(state["screenshot"])
        facts["frames"][label] = {"path": str(path), "sha256": sha256(path)}
        save()

    try:
        cursor.execute("SELECT @@datadir")
        datadir = str(cursor.fetchone()[0]).replace("\\", "/").rstrip("/")
        if args.server_platform == "linux" and not is_owned_linux_database(datadir):
            raise ValueError("The GM does not target the owned Linux database")
        if args.server_platform == "windows" and not Path(datadir).resolve().is_relative_to(Path(runtime["instance"]).resolve()):
            raise ValueError("The GM does not target the owned Windows database")
        cursor.execute("SELECT login_status,m_channel_no FROM taiwan_login.login_account_3 WHERE m_id=%s", (args.uid,))
        if cursor.fetchone() != (1, 3011):
            raise ValueError("The actual client must be active in channel 3011")
        cursor.execute("SELECT COUNT(*) FROM d_taiwan.dnf_gm_online_v1 WHERE m_id=%s AND state NOT IN ('done','rejected')", (args.uid,))
        if cursor.fetchone()[0]:
            raise ValueError("An unresolved online command already exists; inspect it before another action")
        facts["before"] = snapshot()
        if set(facts["before"]) != {str(args.target_cid), str(args.other_cid)} or any(
            not 1 <= row["coin"] <= 2147483645 for row in facts["before"].values()):
            raise ValueError("Two existing positive restorable coin balances are required")
        save()
        quoted = str(build / "DNF_GM.exe").replace("'", "''")
        active = subprocess.check_output(["powershell.exe", "-NoProfile", "-Command",
            "Get-CimInstance Win32_Process -Filter \"Name='DNF_GM.exe'\" | Where-Object { $_.ExecutablePath -eq '" + quoted + "' } | Select-Object -ExpandProperty ProcessId"],
            text=True, creationflags=subprocess.CREATE_NO_WINDOW).strip()
        if active:
            raise ValueError("A GM session is already active; preserve it")
        process, window = core.boot(connect=True, wait=0)
        facts["gm_pid"] = process.pid
        if not core.wait_until(lambda: core.rows(core.u.GetDlgItem(window, 113)) > 0, 20, .1):
            raise RuntimeError("GM did not populate its actual character list")
        capture("before")
        wrong = command(args.other_cid, facts["before"][str(args.other_cid)]["coin"] + 2, "wrong_active")
        facts["wrong_after"] = snapshot()
        if wrong["state"] != "rejected" or wrong["note"] != "wrong_active_character" or facts["wrong_after"] != facts["before"]:
            raise RuntimeError("The wrong active character was not cleanly rejected")
        applied = command(args.target_cid, facts["before"][str(args.target_cid)]["coin"] + 2, "change")
        if applied["state"] != "done" or applied["note"] != "saved":
            raise RuntimeError("The online change was not saved by the original game")
        facts["changed"] = snapshot()
        capture("changed")
    except Exception as error:
        facts["error"] = str(error)
    finally:
        if process is not None and "change" in facts["commands"] and facts["commands"]["change"]["state"] == "done":
            try:
                command(args.target_cid, facts["before"][str(args.target_cid)]["coin"], "restore")
                capture("restored")
            except Exception as error:
                facts["restoration_error"] = str(error)
        if "before" in facts:
            facts["after"] = snapshot()
            cursor.execute("SELECT COUNT(*) FROM d_taiwan.dnf_gm_online_v1 WHERE m_id=%s AND state NOT IN ('done','rejected')", (args.uid,))
            facts["queue_clear"] = cursor.fetchone()[0] == 0
            attempted = facts.get("attempt", {}).get("label")
            acknowledged = attempted not in ("change", "restore") or attempted in facts["commands"]
            facts["fixture_restored"] = facts["after"] == facts["before"] and facts["queue_clear"] and acknowledged
        if process is not None:
            core.u.PostMessageW(window, core.WM_CLOSE, 0, 0)
            try:
                facts["gm_exit_code"] = process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                facts["close_error"] = "The same owned GM remains alive; inspect its recorded PID"
        facts["backend_passed"] = not facts.get("error") and not facts.get("restoration_error") and cycle_matches(facts) and facts.get("gm_exit_code") == 0
        facts["finished_at"] = datetime.now(timezone.utc).isoformat()
        facts["scope"] = "Real GUI wrong-active rejection and original/+2/original coin cycle, original game saved acknowledgements and two character assets; client frames require visual review"
        save()
        cursor.close()
        connection.close()
    print(json.dumps(facts, ensure_ascii=False, indent=2))
    return 0 if facts["backend_passed"] else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
