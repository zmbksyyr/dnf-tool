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
