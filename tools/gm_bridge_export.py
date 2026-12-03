"""Export the current GM bridge through its actual GUI and folder picker."""
import argparse
import configparser
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


FILES = ("dnf-gm-online.lua", "gm-online.private.json", "桥接说明.txt")


def verify_export(directory, source, connection, channel):
    actual = json.loads((directory / FILES[1]).read_text(encoding="utf-8-sig"))
    checks = {
        "script_matches_current_source": (directory / FILES[0]).read_bytes() == source.read_bytes(),
        "database_connection_matches": all(actual.get(key) == connection[key] for key in ("host", "port", "user", "password")),
        "channel_matches": actual.get("channel") == channel,
        "guide_present": bool((directory / FILES[2]).read_bytes()),
    }
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--server-platform", required=True, choices=("windows", "linux"))
    parser.add_argument("--observation-dir", required=True, type=Path)
    parser.add_argument("--channel", type=int, default=3011)
    args = parser.parse_args()
    workspace, directory = args.workspace.resolve(), args.observation_dir.resolve()
    if not directory.is_relative_to(workspace / "x/dnf-tool") or (directory / "facts.json").exists():
        parser.error("Use a fresh observation under this workspace's x/dnf-tool")
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / "export"
    destination.mkdir()
    settings = json.loads((workspace / "x/dnf-tool/environment.json").read_text(encoding="utf-8-sig"))
    sys.path[:0] = settings.get("python_dependency_paths", [])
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
        raise ValueError("The existing GM session binary differs from its verified build")
    os.environ["DNF_GM_BUILD"] = str(build)
    sys.path.insert(0, str(source / "tools"))
    import ctypes
    from ctypes import wintypes as wt
    from regress import core
    cfg = configparser.RawConfigParser()
    cfg.read(build / "config/settings.ini", encoding="utf-8-sig")
    connection = {"host": cfg.get("db", "host"), "port": cfg.getint("db", "port"),
                  "user": cfg.get("db", "user"), "password": cfg.get("db", "pwd")}
    facts = {"started_at": datetime.now(timezone.utc).isoformat(), "runtime": runtime,
             "gm_binary": identity, "checks": {}, "passed": False}
    process = window = None

    def owned_windows(class_name=None):
        result = []
        def each(hwnd, unused):
            owner = wt.DWORD()
            core.u.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if (owner.value == process.pid and core.u.IsWindowVisible(hwnd)
                    and (class_name is None or core.cls_of(hwnd) == class_name)):
                result.append(hwnd)
            return True
        core.u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)(each), 0)
        return result

    try:
        # Do not terminate another live test session to acquire the GUI.
        quoted = str(build / "DNF_GM.exe").replace("'", "''")
        query = ("Get-CimInstance Win32_Process -Filter \"Name='DNF_GM.exe'\" | "
                 "Where-Object { $_.ExecutablePath -eq '" + quoted + "' } | Select-Object -ExpandProperty ProcessId")
        active = subprocess.check_output(["powershell.exe", "-NoProfile", "-Command", query], text=True,
                                         creationflags=subprocess.CREATE_NO_WINDOW).strip()
        if active:
            raise ValueError("The explicit GM session already has a live process; preserve it")
        process, window = core.boot(connect=True, wait=0)
        facts["pid"] = process.pid
        if not core.wait_until(lambda: core.rows(core.u.GetDlgItem(window, 113)) > 0, 20, .1):
            raise RuntimeError("GM did not connect and populate its actual character list")
        facts["checks"]["connected"] = True
        core.switch(window, 11)
        core.press(core.ctl(window, 2106), 0)
        if not core.wait_until(lambda: any(core.u.GetDlgItem(w, 6102) for w in owned_windows("DnfDlg")), 10, .1):
            raise RuntimeError("Bridge guide did not open")
        bridge = next(w for w in owned_windows("DnfDlg") if core.u.GetDlgItem(w, 6102))
        facts["checks"]["guide_rendered"] = "dofile('/dp2/dnf-gm-online.lua')" in core.txt(core.u.GetDlgItem(bridge, 6100), 4096)
        core.press(core.u.GetDlgItem(bridge, 6102), 0)
        if not core.wait_until(lambda: bool(owned_windows("#32770")), 10, .1):
            raise RuntimeError("Folder picker did not open")
        picker = owned_windows("#32770")[0]
        edits = [child for child in core.kids(picker) if core.cls_of(child) == "Edit" and core.u.IsWindowVisible(child)]
        if len(edits) != 1:
            raise RuntimeError("Expected the folder picker's single path edit")
        # WM_SETTEXT is marshalled by Windows. Custom pointer messages such as
        # BFFM_SETSELECTIONW are unsafe across processes and must not be used.
        core.set_text(edits[0], str(destination))
        core.press(core.u.GetDlgItem(picker, 1), 0)
        if not core.wait_until(lambda: all((destination / name).is_file() for name in FILES), 15, .1):
            raise RuntimeError("The real export did not produce all three files")
        facts["checks"].update(verify_export(destination, source / "src/gm_bridge.lua", connection, args.channel))
        facts["files"] = {name: {"sha256": hashlib.sha256((destination / name).read_bytes()).hexdigest(),
                                 "size": (destination / name).stat().st_size} for name in FILES}
        def confirmations():
            return [top for top in owned_windows("#32770")
                    if any("已导出脚本" in core.txt(child, 2048) for child in core.kids(top))]
        if not core.wait_until(lambda: bool(confirmations()), 5, .1):
            raise RuntimeError("GM did not confirm the completed export")
        facts["checks"]["success_feedback"] = True
        facts["feedback_windows"] = [{"hwnd": dialog, "title": core.txt(dialog, 256),
            "buttons": [{"id": core.u.GetDlgCtrlID(child), "text": core.txt(child, 128)}
                        for child in core.kids(dialog) if core.cls_of(child) == "Button"]}
            for dialog in confirmations()]
        for dialog in confirmations():
            core.u.PostMessageW(dialog, core.WM_CLOSE, 0, 0)
        if not core.wait_until(lambda: not owned_windows("#32770"), 5, .1):
            facts["remaining_dialogs"] = [{"hwnd": dialog, "class": core.cls_of(dialog),
                "title": core.txt(dialog, 256)} for dialog in owned_windows("#32770")]
            raise RuntimeError("Export confirmation did not close")
        core.u.PostMessageW(bridge, core.WM_CLOSE, 0, 0)
        facts["checks"]["dialogs_closed"] = core.wait_until(
            lambda: not owned_windows("#32770") and not owned_windows("DnfDlg"), 10, .1)
    except Exception as error:
        facts["error"] = str(error)
    finally:
        if process is not None:
            # Normal close only. An observation timeout never authorizes a
            # second GM or a forced termination of this process.
            for dialog in owned_windows("#32770") + owned_windows("DnfDlg"):
                core.u.PostMessageW(dialog, core.WM_CLOSE, 0, 0)
            if window:
                core.u.PostMessageW(window, core.WM_CLOSE, 0, 0)
            try:
                facts["exit_code"] = process.wait(timeout=15)
                facts["checks"]["normal_exit"] = facts["exit_code"] == 0
            except subprocess.TimeoutExpired:
                facts["checks"]["normal_exit"] = False
                facts["close_error"] = "Owned GM remains alive after normal close; inspect its recorded PID"
        facts["passed"] = not facts.get("error") and bool(facts["checks"]) and all(facts["checks"].values())
        facts["finished_at"] = datetime.now(timezone.utc).isoformat()
        facts["scope"] = "Actual bridge guide, folder picker and exported source/configuration identity; no bridge deployment or online edit proven"
        (directory / "facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(facts, ensure_ascii=False, indent=2))
    return 0 if facts["passed"] else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
