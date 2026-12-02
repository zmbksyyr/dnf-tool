import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from dnf_tool.runner import ROOT


spec = importlib.util.spec_from_file_location("product_checks", ROOT / "tools/product_checks.py")
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)


class GMReportTests(unittest.TestCase):
    def test_resource_boundaries_require_every_selected_test_and_no_skipped_subtests(self):
        package = "robot/internal/protocol/dnf"
        events = [{"Package": package, "Action": "pass", "Test": name} for name in checks.RESOURCE_TESTS]
        events.append({"Package": package, "Action": "pass"})
        output = lambda rows: "\n".join(json.dumps(row) for row in rows)
        self.assertTrue(checks.resource_test_report(output(events), 0)["passed"])
        self.assertFalse(checks.resource_test_report(output(events[1:]), 0)["passed"])
        self.assertFalse(checks.resource_test_report(output(events[:-1]), 0)["passed"])
        self.assertFalse(checks.resource_test_report(output(events), 1)["passed"])
        self.assertFalse(checks.resource_test_report(output(events + [events[0]]), 0)["passed"])
        for action in ("skip", "fail"):
            with self.subTest(action=action):
                subtest = {"Package": package, "Action": action, "Test": checks.RESOURCE_TESTS[2] + "/dead"}
                self.assertFalse(checks.resource_test_report(output(events + [subtest]), 0)["passed"])

    def test_independent_build_rejects_stale_commit_dirty_source_or_replaced_binary(self):
        location = ROOT.parent.parent / "x/dnf-tool/tests"
        location.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=location) as temporary:
            directory = Path(temporary)
            binary = directory / "DNF_GM.exe"
            binary.write_bytes(b"compiled fixture")
            receipt = {"output_sha256": checks.sha256(binary), "source_commit": "current", "source_dirty": False}
            receipt_path = directory / "build-receipt.json"
            receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
            self.assertEqual(checks.gm_build_identity(directory, "current")["source_commit"], "current")
            with self.assertRaises(ValueError):
                checks.gm_build_identity(directory, "stale")
            receipt["source_dirty"] = True
            receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
            with self.assertRaises(ValueError):
                checks.gm_build_identity(directory, "current")
            receipt["source_dirty"] = False
            receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
            binary.write_bytes(b"unrelated binary")
            with self.assertRaises(ValueError):
                checks.gm_build_identity(directory, "current")

    def test_missing_or_truncated_results_never_complete_a_collection(self):
        output = "gm.a pass\n合计 1：pass 1 · fail 0 · skip 0\n"
        self.assertFalse(checks.gm_report(output, ["gm.a", "gm.b"], 0)["collection_complete"])
        self.assertFalse(checks.gm_report("gm.a pass\n", ["gm.a"], 0)["passed"])
        self.assertFalse(checks.gm_report(output, ["gm.a"], 2)["passed"])

    def test_mixed_results_preserve_independent_passes_without_passing_the_batch(self):
        output = "gm.a pass\ngm.b fail assertion\ngm.c skip fixture\n合计 3：pass 1 · fail 1 · skip 1\n"
        report = checks.gm_report(output, ["gm.a", "gm.b", "gm.c"], 1)
        self.assertTrue(report["collection_complete"])
        self.assertFalse(report["passed"])
        self.assertEqual(report["cases"]["gm.a"]["status"], "pass")
        self.assertEqual(report["cases"]["gm.c"]["status"], "skip")
        self.assertFalse(checks.gm_report(output.replace("pass 1 ·", "pass 2 ·"),
                                        ["gm.a", "gm.b", "gm.c"], 1)["collection_complete"])

    def test_summary_duplicates_are_not_counted_twice(self):
        output = "gm.a pass 2.0s\ngm.a pass\n合计 1：pass 1 · fail 0 · skip 0\n"
        self.assertTrue(checks.gm_report(output, ["gm.a"], 0)["passed"])

    def test_selection_rejects_a_typo_even_when_another_prefix_matches(self):
        location = ROOT.parent.parent / "x/dnf-tool/tests"
        location.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=location) as temporary:
            source = Path(temporary)
            (source / "tools/regress").mkdir(parents=True)
            (source / "tools/regress/cases_demo.py").write_text(
                '@core.case("gm.real", group="always")\ndef real(ctx): pass\n'
                '@core.case("gm.manual", group="manual")\ndef manual(ctx): pass\n', encoding="utf-8")
            self.assertEqual(checks.gm_selection(source, ["gm."], "always"), ["gm.real"])
            with self.assertRaises(ValueError):
                checks.gm_selection(source, ["gm.real", "gm.typo"], "always")


if __name__ == "__main__":
    unittest.main()
