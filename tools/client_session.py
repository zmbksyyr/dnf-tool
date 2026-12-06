"""Reuse one private supplied client; original assets and configuration stay intact."""
import argparse
import configparser
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

from runtime_context import file_hash, runtime_session


class KeyboardInput(ctypes.Structure):
    _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class MouseInput(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG), ("data", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class InputUnion(ctypes.Union):
    _fields_ = [("keyboard", KeyboardInput), ("mouse", MouseInput)]


class Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("value", InputUnion)]


def keyboard(gui, vk, release=False):
    gui.user.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(Input), ctypes.c_int]
    flags = 8 | (2 if release else 0) | (1 if vk in (0x25, 0x26, 0x27, 0x28) else 0)
    event = Input()
    event.type = 1
    event.value.keyboard = KeyboardInput(0, gui.user.MapVirtualKeyW(vk, 0), flags, 0, 0)
    if gui.user.SendInput(1, ctypes.byref(event), ctypes.sizeof(event)) != 1:
        raise ctypes.WinError(ctypes.get_last_error())


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def prepare_client_settings(client):
    settings = client / "GameSettings.toml"
    content = settings.read_text(encoding="utf-8-sig")
    content, dproto = re.subn(r"(?m)^(\s*disable_dproto\s*=\s*)(true|false)", r"\g<1>true", content)
    content, mode = re.subn(r'(?m)^(\s*mode\s*=\s*)"(?:full|fixonly)"', r'\g<1>"fixonly"', content)
    content, handshake = re.subn(r"(?m)^(\s*stop_dproto_handshake\s*=\s*)(true|false)", r"\g<1>false", content)
    if dproto != 1 or mode != 1 or handshake != 1:
        raise ValueError("Cannot identify the client's Windows dproto/fixonly configuration")
    settings.write_text(content, encoding="utf-8")


def processes():
    command = "Get-CimInstance Win32_Process -Filter \"Name='DNF.exe'\" | Select-Object ProcessId,ExecutablePath | ConvertTo-Json -Compress"
    raw = subprocess.check_output(["powershell.exe", "-NoProfile", "-Command", command], text=True,
                                  creationflags=subprocess.CREATE_NO_WINDOW)
    data = json.loads(raw) if raw.strip() else []
    return [data] if isinstance(data, dict) else data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "align", "start", "status", "key", "type", "click", "hover", "stop"))
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--fixonly", action="store_true", help="Prepare the client with the legacy fixonly dproto settings")
    parser.add_argument("--account", default="test")
    parser.add_argument("--key", type=lambda value: int(value, 0))
    parser.add_argument("--hold", type=float, default=0.08)
    parser.add_argument("--x", type=int)
    parser.add_argument("--y", type=int)
    parser.add_argument("--button", choices=("left", "right"), default="left")
    parser.add_argument("--text")
    parser.add_argument("--clear", action="store_true")
    parser.add_argument("--label")
    parser.add_argument("--window", choices=("main", "chat"), default="main", help="Owned game window or its external chat")
    parser.add_argument("--server-platform", choices=("windows", "linux"), default="windows")
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    root = workspace / "x/dnf-tool/sessions/client"
    root.mkdir(parents=True, exist_ok=True)
    state_path = root / "state.json"
    sys.path.insert(0, str(workspace / "src/dnf-native/tests"))
    import gui_support as gui

    if args.action == "prepare":
        if state_path.exists() or (root / "instance").exists():
            raise ValueError("Client already prepared; reuse it")
        if not args.source:
            parser.error("prepare requires --source")
        runtime = runtime_session(workspace, args.server_platform)
        source = args.source.resolve(strict=True)
        client = root / "instance"
        client.mkdir()
        shared = {"Fonts", "ImagePacks2", "Music", "SoundPacks", "Video", "Script.pvf"}
        for entry in source.iterdir():
            if entry.name.startswith("Script.pvf-"):
                continue
            target = client / entry.name
            if entry.name in shared:
                target.symlink_to(entry.resolve(), target_is_directory=entry.is_dir())
            elif entry.is_dir():
                shutil.copytree(entry, target)
            else:
                shutil.copy2(entry, target)
        package, instance = Path(runtime["package"]), Path(runtime["instance"])
        shutil.copy2(package / "resources/DNFLogin.exe", client / "DNFLogin.exe")
        for source_name, target_name in (("privatekey.pem", "private_key.pem"), ("publickey.pem", "publickey.pem")):
            shutil.copy2(instance / "robot/keys" / source_name, client / target_name)
        server_pvf = instance / "home/neople/game/Script.pvf"
        (client / "Script.pvf").unlink()
        (client / "Script.pvf").symlink_to(server_pvf.resolve(strict=True))
        if args.fixonly:
            prepare_client_settings(client)
        state = {"phase": "prepared", "prepared_at": datetime.now(timezone.utc).isoformat(),
                 "client": str(client), "source": str(source), "platform": "windows",
                 "session_instance": runtime["instance"], "shared_assets": sorted(shared),
                 "pvf_sha256": file_hash(server_pvf), "settings_sha256": file_hash(client / "GameSettings.toml")}
        save(state_path, state)
        print(json.dumps(state, ensure_ascii=False, indent=2))
        return 0

    state = json.loads(state_path.read_text(encoding="utf-8"))
    client = Path(state["client"])

    def owned_pids():
        return [row["ProcessId"] for row in processes() if row.get("ExecutablePath") and
                Path(row["ExecutablePath"]).resolve() == (client / "DNF.exe").resolve()]

    if args.action == "align":
        if owned_pids():
            raise ValueError("Stop the owned client before aligning assets")
        if not client.resolve().is_relative_to(root.resolve()):
            raise ValueError("Client copy is outside this session")
        runtime = runtime_session(workspace, args.server_platform)
        server_pvf = Path(runtime["instance"]) / "home/neople/game/Script.pvf"
        before = file_hash(client / "Script.pvf")
        (client / "Script.pvf").unlink()
        (client / "Script.pvf").symlink_to(server_pvf.resolve(strict=True))
        after = file_hash(client / "Script.pvf")
        state.update(phase="prepared", game_pids=[], pvf_sha256=after,
                     asset_alignment={"before_pvf_sha256": before, "after_pvf_sha256": after,
                                      "at": datetime.now(timezone.utc).isoformat()})
        save(state_path, state)
    elif args.action == "start":
        if owned_pids():
            raise ValueError("Client already running; use status or input")
        runtime = runtime_session(workspace, args.server_platform)
        if runtime["instance"] != state["session_instance"]:
            raise ValueError("Prepared client belongs to a different server instance")
        server_pvf = Path(runtime["instance"]) / "home/neople/game/Script.pvf"
        client_hash, server_hash = file_hash(client / "Script.pvf"), file_hash(server_pvf)
        if client_hash != server_hash:
            raise ValueError("Client and server PVF differ; align the owned client before starting")
        config = configparser.ConfigParser(interpolation=None)
        config.read(Path(runtime["instance"]) / "robot/conf/config.ini", encoding="utf-8-sig")
        db = config["db"]
        launcher = subprocess.Popen([str(client / "DNFLogin.exe")], cwd=client,
                                    env=dict(os.environ, GAME_SERVER_IP="127.0.0.1"),
                                    creationflags=subprocess.CREATE_NO_WINDOW)
        state.update(phase="starting", launcher_pid=launcher.pid, account=args.account,
                     started_at=datetime.now(timezone.utc).isoformat(), pvf_sha256=server_hash,
                     settings_sha256=file_hash(client / "GameSettings.toml"),
                     server_runtime=runtime)
        state.pop("windows_now", None)
        state.pop("screenshot", None)
        save(state_path, state)
        window = gui.wait_for(lambda: next(iter(gui.windows(launcher.pid, "DNFLoginWndClass")), None), "owned launcher", 30)
        values = {1001: db["db_host"], 1002: db["db_port"], 1003: db["db_user_name"],
                  1004: db["db_password"], 1005: args.account,
                  1006: os.environ.get("DNF_TOOL_GAME_PASSWORD", "123456")}
        for identifier, value in values.items():
            buffer = ctypes.create_unicode_buffer(value)
            gui.user.SendMessageW(gui.user.GetDlgItem(window, identifier), 0x000C, 0, ctypes.addressof(buffer))
        gui.click(window, 1009)
        pids = gui.wait_for(owned_pids, "owned supplied game client", 45)
        # The launcher contains private connection fields. It is no longer
        # needed for observation once the owned game process has started.
        gui.user.ShowWindow(window, 0)
        state.update(phase="running", game_pids=pids)
        state.pop("stopped_at", None)
        save(state_path, state)
    elif args.action == "stop":
        closing = set()
        def stopped():
            pids = owned_pids()
            for pid in pids:
                for window in gui.windows(pid):
                    if window not in closing:
                        gui.user.PostMessageW(window, 0x0010, 0, 0)
                        closing.add(window)
            return not pids
        # A successful launcher can return before the game's first HWND exists.
        # Keep using the same process and send normal close when it creates one.
        gui.wait_for(stopped, "owned client exits normally", 45)
        for window in gui.windows(state.get("launcher_pid", 0), "DNFLoginWndClass"):
            gui.user.PostMessageW(window, 0x0010, 0, 0)
        state.update(phase="stopped", stopped_at=datetime.now(timezone.utc).isoformat(), game_pids=[])
        for key in ("windows_now", "screenshot", "screenshot_error"):
            state.pop(key, None)
        save(state_path, state)
    else:
        pids = owned_pids()
        state["game_pids"] = pids
        if not pids:
            state["phase"] = "exited"
        for key in ("screenshot", "screenshot_error"):
            state.pop(key, None)
        windows = [(pid, window) for pid in pids for window in gui.windows(pid) if gui.user.IsWindowVisible(window)]
        # A loading client can block WM_GETTEXT. Class/owner enumeration does
        # not synchronously call its window procedure.
        state["windows_now"] = [{"pid": pid, "hwnd": window, "class": gui.class_name(window)}
                                for pid, window in windows]
        state["checked_at"] = datetime.now(timezone.utc).isoformat()
        selected_class = "DNF_WND_CHAT" if args.window == "chat" else "地下城与勇士"
        window = next((window for _, window in windows if gui.class_name(window) == selected_class), None)
        if window:
            gui.user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
            rect = wintypes.RECT()
            gui.user.GetWindowRect(window, ctypes.byref(rect))
            if gui.user.IsIconic(window):
                gui.user.ShowWindow(window, 9)
            gui.user.GetForegroundWindow.restype = wintypes.HWND
            if gui.user.GetForegroundWindow() != window:
                gui.user.SetForegroundWindow(window)
            time.sleep(0.15)
            if args.action in ("key", "type", "click", "hover"):
                gui.user.GetForegroundWindow.restype = wintypes.HWND
                if gui.user.GetForegroundWindow() != window:
                    raise RuntimeError("Owned client did not receive input focus")
            if args.action == "key":
                if args.key is None or not 0 <= args.key <= 255 or not 0.01 <= args.hold <= 5:
                    parser.error("key requires a virtual key and a hold between 0.01 and 5 seconds")
                keyboard(gui, args.key)
                try:
                    time.sleep(args.hold)
                finally:
                    keyboard(gui, args.key, True)
            elif args.action in ("click", "hover"):
                if args.x is None or args.y is None or not 0 <= args.x < rect.right-rect.left or not 0 <= args.y < rect.bottom-rect.top:
                    parser.error("click/hover requires coordinates inside the owned client window")
                gui.user.SetCursorPos(rect.left + args.x, rect.top + args.y)
                # Let the game's frame-driven cursor consume the move before
                # pressing. Sending both immediately can target its old point.
                time.sleep(0.15)
                gui.user.WindowFromPoint.argtypes = [wintypes.POINT]
                gui.user.WindowFromPoint.restype = wintypes.HWND
                gui.user.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
                gui.user.GetAncestor.restype = wintypes.HWND
                hit = gui.user.WindowFromPoint(wintypes.POINT(rect.left + args.x, rect.top + args.y))
                if gui.user.GetForegroundWindow() != window or gui.user.GetAncestor(hit, 2) != window:
                    raise RuntimeError("Owned client mouse target is covered or lost focus")
                if args.action == "click":
                    down, up = (8, 16) if args.button == "right" else (2, 4)
                    gui.user.mouse_event(down, 0, 0, 0, 0)
                    try:
                        time.sleep(0.06)
                    finally:
                        gui.user.mouse_event(up, 0, 0, 0, 0)
            elif args.action == "type":
                if not args.text or not args.text.isascii() or not args.text.isalnum():
                    parser.error("type accepts ASCII letters and digits only")
                gui.user.LoadKeyboardLayoutW.argtypes = [wintypes.LPCWSTR, wintypes.UINT]
                gui.user.LoadKeyboardLayoutW.restype = wintypes.HANDLE
                layout = gui.user.LoadKeyboardLayoutW("00000409", 0)
                gui.user.PostMessageW(window, 0x50, 0, layout)
                time.sleep(0.3)
                if args.clear:
                    # The client's custom name editor does not implement Ctrl+A.
                    for _ in range(32):
                        gui.user.PostMessageW(window, 0x100, 0x08, 1)
                        gui.user.PostMessageW(window, 0x102, 0x08, 0)
                        gui.user.PostMessageW(window, 0x101, 0x08, 1 | (3 << 30))
                        time.sleep(0.03)
                for character in args.text:
                    gui.user.PostMessageW(window, 0x102, ord(character), 0)
                    time.sleep(0.06)
            if args.action in ("key", "type", "click", "hover"):
                with (root / "input-history.jsonl").open("a", encoding="utf-8") as stream:
                    record = {"at": state["checked_at"], "action": args.action, "hwnd": window, "window": args.window,
                              "key": args.key, "hold": args.hold, "text": args.text, "x": args.x, "y": args.y,
                              "button": args.button if args.action == "click" else None}
                    stream.write(json.dumps(record, ensure_ascii=False) + "\n")
                time.sleep(0.2)
            try:
                from PIL import ImageGrab
                gui.user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
                gui.user.IsWindow.argtypes = [wintypes.HWND]
                owner = wintypes.DWORD()
                gui.user.GetWindowThreadProcessId(window, ctypes.byref(owner))
                if (not gui.user.IsWindow(window) or owner.value not in owned_pids()
                        or gui.class_name(window) != selected_class):
                    state.pop("screenshot", None)
                    raise OSError("Owned game window exited before capture")
                gui.user.GetForegroundWindow.restype = wintypes.HWND
                if gui.user.GetForegroundWindow() != window:
                    state.pop("screenshot", None)
                    raise OSError("Owned game window is not in the foreground")
                image = ImageGrab.grab(bbox=(rect.left, rect.top, rect.right, rect.bottom))
                if not gui.user.IsWindow(window) or gui.user.GetForegroundWindow() != window:
                    raise OSError("Owned game window lost focus during capture")
                filename = "client-current.png"
                if args.label:
                    if not re.fullmatch(r"[A-Za-z0-9._-]+", args.label):
                        parser.error("label must be a simple evidence identifier")
                    filename = args.label + ".png"
                image.save(root / filename)
                state["screenshot"] = str(root / filename)
            except (ImportError, OSError) as error:
                state["screenshot_error"] = str(error)
                state["game_pids"] = owned_pids()
                if not state["game_pids"]:
                    state.update(phase="exited", windows_now=[])
        elif args.action != "status":
            raise ValueError("No visible owned game window")
        save(state_path, state)
    print(json.dumps({key: state[key] for key in ("phase", "account", "launcher_pid", "game_pids", "windows_now", "screenshot", "screenshot_error")
                      if key in state}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
