"""Prepare and reuse one owned Windows session for many acceptance batches."""
import argparse
import configparser
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import urllib.request


def now():
    return datetime.now(timezone.utc).isoformat()


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def read_ini(path):
    content = path.read_bytes()
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str
    parser.read_string(content.decode("utf-16" if content[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"))
    return parser


def exclude_generated(directory, names):
    excluded = []
    for name in names:
        if name in {".mysql", "service-logs", ".instance.lock", "logs", "log", "tmp", "state", "pid", "__pycache__"}:
            excluded.append(name)
        elif name.startswith("core"):
            path = Path(directory) / name
            if path.is_file():
                with path.open("rb") as stream:
                    header = stream.read(18)
                if header[:4] == b"\x7fELF" and header[16:18] == b"\x04\x00":
                    excluded.append(name)
    return excluded


def prepare_fixture(source, instance):
    """Restore required empty directories and configure only the owned copy."""
    restored = []
    for folder, subdirectories, _ in os.walk(source):
        for name in list(subdirectories):
            if name in {"logs", "log", "tmp", "state", "pid"}:
                relative = (Path(folder) / name).relative_to(source)
                (instance / relative).mkdir(parents=True, exist_ok=True)
                subdirectories.remove(name)
                restored.append(str(relative))
            elif name in {".mysql", "service-logs", "__pycache__"}:
                subdirectories.remove(name)
    stale = []
    for file in (instance / "home/neople").rglob("*.pid"):
        if file.parent.name == "pid" and file.is_relative_to(instance):
            stale.append(str(file.relative_to(instance)))
            file.unlink()
    main_config = instance / "robot/conf/config.ini"
    if main_config.is_file():
        cfg = read_ini(main_config)
        cfg["Ports"]["RobotAPI"], cfg["Ports"]["Web"] = "8111", "8112"
        cfg["Robot"]["DfGameR"] = str(instance / "home/neople/game/df_game_r")
        cfg["Services"]["Root"] = str(instance / "home/neople")
        if "RunScript" in cfg["Services"]:
            script = Path(cfg["Services"]["RunScript"])
            if script.is_absolute() and script.is_relative_to(source):
                cfg["Services"]["RunScript"] = str(instance / script.relative_to(source))
        with main_config.open("w", encoding="utf-8") as output:
            cfg.write(output)
    return {"at": now(), "empty_runtime_directories": restored, "stale_pids_removed": stale}


def controller_handle(pid, package):
    """Pin process identity before closing; a destroyed edit is not an owner change."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes, kernel.OpenProcess.restype = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    handle = kernel.OpenProcess(0x100000 | 0x1000, False, pid)
    if not handle:
        error = ctypes.get_last_error()
        if error == 87:  # PID no longer exists.
            return kernel, None
        raise ctypes.WinError(error)
    try:
        image = ctypes.create_unicode_buffer(32768)
        length = wintypes.DWORD(len(image))
        if not kernel.QueryFullProcessImageNameW(handle, 0, image, ctypes.byref(length)):
            raise ctypes.WinError(ctypes.get_last_error())
        if Path(image.value).resolve() != (package / "DNF-Native.exe").resolve():
            raise ValueError("Recorded PID now belongs to a different executable")
    except BaseException:
        kernel.CloseHandle(handle)
        raise
    return kernel, handle


def overview(state):
    names = ("phase", "instance", "package", "pid", "started_at", "initialized_at", "initialization_seconds",
             "stopped_at", "controller_alive_now", "window_response_ms", "web_http_now", "checked_at")
    return {key: state[key] for key in names if key in state}


def record_log_baseline(instance, directory):
    files = {}
    for folder in (instance / 'home/neople/game/log', instance / 'service-logs', instance / '.mysql'):
        if folder.exists():
            for path in folder.rglob('*'):
                if path.is_file() and ('log' in path.name or path.suffix == '.init'):
                    info = path.stat()
                    files[str(path)] = {'size': info.st_size, 'mtime_ns': info.st_mtime_ns}
    path = directory / ('logs-before-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.json')
    save(path, {'at': now(), 'files': files})
    return str(path)


def confirm_running(state, state_path, window, gui, channel_probe, stun_probe):
    """Confirm an existing launch after a failed observation, without launching anything."""
    if state["phase"] not in ("starting", "running") or not window:
        raise ValueError("Confirmation requires the existing starting/running controller")
    kernel, handle = controller_handle(state["pid"], Path(state["package"]))
    if not handle:
        raise ValueError("The recorded controller has exited")
    try:
        manifest = read_ini(Path(state["instance"]) / "services.ini")
        require_robot = manifest.has_section("robot") and manifest["robot"].get("enabled") == "1"
        if "应用已初始化" not in gui.service_row(window, "game"):
            raise ValueError("The same original game is not initialized; keep observing its current process")
        if require_robot and "进程运行中" not in gui.service_row(window, "robot"):
            raise ValueError("The enabled Robot is not running")
        protocols = {"channel_protocol": channel_probe(7001), "stun_protocol": stun_probe()}
        facts = {"at": now(), "prior_phase": state["phase"], "controller_pid": state["pid"],
                 "launch_performed": False, "rows": gui.rows(window), **protocols}
        state.update(phase="running", initialized_at=facts["at"], rows=facts["rows"], **protocols)
        state.setdefault("confirmations", []).append(facts)
        save(state_path, state)
        return facts
    finally:
        kernel.CloseHandle(handle)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "repair-fixture", "start", "confirm", "status", "stop"))
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--package", type=Path)
    args = parser.parse_args()
    if os.name != "nt":
        raise ValueError("Windows session must run on Windows")
    workspace = args.workspace.resolve()
    root = workspace / "x/dnf-tool/sessions/windows"
    root.mkdir(parents=True, exist_ok=True)
    state_path = root / "state.json"
    profile = json.loads((workspace / "src/dnf-tool/acceptance-profile.json").read_text(encoding="utf-8"))
    sys.path.insert(0, str(workspace / "src/dnf-native/tests"))
    import gui_support as gui
    from runtime_support import runtime_diagnostics
    from probe_core_protocols import channel, stun

    if args.action == "prepare":
        if not args.source or not args.package:
            raise ValueError("prepare requires --source and --package")
        if state_path.exists() or (root / "instance").exists():
            raise ValueError("Session already prepared; reuse its state instead of copying again")
        source, package = args.source.resolve(strict=True), args.package.resolve(strict=True)
        instance = root / "instance"
        started = time.monotonic()
        shutil.copytree(source, instance, ignore=exclude_generated)
        manifest = read_ini(instance / "services.ini")
        manifest["game"]["automatic"] = "1"
        manifest["robot"] = {"enabled": "1"}
        for security in ("zergsvr", "secagent", "gunnersvr"):
            manifest[security]["automatic"] = "0"
        with (instance / "services.ini").open("w", encoding="utf-16") as out:
            manifest.write(out)
        fixture = prepare_fixture(source, instance)
        state = {"phase": "prepared", "prepared_at": now(), "source": str(source),
                 "instance": str(instance), "package": str(package),
                 "prepare_seconds": round(time.monotonic() - started, 3), "pid": None,
                 "fixture": fixture}
        # Preserve the user's remembered selection, which the normal GUI updates.
        remembered = Path(os.environ["LOCALAPPDATA"]) / "DNF-Native/instances.ini"
        state["remembered_path"] = str(remembered)
        if remembered.is_file():
            shutil.copy2(remembered, root / "instances.before.ini")
        state["remembered_existed"] = remembered.is_file()
        save(state_path, state)
        print(json.dumps(overview(state), ensure_ascii=False))
        return 0

    state = json.loads(state_path.read_text(encoding="utf-8"))
    instance, package = Path(state["instance"]), Path(state["package"])

    def owned_window():
        if not state.get("pid"):
            return None
        found = next(iter(gui.windows(state["pid"], "DNFNativeController")), None)
        if found and Path(gui.title(gui.user.GetDlgItem(found, 101))).resolve() != instance.resolve():
            raise ValueError("Controller no longer owns this session instance")
        return found

    if args.action == "repair-fixture":
        if owned_window():
            raise ValueError("Stop session before fixture preparation")
        source = Path(state["source"])
        state.update(phase="prepared", fixture_repair=prepare_fixture(source, instance))
        save(state_path, state)
    elif args.action == "start":
        if owned_window():
            raise ValueError("Session already running; use status or a functional batch")
        if args.package:
            package = args.package.resolve(strict=True)
            for name in ("DNF-Native.exe", "resources/robot.exe", "resources/DNF_GM.exe"):
                if not (package / name).is_file():
                    raise ValueError("Package is missing " + name)
        for port in (3306, 8111, 8112, 10011):
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", port))
        if state.get("started_at"):
            keys = ("phase", "pid", "started_at", "initialized_at", "stopped_at", "diagnostics")
            state.setdefault("previous_runs", []).append({key: state[key] for key in keys if key in state})
        for key in ("stopped_at", "diagnostics", "initialized_at", "initialization_seconds", "rows",
                    "current_rows", "controller_alive_now", "checked_at", "window_response_ms", "web_http_now"):
            state.pop(key, None)
        log_baseline_path = record_log_baseline(instance, root)
        process = subprocess.Popen([str(package / "DNF-Native.exe"), "--instance", str(instance)],
                                   cwd=package, startupinfo=gui.hidden_startup(),
                                   creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
        state.update(phase="starting", pid=process.pid, started_at=now(), package=str(package),
                     log_baseline_path=log_baseline_path)
        save(state_path, state)
        window = gui.wait_for(owned_window, "owned native controller", 30)
        baseline = len(gui.log_text(window))
        started = time.monotonic()
        gui.click(window, 223)
        gui.ready(window, "已启动默认服务进程", profile["startup_timeout_seconds"], since=baseline)
        gui.wait_for(lambda: "应用已初始化" in gui.service_row(window, "game"), "fresh game initialization",
                     profile["startup_timeout_seconds"])
        state.update(phase="running", initialized_at=now(),
                     initialization_seconds=round(time.monotonic() - started, 3),
                     rows=gui.rows(window), channel_protocol=channel(7001), stun_protocol=stun())
        (root / "controller-start.txt").write_text(gui.log_text(window), encoding="utf-8")
        save(state_path, state)
    elif args.action == "confirm":
        confirm_running(state, state_path, owned_window(), gui, channel, stun)
    elif args.action == "stop":
        window = owned_window()
        kernel, handle = controller_handle(state["pid"], package) if state.get("pid") else (None, None)
        try:
            if window:
                (root / "controller-before-stop.txt").write_text(gui.log_text(window), encoding="utf-8")
                gui.user.PostMessageW(window, 0x0010, 0, 0)
            if handle:
                gui.wait_for(lambda: kernel.WaitForSingleObject(handle, 0) == 0,
                             "owned controller and services stop", profile["shutdown_timeout_seconds"])
        finally:
            if handle:
                kernel.CloseHandle(handle)
        state.update(phase="stopped", stopped_at=now(), diagnostics=runtime_diagnostics(instance))
        remembered = Path(state["remembered_path"])
        if state["remembered_existed"]:
            shutil.copy2(root / "instances.before.ini", remembered)
        elif remembered.is_file():
            remembered.unlink()
        save(state_path, state)
    else:
        window = owned_window()
        state["controller_alive_now"] = bool(window)
        state["checked_at"] = now()
        if window:
            state["current_rows"] = gui.rows(window)
            state["window_response_ms"] = gui.responsive(window)
            (root / "controller-current.txt").write_text(gui.log_text(window), encoding="utf-8")
        try:
            with urllib.request.urlopen("http://127.0.0.1:8112/", timeout=3) as response:
                state["web_http_now"] = response.status
        except OSError:
            state["web_http_now"] = None
        save(state_path, state)
    print(json.dumps(overview(state), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
