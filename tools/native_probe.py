"""Reuse native's real GUI and offline database probes on owned test inputs."""
import argparse
import ctypes
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys

from product_checks import run, sha256


GUI_CHECKS = (
    "all_cards_show_service_purpose_on_real_mouse_hover_and_blank_area_has_none",
    "repeated_selected_card_has_no_native_blue_row_or_log_reload",
    "mouse_hides_focus_ring_and_tab_restores_keyboard_cue",
    "repeated_minimum_default_resize_remains_responsive",
    "service_tooltip_rectangles_follow_window_resize",
    "native_auction_controls_respect_robot_ownership",
    "market_escape_closes_and_restores_main_window",
    "service_context_menu_has_three_four_character_actions_without_log_entry",
    "service_context_inspection_uses_main_log_without_dialog",
    "service_tooltips_refresh_after_remembered_instance_change",
    "selection_only_saves_both_instances_and_restores_last_across_restarts",
    "instance_metadata_unchanged_and_history_external_to_package",
)
DATABASE_CHECKS = (
    "running_instance_refused", "native_full_logical_backup",
    "corrupt_backup_refused_without_data_writes", "failed_sql_import_preserved_active_database",
    "latin1_and_unicode_stored_text_bytes_preserved", "native_shadow_restore_byte_exact",
    "internal_shadow_paths_beyond_max_path_restored", "innodb_myisam_binary_rows_and_extra_schema_removal",
    "accounts_routines_events_and_triggers_restored", "cold_snapshot_and_logical_prebackup_retained",
    "automatic_rollback_after_original_datadir_rename", "owned_server_exits_when_wrapper_is_terminated",
)
RECOVERY_PHASES = ["before_rename", "between_renames", "after_activation"]


def probe_passed(operation, receipt, returncode, executable_hash):
    required = GUI_CHECKS if operation == "gui" else DATABASE_CHECKS
    checks = receipt.get("checks", {})
    if (returncode != 0 or receipt.get("error") or
            not all(checks.get(name) is True for name in required)):
        return False
    if operation == "gui":
        return receipt.get("passed") is True and receipt.get("gui_sha256") == executable_hash
    return (receipt.get("exe_sha256") == executable_hash and receipt.get("forced_cleanup") is False and
            receipt.get("source_data_unchanged") is True and receipt.get("longest_shadow_data_path", 0) >= 260 and
            checks.get("rename_window_recovery") == RECOVERY_PHASES)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("gui", "database"))
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--observation-dir", required=True, type=Path)
    parser.add_argument("--package", type=Path, help="Current verified native package")
    args = parser.parse_args()
    if os.name != "nt":
        raise ValueError("Native GUI/database probes require Windows")
    workspace, directory = args.workspace.resolve(), args.observation_dir.resolve()
    if not directory.is_relative_to(workspace / "x/dnf-tool"):
        raise ValueError("Observation output must stay under x/dnf-tool")
    directory.mkdir(parents=True, exist_ok=True)
    settings = json.loads((workspace / "x/dnf-tool/environment.json").read_text(encoding="utf-8-sig"))
    package = (args.package or Path(settings["native_probe_package"])).resolve(strict=True)
    state = json.loads((workspace / "x/dnf-tool/sessions/windows/state.json").read_text(encoding="utf-8"))
    instance = Path(state["instance"]).resolve(strict=True)
    if not instance.is_relative_to(workspace / "x/dnf-tool/sessions/windows") or state["phase"] != "stopped":
        raise ValueError("Use the stopped owned Windows instance only")
    # Independently check that a real server has released the source data.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_void_p,
                                  ctypes.c_ulong, ctypes.c_ulong, ctypes.c_void_p]
    kernel.CreateFileW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.CreateFileW(str(instance / "data/ibdata1"), 0xC0000000, 0, None, 3, 0, None)
    if handle == ctypes.c_void_p(-1).value:
        raise RuntimeError("Owned source database is unavailable or still in use")
    kernel.CloseHandle(handle)
    source = workspace / "src/dnf-native"
    if subprocess.check_output(["git", "-C", str(source), "status", "--porcelain"], text=True).strip():
        raise ValueError("Build and verify clean native sources before acceptance")
    output = workspace / "x/dnf-tool/products/windows"
    build = output / "dnf-native-output"
    executable = package / ("DNF-Native.exe" if args.operation == "gui" else "resources/mysql-control.exe")
    build_receipt = json.loads((build / ("gui" if args.operation == "gui" else "mysql-tools") /
                                "build-receipt.json").read_text(encoding="utf-8"))
    sources = build_receipt["sources" if args.operation == "gui" else "source_files"]
    actual_hash = sha256(executable)
    if actual_hash != build_receipt["output_sha256"] or any(sha256(source / name) != value for name, value in sources.items()):
        raise ValueError("Native package/build receipts do not match current source and executable")
    name = "gui-interactions" if args.operation == "gui" else "mysql-maintenance"
    before = set((build / "probes").glob("*/" + name + "/receipt.json"))
    script = source / "tests" / ("test_gui_interactions.py" if args.operation == "gui" else "test_mysql_maintenance.py")
    argv = [sys.executable, "-B", str(script),
            "--gui" if args.operation == "gui" else "--exe", str(executable),
            "--instance" if args.operation == "gui" else "--database-source", str(instance)]
    env = dict(os.environ, DNF_NATIVE_OUTPUT_ROOT=str(output), PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
    env["PYTHONPATH"] = os.pathsep.join(settings.get("python_dependency_paths", []))
    result = run(argv, source, directory, env)
    created = set((build / "probes").glob("*/" + name + "/receipt.json")) - before
    if len(created) != 1:
        raise RuntimeError("Expected exactly one new native probe receipt; see raw child output")
    receipt_path = created.pop()
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    facts = {"checked_at": datetime.now(timezone.utc).isoformat(), "operation": args.operation,
             "passed": probe_passed(args.operation, receipt, result["returncode"], actual_hash),
             "receipt": str(receipt_path), "command": result, "checks": receipt.get("checks", {}),
             "native_commit": subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip(),
             "executable_sha256": actual_hash, "script_sha256": sha256(script),
             "scope": receipt.get("scope"), "limits": receipt.get("limits", [])}
    (directory / "facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(facts, ensure_ascii=False, indent=2))
    return 0 if facts["passed"] else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
