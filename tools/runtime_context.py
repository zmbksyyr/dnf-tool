"""Identify the owned running product, separately from source inventory."""
import hashlib
import json
from pathlib import Path
import sys
import subprocess


def file_hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def windows_session(workspace):
    path = workspace / "x/dnf-tool/sessions/windows/state.json"
    state = json.loads(path.read_text(encoding="utf-8"))
    if state["phase"] != "running":
        raise ValueError("Start the prepared Windows session before observing products")
    sys.path.insert(0, str(workspace / "src/dnf-native/tests"))
    import gui_support as gui
    window = next(iter(gui.windows(state["pid"], "DNFNativeController")), None)
    if not window or Path(gui.title(gui.user.GetDlgItem(window, 101))).resolve() != Path(state["instance"]).resolve():
        raise ValueError("The recorded native controller no longer owns this running instance")
    rows = gui.rows(window)
    if not any(row.startswith("game ") and "应用已初始化" in row for row in rows):
        raise ValueError("The owned game is not initialized")
    package = Path(state["package"])
    return {"platform": "windows", "state_path": str(path), "instance": state["instance"],
            "package": str(package), "controller_pid": state["pid"], "started_at": state["started_at"],
            "current_service_rows": rows,
            "binaries": {name: file_hash(package / name) for name in
                         ("DNF-Native.exe", "resources/DNF_GM.exe", "resources/robot.exe")}}


def runtime_session(workspace, platform="windows"):
    if platform == "windows":
        return windows_session(workspace)
    value = workspace.as_posix()
    if len(value) < 3 or value[1:3] != ":/":
        raise ValueError("Linux comparison GUI must run from the Windows workspace")
    linux_workspace = "/mnt/" + value[0].lower() + value[2:]
    command = ["wsl.exe", "-d", "dnf-linux", "--", "python3", "-B",
               linux_workspace + "/src/dnf-tool/tools/linux_session.py", "runtime", "--workspace", linux_workspace]
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, timeout=30)
    facts = json.loads(result.stdout.decode("utf-8"))
    state = json.loads((workspace / "x/dnf-tool/sessions/windows/state.json").read_text(encoding="utf-8"))
    # Windows GUI/launcher still use the paired private client resources and
    # same built GM, while all game operations target the original Linux ELF.
    package = Path(state["package"])
    facts.update(instance=state["instance"], package=str(package),
                 binaries={name: file_hash(package / name) for name in
                           ("resources/DNF_GM.exe", "resources/DNFLogin.exe")})
    return facts
