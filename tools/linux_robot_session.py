"""Reuse an isolated Linux Robot and fresh categorized config beside the original ELF baseline."""
import argparse
from datetime import datetime, timezone
import json
import ipaddress
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import time
import urllib.request

from linux_session import isolated_root, runtime_facts
from runtime_context import file_hash
from windows_session import read_ini
from session_files import save_json


def save(path, state):
    save_json(path, state, ensure_ascii=True)


def processes(executable):
    rows = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdecimal():
            continue
        try:
            if (entry / "exe").resolve(strict=True) == executable:
                rows.append({"pid": int(entry.name), "argv": [part.decode() for part in
                             (entry / "cmdline").read_bytes().split(b"\0") if part]})
        except (OSError, RuntimeError):
            continue
    return rows


def client_address(value=None):
    candidates = [value] if value else subprocess.check_output(["hostname", "-I"], text=True).split()
    for candidate in candidates:
        address = ipaddress.ip_address(candidate)
        if address.version == 4 and not (address.is_loopback or address.is_unspecified or address.is_multicast):
            return str(address)
    raise ValueError("Use a reachable Linux IPv4 address for cross-host party transport")


def market_environment(root, inherited):
    environment = dict(inherited)
    # Market children run directly from Robot, outside the isolated game root.
    # Keep its 32-bit libraries; old 64-bit libraries would break the host shell.
    environment["LD_LIBRARY_PATH"] = ":".join(str(root / directory) for directory in
        ("lib", "usr/lib", "dp2/lib", "home/neople/game"))
    environment["GCONV_PATH"] = str(root / "usr/lib/gconv")
    return environment


def fresh_config(workspace, source, server, config, root, connect_address=None):
    (config / "conf").mkdir(parents=True)
    cfg = read_ini(workspace / "x/dnf-tool/sessions/windows/instance/robot/conf/config.ini")
    cfg["Robot"]["DfGameR"] = str(Path(server["root"]) / "home/neople/game/df_game_r")
    cfg["Robot"]["RobotConnectIp"] = client_address(connect_address)
    cfg["Services"]["Root"] = str(Path(server["root"]) / "home/neople")
    cfg["Services"]["RunScript"] = str(root / "run-services")
    with (config / "conf/config.ini").open("w", encoding="utf-8") as stream:
        cfg.write(stream)
    (config / "conf/config.ini").chmod(0o600)
    rc = read_ini(source / "internal/bootstrap/runtime/defaults/robot_config.ini")
    rc["auto"]["auto_target_online_count"] = "0"
    rc["auto"]["auto_actions"] = "false"
    with (config / "conf/robot_config.ini").open("w", encoding="utf-8") as stream:
        rc.write(stream)
    targets = [str(Path(server["root"]) / "home/neople" / name / "iteminfo.dat")
               for name in ("auction", "point")]
    # Seed only the integration paths. Robot supplies the remaining defaults.
    market = config / "conf/market_config.ini"
    market.write_text("[iteminfo]\ntargets = " + ",".join(targets) + "\n", encoding="utf-8")
    market.chmod(0o600)


def status(workspace, state):
    executable = Path(state["executable"])
    if file_hash(executable) != state["sha256"]:
        raise ValueError("Owned Robot executable identity changed")
    rows = processes(executable)
    main = [row for row in rows if row["argv"][1:] == ["--config-dir", state["config"]]]
    server_state = json.loads((workspace / "x/dnf-tool/sessions/linux/state.json").read_text(encoding="utf-8"))
    runtime = None
    game_is_stopped = server_state.get("phase") in ("game-stopped", "services-stopped", "stopped", "stop-incomplete")
    if rows or state.get("phase") != "stopped" or not game_is_stopped:
        runtime = runtime_facts(workspace, server_state)
    facts = {"platform": "linux", "sha256": state["sha256"], "source_commit": state["source_commit"],
             "executable": str(executable), "config": state["config"], "processes": rows,
             "main_pid": main[0]["pid"] if len(main) == 1 else None, "server_runtime": runtime,
             "checked_at": datetime.now(timezone.utc).isoformat(), "ready": False}
    facts["host_addresses"] = subprocess.check_output(["hostname", "-I"], text=True).split()
    if len(main) == 1 and main[0]["pid"] == state.get("pid"):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open("http://127.0.0.1:8112", timeout=3) as response:
                facts["web_http"] = response.status
            with socket.create_connection(("127.0.0.1", 8111), timeout=3):
                facts["robot_api_listening"] = True
            facts["ready"] = facts["web_http"] == 200
        except OSError:
            pass
    return facts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "deploy", "network", "start", "status", "stop"))
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--build-dir", type=Path, help="Verified Robot build receipt and binary; deploy requires a stopped session")
    parser.add_argument("--connect-address", help="Reachable Linux IPv4 address for game and party sockets")
    args = parser.parse_args()
    if os.name != "posix" or os.geteuid() != 0:
        raise ValueError("Use the existing root Linux environment")
    workspace = args.workspace.resolve()
    evidence = workspace / "x/dnf-tool/sessions/linux/robot"
    evidence.mkdir(parents=True, exist_ok=True)
    state_path = evidence / "state.json"
    root = Path("/root/dnf-tool/robot-runtime")
    executable = root / "robot"
    config = root / "config"
    if args.action in ("prepare", "deploy"):
        if args.action == "prepare" and (state_path.exists() or root.exists()):
            raise ValueError("Robot already prepared; inspect and reuse it")
        server = json.loads((evidence.parent / "state.json").read_text(encoding="utf-8"))
        runtime_facts(workspace, server)
        build = (args.build_dir or workspace / "x/dnf-tool/products/linux/robot-build").resolve()
        if not build.is_relative_to(workspace / "x/dnf-tool"):
            raise ValueError("Robot build must be inside this workspace's external artifacts")
        receipt = json.loads((build / "facts.json").read_text(encoding="utf-8"))
        if not receipt["passed"] or file_hash(build / "robot") != receipt["sha256"]:
            raise ValueError("Linux Robot build identity is not established")
        source = workspace / "src/dnf-robot"
        commit = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
        if subprocess.check_output(["git", "-C", str(source), "status", "--porcelain"], text=True).strip():
            raise ValueError("Verify the Robot build against a clean source checkout")
        backup = None
        if args.action == "deploy":
            old = json.loads(state_path.read_text(encoding="utf-8"))
            if (old["executable"] != str(executable) or old["config"] != str(config)
                    or file_hash(executable) != old["sha256"] or processes(executable)):
                raise ValueError("Deploy requires the verified owned Robot to be fully stopped")
            if receipt.get("source_commit") != commit or receipt.get("source_dirty") is not False:
                raise ValueError("Build receipt must identify this clean Robot commit")
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            stage = root / ("deploy-new-" + stamp)
            fresh_config(workspace, source, server, stage / "config", root, args.connect_address)
            shutil.copy2(build / "robot", stage / "robot")
            (stage / "robot").chmod(0o755)
            backup = root / "deploy-backups" / stamp
            backup.mkdir(parents=True)
            shutil.copy2(state_path, backup / "state.json")
            executable.rename(backup / "robot")
            config.rename(backup / "config")
            (stage / "robot").rename(executable)
            (stage / "config").rename(config)
            stage.rmdir()
        else:
            fresh_config(workspace, source, server, config, root, args.connect_address)
            shutil.copy2(build / "robot", executable)
            executable.chmod(0o755)
        state = {"phase": "prepared", "prepared_at": datetime.now(timezone.utc).isoformat(),
                 "executable": str(executable), "config": str(config), "sha256": receipt["sha256"],
                 "source_commit": commit, "initial_scheduler_target": 0,
                 "scope": "Fresh isolated Robot fixture; maintenance run script not prepared or accepted"}
        if backup:
            state["previous_deployment"] = str(backup)
        save(state_path, state)
        if backup:
            backups = sorted(backup.parent.iterdir())
            for previous in backups[:-3]:
                if (not previous.is_symlink() and previous.resolve().parent == backup.parent.resolve()
                        and (previous / "state.json").is_file()):
                    shutil.rmtree(previous)
        print(json.dumps(state, indent=2))
        return 0
    state = json.loads(state_path.read_text(encoding="utf-8"))
    if state["executable"] != str(executable) or state["config"] != str(config):
        raise ValueError("Unexpected Robot session location")
    if args.action == "network":
        if processes(executable):
            raise ValueError("Stop the owned Robot normally before changing its game address")
        address = client_address(args.connect_address)
        path = config / "conf/config.ini"
        cfg = read_ini(path)
        previous = cfg["Robot"]["RobotConnectIp"]
        if previous == address:
            print(json.dumps({"before": previous, "after": address, "changed": False}, indent=2))
            return 0
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup = root / "network-backups" / stamp / "config.private.ini"
        backup.parent.mkdir(parents=True)
        shutil.copy2(path, backup)
        cfg["Robot"]["RobotConnectIp"] = address
        with path.open("w", encoding="utf-8") as stream:
            cfg.write(stream)
        adjustment = {"at": stamp, "before": previous, "after": address,
                      "backup": str(backup), "sha256": file_hash(path)}
        state.setdefault("network_adjustments", []).append(adjustment)
        save(state_path, state)
        print(json.dumps({**adjustment, "changed": True}, indent=2))
        return 0
    elif args.action == "start":
        if processes(executable):
            raise ValueError("Owned Robot processes already exist; do not restart them")
        server = json.loads((evidence.parent / "state.json").read_text(encoding="utf-8"))
        runtime_facts(workspace, server)
        environment = market_environment(isolated_root(server["root"]), os.environ)
        for port in (8111, 8112):
            with socket.socket() as probe:
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                probe.bind(("0.0.0.0", port))
        (config / "logs").mkdir(exist_ok=True)
        with (config / "logs/start_error.private.log").open("ab") as errors:
            robot = subprocess.Popen([str(executable), "--config-dir", str(config)], cwd=root,
                                     env=environment, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     start_new_session=True)
            sink = subprocess.Popen([str(executable), "--bounded-log-sink", str(config / "logs/stdout.log")],
                                    stdin=robot.stdout, stdout=subprocess.DEVNULL, stderr=errors,
                                    cwd=root, start_new_session=True)
            robot.stdout.close()
        state.update(phase="starting", pid=robot.pid, sink_pid=sink.pid,
                     started_at=datetime.now(timezone.utc).isoformat())
        save(state_path, state)
        profile = json.loads((workspace / "src/dnf-tool/acceptance-profile.json").read_text(encoding="utf-8"))
        deadline = time.monotonic() + profile["startup_timeout_seconds"]
        while time.monotonic() < deadline:
            if robot.poll() is not None:
                raise RuntimeError("Owned Robot exited; inspect private runtime logs")
            facts = status(workspace, state)
            if facts["ready"]:
                state.update(phase="running", ready_at=datetime.now(timezone.utc).isoformat())
                save(state_path, state)
                break
            time.sleep(0.5)
        else:
            raise TimeoutError("Owned Robot is still starting; inspect it before taking another action")
    elif args.action == "stop":
        rows = processes(executable)
        for row in rows:
            if row["pid"] == state.get("pid") and row["argv"][1:] == ["--config-dir", str(config)]:
                os.kill(row["pid"], signal.SIGTERM)
        deadline = time.monotonic() + 120
        while processes(executable) and time.monotonic() < deadline:
            time.sleep(0.2)
        if processes(executable):
            raise TimeoutError("Owned Robot has not stopped; inspect remaining processes")
        state.update(phase="stopped", stopped_at=datetime.now(timezone.utc).isoformat())
        save(state_path, state)
    facts = status(workspace, state)
    save(evidence / "runtime.json", facts)
    print(json.dumps(facts, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
