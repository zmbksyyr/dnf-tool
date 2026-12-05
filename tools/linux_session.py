"""Prepare an isolated ext4 copy of the same server inputs for Linux comparison."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import stat
import subprocess
import time

from runtime_context import file_hash
from windows_session import exclude_generated, read_ini


def save_state(path, state):
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def isolated_root(value):
    root = Path(value).resolve()
    if not root.is_relative_to(Path("/root/dnf-tool")) or root == Path("/root/dnf-tool"):
        raise ValueError("Keep the isolated server below /root/dnf-tool")
    return root


def ensure_windows_stopped(workspace):
    windows = json.loads((workspace / "x/dnf-tool/sessions/windows/state.json").read_text(encoding="utf-8"))
    if windows["phase"] != "stopped":
        raise ValueError("Stop the Windows session normally before switching the shared ports")
    pid = int(windows["pid"])
    command = f"if(Get-Process -Id {pid} -ErrorAction SilentlyContinue){{exit 1}}"
    check = subprocess.run(["/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe",
                            "-NoProfile", "-NonInteractive", "-Command", command],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if check.returncode:
        raise ValueError("Recorded Windows controller PID still exists")


def start_database(workspace, state, state_path):
    ensure_windows_stopped(workspace)
    mysql = state["mysql"]
    if mysql["phase"] not in ("initialized", "stopped"):
        raise ValueError("Database is not initialized or normally stopped; inspect its process before any restart")
    if database_processes(mysql):
        raise ValueError("The private Linux database is still alive; inspect the same process")
    with socket.socket() as probe:
        probe.bind(("0.0.0.0", 3306))
    root = isolated_root(state["root"]).parent / "mysql"
    if Path(mysql["root"]) != root or Path(mysql["config"]) != root / "server.cnf":
        raise ValueError("Database is outside this isolated session")
    with (root / "stdout.private.log").open("ab") as output:
        process = subprocess.Popen(["/opt/mysql57/bin/mysqld", "--defaults-file=" + mysql["config"]],
                                   stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
    mysql.update(phase="starting", pid=process.pid)
    save_state(state_path, state)
    deadline = time.monotonic() + 60
    command = ["/opt/mysql57/bin/mysqladmin", "--no-defaults", "--user=root", "--protocol=SOCKET",
               "--socket=" + str(root / "mysql.sock"), "ping"]
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("Private Linux MySQL exited; inspect its private logs")
        result = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if result.returncode == 0:
            mysql.update(phase="running", started_at=datetime.now(timezone.utc).isoformat(),
                         scope="Independent Linux database process; application snapshot and access tracked separately")
            save_state(state_path, state)
            return
        time.sleep(0.2)
    raise TimeoutError("Private Linux MySQL did not become ready")


def owned_services(root):
    found = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdecimal():
            continue
        try:
            executable = (entry / "exe").resolve(strict=True)
            if executable.is_relative_to(root):
                # Robot may restart this same private ELF outside the chroot.
                # Its executable, not its process root, establishes ownership.
                found.append({"pid": int(entry.name), "exe": str(executable),
                              "process_root": str((entry / "root").resolve(strict=True))})
        except (OSError, RuntimeError):
            continue
    return found


def database_processes(mysql):
    """Find this database by its executable and exact config, including socket-only processes."""
    executable = (Path(mysql["basedir"]) / "bin/mysqld").resolve()
    argument = ("--defaults-file=" + mysql["config"]).encode()
    found = []
    for row in owned_services(executable.parent):
        if Path(row["exe"]) != executable:
            continue
        try:
            arguments = Path(f"/proc/{row['pid']}/cmdline").read_bytes().split(b"\0")
        except FileNotFoundError:
            continue
        if argument in arguments:
            found.append(row)
    return found


def launch_service(root, spec, output_path):
    environment = dict(os.environ, HOME="/home/neople", GCONV_PATH="/usr/lib/gconv",
                       LD_LIBRARY_PATH="/lib:/usr/lib:/lib64:/usr/lib64:/dp2/lib:/home/neople/game")
    for key, value in spec.items():
        if key.startswith("env"):
            variable, setting = value.split("=", 1)
            environment[variable] = setting
    argv = [spec[f"arg{i}"] for i in range(20) if f"arg{i}" in spec]

    def enter_root():
        os.chroot(root)
        os.chdir(spec["cwd"])

    with output_path.open("ab") as output:
        process = subprocess.Popen(argv, executable=spec["elf"], env=environment,
                                   preexec_fn=enter_root, stdout=output, stderr=subprocess.STDOUT,
                                   start_new_session=True)
    return process.pid


def prepare_mounts(root):
    if not os.path.ismount(root / "proc"):
        subprocess.run(["mount", "-t", "proc", "proc", str(root / "proc")], check=True)
    if not os.path.ismount(root / "dev/shm"):
        subprocess.run(["mount", "-t", "tmpfs", "-o", "mode=1777,nosuid,nodev", "tmpfs", str(root / "dev/shm")], check=True)
    (root / "dev/shm/sec").mkdir(parents=True, exist_ok=True)
    (root / "run").mkdir(exist_ok=True)
    link = root / "run/shm"
    if not link.exists():
        link.symlink_to("../dev/shm", target_is_directory=True)


def start_game(workspace, state, state_path):
    ensure_windows_stopped(workspace)
    root = isolated_root(state["root"])
    if any(p["exe"] == str(root / "home/neople/game/df_game_r") for p in owned_services(root)):
        raise ValueError("The private Linux game is already alive; inspect it")
    prepare_mounts(root)
    manifest = read_ini(root / "services.ini")
    pidfile = root / manifest["game"]["pid_file"].lstrip("/")
    if pidfile.exists():
        pidfile.unlink()
    logs = workspace / "x/dnf-tool/sessions/linux/logs"
    output = logs / "game.private.log"
    offset = output.stat().st_size if output.exists() else 0
    pid = launch_service(root, manifest["game"], output)
    state.setdefault("game_attempts", []).append({"pid": pid, "log_offset": offset,
                                                   "at": datetime.now(timezone.utc).isoformat()})
    state.update(phase="launched", game_pid=pid)
    save_state(state_path, state)


def game_launch_record(state):
    candidates = [dict(row, at=state["started_at"]) for row in state.get("services", []) if row["name"] == "game"]
    candidates.extend(state.get("game_attempts", []))
    if not candidates:
        raise ValueError("No owned game launch has been recorded")
    return max(candidates, key=lambda row: row["at"])


def runtime_facts(workspace, state):
    root = isolated_root(state["root"])
    game = str(root / "home/neople/game/df_game_r")
    matches = [p for p in owned_services(root) if p["exe"] == game]
    if len(matches) != 1:
        raise ValueError("An actual owned Linux game process is required")
    attempt = game_launch_record(state)
    pid = attempt.get("pid", attempt.get("launch_pid"))
    if matches[0]["pid"] != pid:
        raise ValueError("Game PID differs from the recorded launch")
    raw = (workspace / "x/dnf-tool/sessions/linux/logs/game.private.log").read_bytes()[attempt["log_offset"]:]
    if b"Init Login State Success" not in raw or b"Recv SIGSEGV" in raw:
        raise ValueError("Fresh Linux game initialization is not established")
    with socket.create_connection(("127.0.0.1", 10011), timeout=3):
        pass
    actual = file_hash(Path(game))
    if actual != state["elfs"]["game"]["sha256"]:
        raise ValueError("Running Linux game ELF identity changed")
    return {"platform": "linux", "server_root": str(root), "game_pid": pid,
            "game_sha256": actual, "pvf_sha256": state["pvf_sha256"],
            "snapshot_sha256": state["mysql"]["snapshot_sha256"],
            "database_adjustments": state.get("database_adjustments", []),
            "configuration_adjustments": state.get("configuration_adjustments", []),
            "initialization_marker": "Init Login State Success", "log_offset": attempt["log_offset"],
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "scope": "Fresh game initialization and ownership only; business functions require actual operations"}


def start_services(workspace, state, state_path):
    ensure_windows_stopped(workspace)
    root = isolated_root(state["root"])
    if owned_services(root):
        raise ValueError("Owned Linux services already exist; inspect and reuse them")
    if not state["mysql"].get("snapshot_sha256") or not state["mysql"].get("access_sha256"):
        raise ValueError("Restore the comparable database and application access snapshots first")
    for port in (10011, 7001, 8111, 8112):
        with socket.socket() as probe:
            probe.bind(("0.0.0.0", port))
    prepare_mounts(root)
    stale = []
    for path in (root / "home/neople").rglob("*.pid"):
        if path.parent.name == "pid" and path.resolve().is_relative_to(root):
            stale.append({"path": str(path.relative_to(root)), "value": path.read_text(errors="replace")[:100]})
            path.unlink()
    (root / "dev/shm/sec").mkdir(parents=True, exist_ok=True)
    manifest = read_ini(root / "services.ini")
    logs = workspace / "x/dnf-tool/sessions/linux/logs"
    logs.mkdir(parents=True, exist_ok=True)
    if state.get("services"):
        state.setdefault("previous_runs", []).append({key: state.get(key) for key in
                                                      ("phase", "started_at", "services", "stopped_at")})
    state.update(phase="starting", started_at=datetime.now(timezone.utc).isoformat(), services=[], removed_stale_pids=stale)
    state["mysql"]["scope"] = "Independent Linux database with recorded business snapshot and application access"
    save_state(state_path, state)
    for name in manifest.sections():
        spec = manifest[name]
        if spec.get("automatic") != "1" or "elf" not in spec:
            continue
        # Direct ELF execution lets the kernel establish the original brk/stack
        # layout. Running the loader as the executable changed that layout.
        output = logs / (name + ".private.log")
        offset = output.stat().st_size if output.exists() else 0
        pid = launch_service(root, spec, output)
        state["services"].append({"name": name, "launch_pid": pid, "elf": spec["elf"], "log_offset": offset})
        save_state(state_path, state)
        time.sleep(0.4)
    state.update(phase="launched", owned_processes=owned_services(root))
    save_state(state_path, state)


def stop_game(workspace, state, state_path):
    """Normally stop only the recorded game, preserving the other services."""
    import select
    root = isolated_root(state["root"])
    expected = str(root / "home/neople/game/df_game_r")
    before = owned_services(root)
    matches = [row for row in before if row["exe"] == expected]
    if len(matches) != 1:
        raise ValueError("Expected exactly one owned game before a selective stop")
    pid = matches[0]["pid"]
    attempt = game_launch_record(state)
    if pid != attempt.get("pid", attempt.get("launch_pid")):
        raise ValueError("The live game differs from its recorded launch")
    manifest = read_ini(root / "services.ini")
    stop_signal = int(manifest["game"].get("stop_signal", "15"))
    timeout = json.loads((workspace / "src/dnf-tool/acceptance-profile.json").read_text(encoding="utf-8"))["shutdown_timeout_seconds"]
    facts = {"pid": pid, "signal": stop_signal, "started_at": datetime.now(timezone.utc).isoformat(),
             "process_exited": False, "other_services_before": [row for row in before if row["pid"] != pid]}
    state.setdefault("game_stop_attempts", []).append(facts)
    save_state(state_path, state)
    descriptor = os.pidfd_open(pid)
    started = time.monotonic()
    try:
        if Path(f"/proc/{pid}/exe").resolve(strict=True) != Path(expected):
            raise ValueError("Game process identity changed before signaling")
        signal.pidfd_send_signal(descriptor, stop_signal)
        poller = select.poll()
        poller.register(descriptor, select.POLLIN)
        while time.monotonic() - started < timeout:
            if poller.poll(200):
                facts["process_exited"] = True
                break
        if not facts["process_exited"]:
            raise TimeoutError("The recorded game is still alive after normal stop; inspect the same process")
        after = owned_services(root)
        facts["other_services_after"] = [row for row in after if row["exe"] != expected]
        facts["other_services_preserved"] = facts["other_services_after"] == facts["other_services_before"]
        if any(row["exe"] == expected for row in after) or not facts["other_services_preserved"]:
            raise RuntimeError("Selective stop did not preserve the expected service set")
        state["phase"] = "game-stopped"
    finally:
        os.close(descriptor)
        facts["finished_at"] = datetime.now(timezone.utc).isoformat()
        facts["elapsed_seconds"] = round(time.monotonic() - started, 3)
        save_state(state_path, state)
    return facts


def stop_session(workspace, state, state_path, database=True):
    root = isolated_root(state["root"])
    manifest = read_ini(root / "services.ini")
    signals = {str(root / manifest[name]["elf"].lstrip("/")): int(manifest[name].get("stop_signal", "15"))
               for name in manifest.sections() if "elf" in manifest[name]}
    processes = owned_services(root)
    for process in reversed(processes):
        try:
            os.kill(process["pid"], signals.get(process["exe"], signal.SIGTERM))
        except ProcessLookupError:
            pass
    profile = json.loads((workspace / "src/dnf-tool/acceptance-profile.json").read_text(encoding="utf-8"))
    deadline = time.monotonic() + profile["shutdown_timeout_seconds"]
    while owned_services(root) and time.monotonic() < deadline:
        time.sleep(0.2)
    remaining = owned_services(root)
    if remaining:
        state.update(phase="stop-incomplete", remaining_processes=remaining)
        save_state(state_path, state)
        raise TimeoutError("Owned Linux services have not exited; inspect them before further action")
    mysql = state.get("mysql", {})
    if database and mysql.get("phase") in ("running", "starting"):
        pid = mysql["pid"]
        cmdline = Path(f"/proc/{pid}/cmdline")
        if cmdline.exists():
            if ("--defaults-file=" + mysql["config"]).encode() not in cmdline.read_bytes().split(b"\0"):
                raise ValueError("Linux database process ownership changed")
            subprocess.run(["/opt/mysql57/bin/mysqladmin", "--no-defaults", "--user=root", "--protocol=SOCKET",
                            "--socket=" + str(Path(mysql["root"]) / "mysql.sock"), "shutdown"], check=True)
        deadline = time.monotonic() + profile["shutdown_timeout_seconds"]
        while database_processes(mysql) and time.monotonic() < deadline:
            time.sleep(0.2)
        if database_processes(mysql):
            raise TimeoutError("The private Linux database is still alive after shutdown; inspect the same process")
        mysql["phase"] = "stopped"
    if os.path.ismount(root / "proc"):
        subprocess.run(["umount", str(root / "proc")], check=True)
    if os.path.ismount(root / "dev/shm"):
        subprocess.run(["umount", str(root / "dev/shm")], check=True)
    state.update(phase="stopped" if database else "services-stopped",
                 stopped_at=datetime.now(timezone.utc).isoformat(), owned_processes=[])
    save_state(state_path, state)


def prepare(workspace, root):
    if os.name != "posix" or os.geteuid() != 0:
        raise ValueError("Linux preparation needs the existing root Linux environment")
    root = isolated_root(root)
    state_path = workspace / "x/dnf-tool/sessions/linux/state.json"
    if state_path.exists() or root.exists():
        raise ValueError("Linux copy already exists; inspect and reuse it")
    windows = json.loads((workspace / "x/dnf-tool/sessions/windows/state.json").read_text(encoding="utf-8"))
    # The recorded Windows path is data, not a command or a Linux path.
    source_text = windows["instance"].replace("\\", "/")
    if len(source_text) < 3 or source_text[1:3] != ":/":
        raise ValueError("Cannot map the recorded Windows instance to WSL")
    source = Path("/mnt") / source_text[0].lower() / source_text[3:]
    source.resolve(strict=True)
    manifest = read_ini(source / "services.ini")
    started = time.monotonic()
    root.mkdir(parents=True)
    for tree in ("home", "dp2", "lib", "lib64", "usr"):
        shutil.copytree(source / tree, root / tree, ignore=exclude_generated)
        # ELF services require these directories even when their contents were
        # deliberately excluded from the read-only source copy.
        for folder, children, _ in os.walk(source / tree):
            for name in list(children):
                if name in {"log", "logs", "pid", "state", "tmp"}:
                    relative = (Path(folder) / name).relative_to(source)
                    (root / relative).mkdir(parents=True, exist_ok=True)
                    children.remove(name)
    shutil.copy2(source / "services.ini", root / "services.ini")
    for name in ("proc", "dev", "dev/shm", "etc", "tmp", "var/run", "root"):
        (root / name).mkdir(parents=True, exist_ok=True)
    for name in ("tmp", "dev/shm"):
        (root / name).chmod(0o1777)
    for name in ("hosts", "resolv.conf", "nsswitch.conf", "passwd", "group", "localtime"):
        origin = Path("/etc") / name
        if origin.exists():
            shutil.copyfile(origin, root / "etc" / name)
    for name, minor in (("null", 3), ("zero", 5), ("random", 8), ("urandom", 9)):
        os.mknod(root / "dev" / name, stat.S_IFCHR | 0o666, os.makedev(1, minor))
    identities = {}
    for section in manifest.sections():
        if "elf" not in manifest[section]:
            continue
        path = root / manifest[section]["elf"].lstrip("/")
        actual = file_hash(path)
        expected = manifest[section]["elf_sha256"]
        if actual != expected:
            raise ValueError("ELF identity differs from manifest: " + section)
        path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        identities[section] = {"elf": manifest[section]["elf"], "sha256": actual}
    for name in ("lib/ld-linux.so.2", "lib64/ld-linux-x86-64.so.2"):
        path = root / name
        path.chmod(path.stat().st_mode | 0o111)
    state = {"phase": "prepared", "prepared_at": datetime.now(timezone.utc).isoformat(),
             "root": str(root), "source": str(source),
             "prepare_seconds": round(time.monotonic() - started, 3), "elfs": identities,
             "pvf_sha256": file_hash(root / "home/neople/game/Script.pvf"),
             "scope": "Static isolated server copy only; no database or services have started"}
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "init-db", "start-db", "start-services", "start-game", "stop-game", "runtime", "status", "stop", "stop-services"))
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--root", type=Path, default=Path("/root/dnf-tool/game-root"))
    args = parser.parse_args()
    if os.name != "posix" or os.geteuid() != 0:
        raise ValueError("Manage this comparison session from the existing root Linux environment")
    workspace = args.workspace.resolve(strict=True)
    if args.action == "prepare":
        state = prepare(workspace, args.root)
    else:
        state_path = workspace / "x/dnf-tool/sessions/linux/state.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        isolated_root(state["root"])
        if args.action == "runtime":
            facts = runtime_facts(workspace, state)
            state.update(phase="running", runtime=facts)
            save_state(state_path, state)
            print(json.dumps(facts, ensure_ascii=False, indent=2))
            return 0
        elif args.action == "start-db":
            start_database(workspace, state, state_path)
        elif args.action == "start-services":
            start_services(workspace, state, state_path)
        elif args.action == "start-game":
            start_game(workspace, state, state_path)
        elif args.action == "stop-game":
            facts = stop_game(workspace, state, state_path)
            print(json.dumps(facts, ensure_ascii=False, indent=2))
            return 0
        elif args.action in ("stop", "stop-services"):
            stop_session(workspace, state, state_path, database=args.action == "stop")
        elif args.action == "init-db":
            root = Path(state["root"])
            database = root.parent / "mysql"
            if database.exists():
                raise ValueError("Private Linux database already exists; inspect and reuse it")
            database.mkdir()
            data = database / "data"
            error_log = database / "initialize.private.log"
            subprocess.run(["/opt/mysql57/bin/mysqld", "--no-defaults", "--initialize-insecure", "--user=root",
                            "--basedir=/opt/mysql57", "--datadir=" + str(data),
                            "--lower-case-table-names=1", "--log-error=" + str(error_log)], check=True)
            config = database / "server.cnf"
            config.write_text("[mysqld]\nbasedir=/opt/mysql57\ndatadir=" + str(data) +
                              "\nsocket=" + str(database / "mysql.sock") +
                              "\npid-file=" + str(database / "mysql.pid") +
                              "\nlog-error=" + str(database / "server.private.log") +
                              "\nbind-address=0.0.0.0\nport=3306\nuser=root\n"
                              "lower_case_table_names=1\ncharacter_set_server=latin1\n"
                              "sql_mode=NO_AUTO_CREATE_USER,NO_ENGINE_SUBSTITUTION\n"
                              "default-time-zone=SYSTEM\nlog-timestamps=SYSTEM\n", encoding="utf-8")
            state["mysql"] = {"phase": "initialized", "root": str(database), "config": str(config),
                              "basedir": "/opt/mysql57", "scope": "Empty independent data directory; server not started"}
            state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        state["copy_exists_now"] = Path(state["root"]).is_dir()
        state["owned_processes_now"] = owned_services(Path(state["root"]))
        state["scope"] = "Actual prepared or launched state; initialization and business behavior still need their own checks"
    overview = {key: state[key] for key in ("phase", "root", "prepare_seconds", "pvf_sha256", "mysql", "scope") if key in state}
    overview["owned_processes_now"] = state.get("owned_processes_now", [])
    print(json.dumps(overview, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
