import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

from dnf_tool.runner import ROOT, evaluate_case, load_catalog, run_catalog, select_cases


HOST = "windows" if os.name == "nt" else "linux"


class RunnerTests(unittest.TestCase):
    def setUp(self):
        location = ROOT.parent.parent / "x" / "dnf-tool" / "tests"
        location.mkdir(parents=True, exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(prefix="runner-", dir=location)
        self.addCleanup(self.temporary.cleanup)
        self.workspace = Path(self.temporary.name)
        self.counter = self.workspace / "counter.txt"
        self.catalog = {
            "version": 1,
            "profiles": {HOST: {"os": HOST}},
            "tools": {"probe": {
                "argv": [sys.executable, "-B", "-c",
                         "import json, pathlib, sys; p=pathlib.Path(sys.argv[1]); "
                         "p.write_text(p.read_text()+'x' if p.exists() else 'x'); "
                         "print(json.dumps({'ready': True, 'message': '实际输出'}, ensure_ascii=False))",
                         str(self.counter)],
                "timeout": 10, "parallel_safe": True,
            }},
            "batches": {"all": {"cases": ["*"]}},
            "cases": [self.case("CASE-001"), self.case("CASE-002")],
        }

    def case(self, identifier):
        return {"id": identifier, "title": "真实命令检查", "expected": "读取 ready=true",
                "profiles": [HOST], "mode": "automated",
                "checks": [{"tool": "probe", "kind": "json_equals", "pointer": "/ready", "expected": True}]}

    def execute(self, catalog=None):
        catalog = catalog or self.catalog
        return run_catalog(catalog, catalog["cases"], [HOST], self.workspace,
                           self.workspace / "output", jobs=2)

    def test_one_real_observation_serves_multiple_cases_and_saves_evidence(self):
        code, directory, summary = self.execute()
        self.assertEqual(code, 0)
        self.assertEqual(self.counter.read_text(), "x")
        self.assertEqual(summary["counts"], {"PASS": 2, "FAIL": 0, "PENDING": 0})
        self.assertEqual(len(summary["observations"]), 1)
        evidence = directory / HOST / "probe"
        self.assertIn("实际输出", (evidence / "stdout.txt").read_text(encoding="utf-8"))
        self.assertEqual(json.loads((evidence / "command.json").read_text(encoding="utf-8"))["returncode"], 0)
        self.assertEqual(summary["cases"][0]["evidence"], summary["cases"][1]["evidence"])
        for filename in ("catalog.json", "result.json", "report.md"):
            self.assertTrue((directory / filename).is_file())

    def test_exit_failure_cannot_pass_despite_correct_facts(self):
        self.catalog["tools"]["probe"]["argv"] = [sys.executable, "-c", "print('{\"ready\": true}'); raise SystemExit(7)"]
        code, _, summary = self.execute()
        self.assertEqual(code, 1)
        self.assertEqual(summary["counts"]["FAIL"], 2)

    def test_missing_json_or_field_cannot_pass(self):
        for output in ("not-json", '{"other": true}'):
            with self.subTest(output=output):
                self.catalog["tools"]["probe"]["argv"] = [sys.executable, "-c", "import sys; print(sys.argv[1])", output]
                code, _, summary = self.execute()
                self.assertEqual(code, 1)
                self.assertEqual(summary["counts"]["FAIL"], 2)

    def test_timeout_retains_failure_and_raw_output(self):
        self.catalog["tools"]["probe"].update(
            argv=[sys.executable, "-u", "-c", "import time; print('started'); time.sleep(10)"], timeout=0.5)
        code, directory, summary = self.execute()
        self.assertEqual(code, 1)
        self.assertTrue(summary["observations"][0]["timed_out"])
        self.assertIn("started", (directory / HOST / "probe" / "stdout.txt").read_text())

    def test_invalid_json_cannot_be_mistaken_for_observed_null(self):
        self.catalog["tools"]["probe"]["argv"] = [sys.executable, "-c", "print('not-json')"]
        for case in self.catalog["cases"]:
            case["checks"][0].update(pointer="", expected=None)
        code, _, summary = self.execute()
        self.assertEqual(code, 1)
        self.assertEqual(summary["counts"]["FAIL"], 2)

    def test_planned_items_are_pending_and_do_not_run_unused_tools(self):
        self.catalog["cases"] = [{"id": "PLANNED-001", "title": "移动实际观察", "expected": "没有漂移",
                                  "profiles": [HOST], "mode": "planned", "next": "待接入真实观察"}]
        code, _, summary = self.execute()
        self.assertEqual(code, 3)
        self.assertFalse(self.counter.exists())
        self.assertEqual(summary["counts"]["PASS"], 0)

    def test_stages_wait_for_preparation_before_observation(self):
        self.catalog["tools"]["probe"]["stage"] = 2
        self.catalog["tools"]["prepare"] = {
            "argv": [sys.executable, "-c", "import pathlib,sys; pathlib.Path(sys.argv[1]).write_text('prepared')", str(self.counter)],
            "stage": 1, "always_run": True,
        }
        code, _, _ = self.execute()
        self.assertEqual(code, 0)
        self.assertEqual(self.counter.read_text(), "preparedx")

    def test_cross_platform_difference_and_missing_side_never_pass(self):
        case = self.case("COMPARE-001")
        case["profiles"] = ["windows", "linux"]
        case["compare"] = [{"tool": "probe", "pointer": "/state"}]
        observations = {
            (p, "probe"): {"status": "OK", "returncode": 0, "facts": {"ready": True, "state": state}}
            for p, state in (("linux", 1), ("windows", 2))
        }
        result = evaluate_case(case, ["windows", "linux"], observations, self.workspace)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["comparisons"][0]["baseline"], "linux")
        result = evaluate_case(case, ["windows"], observations, self.workspace)
        self.assertEqual(result["status"], "PENDING")
        self.assertEqual(result["profiles"]["linux"]["status"], "NOT_RUN")

    def test_validation_rejects_empty_assertions_unknown_tool_and_empty_batch(self):
        for mutation in ("empty-check", "unknown-tool", "empty-batch", "empty-contains"):
            with self.subTest(mutation=mutation):
                catalog = copy.deepcopy(self.catalog)
                if mutation == "empty-check":
                    catalog["cases"][0]["checks"] = []
                elif mutation == "unknown-tool":
                    catalog["cases"][0]["checks"][0]["tool"] = "missing"
                elif mutation == "empty-batch":
                    catalog["batches"]["all"]["cases"] = []
                else:
                    catalog["cases"][0]["checks"][0].update(kind="stdout_contains", expected="")
                path = self.workspace / "catalog.json"
                path.write_text(json.dumps(catalog), encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_catalog(path)

    def test_selected_case_only_runs_relevant_tools(self):
        self.assertEqual([c["id"] for c in select_cases(self.catalog, "all", ["CASE-002"])], ["CASE-002"])
        with self.assertRaises(ValueError):
            select_cases(self.catalog, "all", ["UNKNOWN"])

    def test_observation_directory_is_passed_without_shell_and_keeps_output_external(self):
        self.catalog["tools"]["probe"]["argv"] = [
            sys.executable, "-c", "import json,pathlib,sys; p=pathlib.Path(sys.argv[1]); "
            "(p/'extra.json').write_text('{}'); print(json.dumps({'ready':p.is_dir()}))", "{observation_dir}"]
        code, directory, _ = self.execute()
        self.assertEqual(code, 0)
        self.assertTrue((directory / HOST / "probe" / "extra.json").is_file())

    def test_case_files_are_expanded_validated_and_snapshot_is_self_contained(self):
        extra = self.case("EXTRA-001")
        catalog = copy.deepcopy(self.catalog)
        catalog["case_files"] = ["extra.json"]
        path = self.workspace / "catalog.json"
        path.write_text(json.dumps(catalog), encoding="utf-8")
        (self.workspace / "extra.json").write_text(json.dumps([extra]), encoding="utf-8")
        loaded = load_catalog(path)
        self.assertEqual(len(loaded["cases"]), 3)
        self.assertNotIn("case_files", loaded)
        self.assertIn("extra.json", loaded["catalog_sources"])
        snapshot = self.workspace / "snapshot.json"
        snapshot.write_text(json.dumps(loaded), encoding="utf-8")
        self.assertEqual(load_catalog(snapshot)["cases"], loaded["cases"])
        (self.workspace / "extra.json").write_text(json.dumps([self.case("CASE-001")]), encoding="utf-8")
        with self.assertRaises(ValueError):
            load_catalog(path)


if __name__ == "__main__":
    unittest.main()
