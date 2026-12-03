"""Capture a bounded real client sequence with optional walk/run key input."""
import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time

from client_session import keyboard, processes
from runtime_context import runtime_session


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--server-platform", required=True, choices=("windows", "linux"))
    parser.add_argument("--observation-dir", required=True, type=Path)
    parser.add_argument("--samples", type=int, default=12)
    parser.add_argument("--interval", type=float, default=0.2)
    parser.add_argument("--key", type=lambda value: int(value, 0), help="Optional arrow virtual key; omitted for observation only")
    parser.add_argument("--double-tap", action="store_true", help="Tap then hold the arrow key to observe real client running")
    parser.add_argument("--trigger-key", type=lambda value: int(value, 0), help="Tap Space after the first frame to observe dungeon entry and its first actions")
    args = parser.parse_args()
    if not 2 <= args.samples <= 32 or not 0.05 <= args.interval <= 1 or args.samples * args.interval > 20:
        parser.error("Use 2..32 samples, 0.05..1 second interval, and at most 20 seconds")
    if args.key is not None and (args.key not in (0x25, 0x26, 0x27, 0x28) or args.samples * args.interval > 4):
        parser.error("Optional movement requires an arrow key and at most four seconds of scheduled sampling")
    if args.double_tap and args.key is None:
        parser.error("Double tap requires an arrow movement key")
    if args.trigger_key is not None and (args.trigger_key != 0x20 or args.key is not None):
        parser.error("Entry trigger accepts Space only and cannot be combined with held movement")
    root = args.workspace.resolve()
    folder = args.observation_dir.resolve()
    if not folder.is_relative_to(root / "x/dnf-tool"):
        parser.error("Keep observations under this workspace's x/dnf-tool")
    sys.path.insert(0, str(root / "src/dnf-native/tests"))
    import gui_support as gui
    from PIL import ImageGrab
    state = json.loads((root / "x/dnf-tool/sessions/client/state.json").read_text(encoding="utf-8"))
    runtime = runtime_session(root, args.server_platform)
    executable = (Path(state["client"]) / "DNF.exe").resolve()
    owners = [row["ProcessId"] for row in processes() if row.get("ExecutablePath") and Path(row["ExecutablePath"]).resolve() == executable]
    windows = [(pid, hwnd) for pid in owners for hwnd in gui.windows(pid)
               if gui.class_name(hwnd) == "地下城与勇士" and gui.user.IsWindowVisible(hwnd)]
    if len(windows) != 1:
        raise RuntimeError("Expected one visible main window of the owned client")
    pid, hwnd = windows[0]
    gui.user.GetForegroundWindow.restype = wintypes.HWND
    gui.user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    was_minimized = bool(gui.user.IsIconic(hwnd))
    foreground_before = int(gui.user.GetForegroundWindow() or 0)
    if was_minimized:
        gui.user.ShowWindow(hwnd, 9)
    if gui.user.GetForegroundWindow() != hwnd:
        gui.user.SetForegroundWindow(hwnd)
    time.sleep(0.2)
    if gui.user.GetForegroundWindow() != hwnd:
        raise RuntimeError("Owned client did not receive focus")
    folder.mkdir(parents=True, exist_ok=False)
    facts = {"started_at": datetime.now(timezone.utc).isoformat(), "runtime": runtime,
             "client_pid": pid, "hwnd": hwnd, "key": args.key, "double_tap": args.double_tap, "trigger_key": args.trigger_key,
             "was_minimized": was_minimized, "foreground_before": foreground_before,
             "samples": [], "completed": False,
             "scope": "Real frame capture only; movement quality and business outcomes require separate observation"}
    started = time.monotonic()
    pressed = False
    try:
        if args.key is not None:
            keyboard(gui, args.key)
            pressed = True
            if args.double_tap:
                time.sleep(0.08)
                keyboard(gui, args.key, True)
                pressed = False
                time.sleep(0.10)
                if not gui.user.IsWindow(hwnd) or gui.user.GetForegroundWindow() != hwnd:
                    raise RuntimeError("Owned client exited or lost focus between movement taps")
                keyboard(gui, args.key)
                pressed = True
        for index in range(args.samples):
            if not gui.user.IsWindow(hwnd) or gui.user.GetForegroundWindow() != hwnd:
                raise RuntimeError("Owned client exited or lost focus during observation")
            rect = wintypes.RECT()
            gui.user.GetWindowRect(hwnd, ctypes.byref(rect))
            filename = f"sample-{index:02d}.png"
            frame = ImageGrab.grab(bbox=(rect.left, rect.top, rect.right, rect.bottom))
            if not gui.user.IsWindow(hwnd) or gui.user.GetForegroundWindow() != hwnd:
                raise RuntimeError("Owned client exited or lost focus during capture")
            frame.save(folder / filename)
            facts["samples"].append({"elapsed_seconds": time.monotonic() - started, "image": filename})
            if index == 0 and args.trigger_key is not None:
                keyboard(gui, args.trigger_key)
                try:
                    time.sleep(0.08)
                finally:
                    keyboard(gui, args.trigger_key, True)
                facts["triggered_at"] = datetime.now(timezone.utc).isoformat()
            if pressed and time.monotonic() - started >= 5:
                raise RuntimeError("Movement sampling exceeded the five-second input bound")
            time.sleep(args.interval)
        facts["completed"] = True
    except Exception as error:
        facts["error"] = str(error)
    finally:
        if pressed:
            keyboard(gui, args.key, True)
        facts["finished_at"] = datetime.now(timezone.utc).isoformat()
        (folder / "receipt.json").write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"completed": facts["completed"], "samples": len(facts["samples"]),
                      "error": facts.get("error"), "receipt": str(folder / "receipt.json")}))
    return 0 if facts["completed"] else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
