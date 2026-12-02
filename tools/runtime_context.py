"""Identify the owned running product, separately from source inventory."""
import hashlib
import json
from pathlib import Path
import sys
import subprocess
import ipaddress
import urllib.request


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


def robot_runtime_session(workspace, platform="windows"):
    facts = runtime_session(workspace, platform)
    facts["web_url"] = "http://127.0.0.1:8112"
    if platform == "linux":
        value = workspace.as_posix()
        linux_workspace = "/mnt/" + value[0].lower() + value[2:]
        command = ["wsl.exe", "-d", "dnf-linux", "--", "python3", "-B",
                   linux_workspace + "/src/dnf-tool/tools/linux_robot_session.py", "status", "--workspace", linux_workspace]
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, timeout=30)
        robot = json.loads(result.stdout.decode("utf-8"))
        if not robot["ready"]:
            raise ValueError("The owned Linux Robot is not ready")
        facts["robot"] = robot
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for value in ["127.0.0.1", *robot["host_addresses"]]:
            address = ipaddress.ip_address(value)
            if address.version != 4 or not address.is_private:
                continue
            url = f"http://{address}:8112"
            try:
                with opener.open(url, timeout=3) as response:
                    if response.status == 200:
                        facts["web_url"] = url
                        break
            except OSError:
                continue
        else:
            raise ValueError("The owned Linux Robot Web cannot be reached from Windows")
    return facts
