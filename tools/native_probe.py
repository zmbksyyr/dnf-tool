"""Reuse native's real GUI and offline database probes on owned test inputs."""
import argparse
import configparser
import ctypes
from datetime import datetime, timezone
import json
import math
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
LAYOUT_CHECKS = (
    "title_bar_shows_live_cpu_and_memory",
    "all_cards_and_controls_fit_at_default_minimum_and_125_percent_layout",
    "all_19_mouse_hit_rectangles_match_visual_and_detail_selection",
    "log_filter_and_clear_use_actual_console_text",
    "horizontal_level_dp2_frida_robot_with_single_apply_aligned_right",
    "feature_settings_and_auction_two_rows_four_columns",
    "both_market_scope_is_fixed_and_logs_have_no_scrollbars",
    "source_database_unchanged",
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
CLIENT_CHECKS = (
    "optional_without_client", "real_folder_selection_imports_pvf_and_client_keys",
    "previous_pvf_backup_verified", "indicators_follow_external_changes", "invalid_key_preserves_instance",
    "mid_commit_failure_rolls_back_files_and_selection", "missing_client_keys_use_default_pair_without_rename",
    "selection_and_equality_survive_reopening", "main_button_opens_real_independent_gm", "source_client_unchanged",
)
METRICS_CHECKS = (
    "database_does_not_create_hidden_console_helpers", "gui_wrapper_and_nested_mysqld_included",
    "service_hosts_do_not_create_hidden_console_helpers", "both_service_working_sets_and_cpu_included",
    "unrelated_process_excluded", "exit_removed_and_restart_resampled_without_cpu_spike",
    "returns_to_gui_only_after_shutdown",
)
METRICS_PHASES = ("gui_only", "database_only", "two_architectures", "unrelated_running",
                  "one_service", "restarted", "all_stopped")
LOG_VIEWER_CHECKS = (
    "automatic_utf8_unprefixed_text", "explicit_utf8_gbk_big5_korean", "source_switch_matches_selected_file",
    "automatic_append", "shorter_file_replaces_old_content", "same_path_rotation_reopened", "bounded_256k_tail",
    "follow_scrolls_to_latest", "paused_view_has_scroll_position", "paused_follow_preserves_scroll_and_selection",
    "follow_resumes", "normal_exit", "source_database_and_manifest_unchanged",
)
IP_CHECKS = (
    'initial_address_from_channel_config', 'invalid_addresses_rejected_without_writes',
    'all_endpoints_updated_other_bytes_preserved', 'actual_configuration_changes_present',
    'one_backup_group', 'all_changed_originals_backed_up', 'same_address_is_noop',
    'configured_address_survives_reopen', 'normal_exit', 'source_data_manifest_and_cfg_unchanged',
)


def probe_passed(operation, receipt, returncode, executable_hash):
    required = {"gui": GUI_CHECKS, "layout": LAYOUT_CHECKS, "database": DATABASE_CHECKS, "client": CLIENT_CHECKS,
                "metrics": METRICS_CHECKS, "logs": LOG_VIEWER_CHECKS, "ip": IP_CHECKS}[operation]
    checks = receipt.get("checks", {})
    if (returncode != 0 or receipt.get("error") or
            not all(checks.get(name) is True for name in required)):
        return False
    if operation == 'ip':
        samples = receipt.get('configuration_samples', [])
        invalid = receipt.get('invalid_attempts', [])
        return (receipt.get('passed') is True and receipt.get('gui_sha256') == executable_hash
                and receipt.get('forced_cleanup') is False and receipt.get('exit_code') == 0
                and not receipt.get('normal_stop_pending') and len(receipt.get('pids', [])) == 2
                and receipt.get('updated_cfg_count', 0) > 0 and receipt.get('updated_endpoints', 0) > 0
                and [r.get('requested') for r in invalid] == ['0.0.0.0', '255.255.255.255', '999.1.2.3', '::1']
                and all(r.get('set_result') and r.get('actual') == r['requested'] for r in invalid)
                and len(samples) == receipt.get('copied_cfg_count')
                and len({r.get('path') for r in samples}) == len(samples)
                and sum(bool(r.get('changed')) for r in samples) == receipt['updated_cfg_count']
                and sum(r.get('endpoints', 0) for r in samples) == receipt['updated_endpoints']
                and all(r.get('before_sha256') and r.get('after_sha256')
                        and (r['before_sha256'] != r['after_sha256']) == r.get('changed') for r in samples))
    if operation == "logs":
        return (receipt.get("passed") is True and receipt.get("gui_sha256") == executable_hash
                and receipt.get("exit_code") == 0 and receipt.get("forced_cleanup") is False
                and not receipt.get("normal_stop_pending")
                and [row.get("codepage") for row in receipt.get("encoding_samples", [])] ==
                    ["utf-8", "gbk", "big5", "cp949"]
                and all(row.get("actual") == row.get("expected", "") + "\r\n"
                        for row in receipt.get("encoding_samples", [])))
    if operation == "metrics":
        runtime = receipt.get("runtime", {})
        phases = receipt.get("measurements", {})
        if (receipt.get("passed") is not True or receipt.get("gui_sha256") != executable_hash
                or receipt.get("forced_cleanup") is not False
                or runtime.get("faults") != [] or runtime.get("gaps") != []):
            return False
        for phase in METRICS_PHASES:
            row = phases.get(phase, {})
            if not row.get("processes"):
                return False
            for field in ("displayed_cpu", "windows_cpu", "displayed_memory_mb", "windows_memory_mb"):
                value = row.get(field)
                if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or value < 0:
                    return False
        return True
    if operation in ("gui", "client", "layout"):
        return (receipt.get("passed") is True and receipt.get("gui_sha256") == executable_hash
                and (operation != "layout" or receipt.get("exit_code") == 0))
    return (receipt.get("exe_sha256") == executable_hash and receipt.get("forced_cleanup") is False and
            receipt.get("source_data_unchanged") is True and receipt.get("longest_shadow_data_path", 0) >= 260 and
            checks.get("rename_window_recovery") == RECOVERY_PHASES)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("gui", "layout", "database", "client", "metrics", "logs", "ip"))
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
    is_gui = args.operation in ("gui", "layout", "client", "metrics", "logs", "ip")
    executable = package / ("DNF-Native.exe" if is_gui else "resources/mysql-control.exe")
    build_receipt = json.loads((build / ("gui" if is_gui else "mysql-tools") /
                                "build-receipt.json").read_text(encoding="utf-8"))
    sources = build_receipt["sources" if is_gui else "source_files"]
    actual_hash = sha256(executable)
    if actual_hash != build_receipt["output_sha256"] or any(sha256(source / name) != value for name, value in sources.items()):
        raise ValueError("Native package/build receipts do not match current source and executable")
    name = {"gui": "gui-interactions", "layout": "gui-layout", "database": "mysql-maintenance", "client": "gui-client",
            "metrics": "gui-metrics", "logs": "gui-log-viewer", "ip": "gui-service-ip"}[args.operation]
    before = set((build / "probes").glob("*/" + name + "/receipt.json"))
    script = (Path(__file__).with_name({'logs': 'native_log_viewer.py', 'ip': 'native_ip_cycle.py'}[args.operation])
              if args.operation in ('logs', 'ip') else
              source / "tests" / ("test_" + name.replace("-", "_") + ".py"))
    if args.operation in ('logs', 'ip'):
        argv = [sys.executable, "-B", str(script), "--workspace", str(workspace),
                "--gui", str(executable), "--instance", str(instance),
                "--observation-dir", str(directory / ('viewer' if args.operation == 'logs' else 'ip'))]
    elif args.operation == "client":
        client_state = json.loads((workspace / "x/dnf-tool/sessions/client/state.json").read_text(encoding="utf-8"))
        client = Path(client_state["source"]).resolve(strict=True)
        if sha256(client / "Script.pvf") == sha256(instance / "home/neople/game/Script.pvf"):
            raise ValueError("Client import probe needs differing read-only PVF sources")
        # The original regression starts with no linked client. Reused instances
        # may already have one, so sanitize only this new file-only source copy.
        fixture = directory / "source-fixture"
        game = fixture / "home/neople/game"
        game.mkdir(parents=True)
        cfg = configparser.ConfigParser(interpolation=None)
        cfg.read(instance / "services.ini", encoding="utf-16")
        cfg.remove_section("client")
        with (fixture / "services.ini").open("w", encoding="utf-16") as stream:
            cfg.write(stream)
        for filename in ("Script.pvf", "privatekey.pem", "publickey.pem"):
            (game / filename).symlink_to((instance / "home/neople/game" / filename).resolve(strict=True))
        argv = [sys.executable, "-B", str(script), "--gui", str(executable),
                "--source-instance", str(fixture), "--client", str(client)]
    else:
        argv = [sys.executable, "-B", str(script),
                "--gui" if is_gui else "--exe", str(executable),
                "--instance" if is_gui else "--database-source", str(instance)]
    env = dict(os.environ, DNF_NATIVE_OUTPUT_ROOT=str(output), PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
    if settings.get("native_local"):
        env["DNF_NATIVE_LOCAL"] = settings["native_local"]
    env["PYTHONPATH"] = os.pathsep.join(settings.get("python_dependency_paths", []))
    result = run(argv, source, directory, env)
    created = ({directory / ('viewer' if args.operation == 'logs' else 'ip') / 'receipt.json'}
               if args.operation in ('logs', 'ip') else
               set((build / "probes").glob("*/" + name + "/receipt.json")) - before)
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
    if args.operation == "client":
        facts["bundled_gm_sha256"] = sha256(package / "resources/DNF_GM.exe")
    if args.operation == "metrics":
        facts["measurements"] = receipt.get("measurements", {})
        facts["runtime"] = receipt.get("runtime", {})
        facts["forced_cleanup"] = receipt.get("forced_cleanup")
    (directory / "facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(facts, ensure_ascii=False, indent=2))
    return 0 if facts["passed"] else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
