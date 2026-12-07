"""The catalog validator must report every problem, not just the first."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from dnf_tool.runner import load_catalog, load_cases, validate_catalog


def catalog():
    return {
        "version": 1,
        "profiles": {"windows": {"os": "windows"}},
        "tools": {"probe": {"argv": ["python", "probe.py"], "timeout": 60, "stage": 0}},
        "cases": [
            {
                "id": "CASE-1",
                "title": "第一条",
                "expected": "通过",
                "profiles": ["windows"],
                "mode": "automated",
                "checks": [
                    {"tool": "probe", "kind": "json_equals", "pointer": "/ok", "expected": True}
                ],
            }
        ],
        "batches": {"batch": {"cases": ["CASE-1"]}},
    }


class CatalogValidationTests(unittest.TestCase):
    def test_valid_catalog_has_no_problems(self):
        self.assertEqual(validate_catalog(catalog()), [])

    def test_every_problem_is_reported_at_once(self):
        broken = catalog()
        broken["cases"].append(
            {
                "id": "CASE-1",  # duplicate id
                "title": "重复编号",
                "expected": "通过",
                "profiles": ["windows"],
                "mode": "automated",
                "checks": [
                    {"tool": "missing", "kind": "json_equals", "pointer": "/ok", "expected": 1}
                ],
            }
        )
        problems = validate_catalog(broken)
        self.assertGreaterEqual(len(problems), 2, problems)
        text = "\n".join(problems)
        self.assertIn("重复", text)
        self.assertIn("引用未知工具", text)

    def test_load_catalog_raises_with_all_problems(self):
        broken = catalog()
        broken["version"] = 2
        broken["cases"][0]["checks"][0]["kind"] = "nonsense"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "catalog.json"
            path.write_text(json.dumps(broken, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(ValueError) as caught:
                load_catalog(path)
        message = str(caught.exception)
        self.assertIn("不支持的清单版本", message)
        self.assertIn("未知检查类型", message)

    def test_malformed_shapes_do_not_crash_the_validator(self):
        broken = catalog()
        broken["cases"][0]["checks"] = [{"tool": "probe", "kind": "json_equals"}]
        broken["cases"][0]["profiles"] = ["linux"]
        broken["batches"] = {"batch": {"cases": ["CASE-X"]}}
        problems = validate_catalog(broken)
        self.assertTrue(problems)

    def test_load_cases_merges_case_files(self):
        base = catalog()
        del base["cases"]
        extra = copy.deepcopy(catalog()["cases"])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "extra.json").write_text(json.dumps(extra, ensure_ascii=False), encoding="utf-8")
            base["case_files"] = ["extra.json"]
            path = root / "catalog.json"
            path.write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")
            merged = load_cases(path)
            self.assertEqual([case["id"] for case in merged["cases"]], ["CASE-1"])
            self.assertIn("extra.json", merged["catalog_sources"])


if __name__ == "__main__":
    unittest.main()
