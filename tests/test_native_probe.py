import copy
import importlib.util
from pathlib import Path
import sys
import unittest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
spec = importlib.util.spec_from_file_location("native_probe", TOOLS / "native_probe.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class NativeProbeTests(unittest.TestCase):
    def test_log_viewer_requires_all_encodings_checks_and_normal_restoration(self):
        receipt = {"checks":dict.fromkeys(probe.LOG_VIEWER_CHECKS, True), "passed":True,
                   "gui_sha256":"actual", "exit_code":0, "forced_cleanup":False,
                   "encoding_samples":[{"codepage":name,"expected":"original","actual":"original\r\n"}
                                       for name in ("utf-8","gbk","big5","cp949")]}
        self.assertTrue(probe.probe_passed("logs", receipt, 0, "actual"))
        for name in probe.LOG_VIEWER_CHECKS:
            partial = copy.deepcopy(receipt)
            del partial["checks"][name]
            self.assertFalse(probe.probe_passed("logs", partial, 0, "actual"))
        partial = copy.deepcopy(receipt)
        partial["encoding_samples"][2]["actual"] = "garbled"
        self.assertFalse(probe.probe_passed("logs", partial, 0, "actual"))
        for field,value in (("exit_code",None),("normal_stop_pending",True),("forced_cleanup",True),
                            ("encoding_samples",[]),("error","failed after collection")):
            partial = copy.deepcopy(receipt)
            partial[field] = value
            self.assertFalse(probe.probe_passed("logs", partial, 0, "actual"))
        self.assertFalse(probe.probe_passed("logs", receipt, 1, "actual"))
        self.assertFalse(probe.probe_passed("logs", receipt, 0, "other"))

    def test_layout_missing_checks_wrong_binary_or_abnormal_exit_cannot_pass(self):
        receipt = {"checks": dict.fromkeys(probe.LAYOUT_CHECKS, True), "passed": True,
                   "gui_sha256": "actual", "exit_code": 0}
        self.assertTrue(probe.probe_passed("layout", receipt, 0, "actual"))
        for name in probe.LAYOUT_CHECKS:
            partial = copy.deepcopy(receipt)
            del partial["checks"][name]
            self.assertFalse(probe.probe_passed("layout", partial, 0, "actual"))
        for field, value in (("exit_code", 1), ("exit_code", None), ("passed", False),
                             ("error", "failed after collection")):
            partial = copy.deepcopy(receipt)
            partial[field] = value
            self.assertFalse(probe.probe_passed("layout", partial, 0, "actual"))
        self.assertFalse(probe.probe_passed("layout", receipt, 1, "actual"))
        self.assertFalse(probe.probe_passed("layout", receipt, 0, "other"))

    def test_metrics_requires_all_real_phases_finite_counters_and_clean_shutdown(self):
        row = {"processes": {"123": "DNF-Native.exe"}, "displayed_cpu": 0.1,
               "windows_cpu": 0.1, "displayed_memory_mb": 20.0, "windows_memory_mb": 20.0}
        receipt = {"checks": dict.fromkeys(probe.METRICS_CHECKS, True), "passed": True,
                   "gui_sha256": "actual", "forced_cleanup": False,
                   "runtime": {"faults": [], "gaps": []},
                   "measurements": {phase: copy.deepcopy(row) for phase in probe.METRICS_PHASES}}
        self.assertTrue(probe.probe_passed("metrics", receipt, 0, "actual"))
        for phase in probe.METRICS_PHASES:
            partial = copy.deepcopy(receipt)
            del partial["measurements"][phase]
            self.assertFalse(probe.probe_passed("metrics", partial, 0, "actual"))
        for field, value in (("windows_cpu", float('nan')), ("displayed_cpu", -1),
                             ("windows_memory_mb", True), ("processes", {})):
            partial = copy.deepcopy(receipt)
            partial["measurements"]["restarted"][field] = value
            self.assertFalse(probe.probe_passed("metrics", partial, 0, "actual"))
        for field, value in (("forced_cleanup", True), ("runtime", {"faults": ["fault"], "gaps": []}),
                             ("runtime", {}), ("passed", False)):
            partial = copy.deepcopy(receipt)
            partial[field] = value
            self.assertFalse(probe.probe_passed("metrics", partial, 0, "actual"))
        self.assertFalse(probe.probe_passed("metrics", receipt, 1, "actual"))
        self.assertFalse(probe.probe_passed("metrics", receipt, 0, "replaced"))

    def test_client_import_requires_rollback_key_checks_and_unchanged_original(self):
        receipt = {"checks": dict.fromkeys(probe.CLIENT_CHECKS, True), "passed": True, "gui_sha256": "actual"}
        self.assertTrue(probe.probe_passed("client", receipt, 0, "actual"))
        for name in probe.CLIENT_CHECKS:
            partial = copy.deepcopy(receipt)
            del partial["checks"][name]
            self.assertFalse(probe.probe_passed("client", partial, 0, "actual"))
        self.assertFalse(probe.probe_passed("client", receipt, 1, "actual"))
        self.assertFalse(probe.probe_passed("client", receipt, 0, "replaced"))

    def test_partial_gui_receipt_wrong_binary_and_child_failure_cannot_pass(self):
        receipt = {"checks": dict.fromkeys(probe.GUI_CHECKS, True), "passed": True, "gui_sha256": "actual"}
        self.assertTrue(probe.probe_passed("gui", receipt, 0, "actual"))
        for name in probe.GUI_CHECKS:
            partial = copy.deepcopy(receipt)
            del partial["checks"][name]
            self.assertFalse(probe.probe_passed("gui", partial, 0, "actual"))
        self.assertFalse(probe.probe_passed("gui", receipt, 1, "actual"))
        self.assertFalse(probe.probe_passed("gui", receipt, 0, "replaced"))
        receipt["error"] = "failed after collecting checks"
        self.assertFalse(probe.probe_passed("gui", receipt, 0, "actual"))

    def test_restore_requires_real_long_path_all_recovery_phases_and_unchanged_source(self):
        receipt = {"checks": dict.fromkeys(probe.DATABASE_CHECKS, True), "exe_sha256": "actual",
                   "forced_cleanup": False, "source_data_unchanged": True, "longest_shadow_data_path": 280}
        receipt["checks"]["rename_window_recovery"] = list(probe.RECOVERY_PHASES)
        self.assertTrue(probe.probe_passed("database", receipt, 0, "actual"))
        for name in probe.DATABASE_CHECKS:
            partial = copy.deepcopy(receipt)
            partial["checks"][name] = False
            self.assertFalse(probe.probe_passed("database", partial, 0, "actual"))
        for field, value in (("forced_cleanup", True), ("source_data_unchanged", False), ("longest_shadow_data_path", 259)):
            partial = copy.deepcopy(receipt)
            partial[field] = value
            self.assertFalse(probe.probe_passed("database", partial, 0, "actual"))
        receipt["checks"]["rename_window_recovery"].pop()
        self.assertFalse(probe.probe_passed("database", receipt, 0, "actual"))


if __name__ == "__main__":
    unittest.main()
