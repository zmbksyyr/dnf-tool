from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from gm_grant_regress import TABLES, restoration_matches


class GrantRestorationTests(unittest.TestCase):
    def test_changed_sources_rows_counters_or_triggers_cannot_pass_restoration(self):
        before = {"datadir": "/owned/data", "targets": [[44, 1], [43, 2]],
                  "sources": {"44": {"inventory": "source"}}, "triggers_sha256": "triggers",
                  "tables": {name: {"sha256": "rows", "columns": ["id"], "count": 1,
                                    "counter": 2, "owned_rows": [[1]]} for name in TABLES}}
        self.assertTrue(restoration_matches(before, deepcopy(before)))
        changes = [("targets", [[45, 1], [43, 2]]), ("sources", {}), ("triggers_sha256", "changed")]
        for key, value in changes:
            with self.subTest(key=key):
                after = deepcopy(before)
                after[key] = value
                self.assertFalse(restoration_matches(before, after))
        for table in TABLES:
            for key, value in (("counter", 3), ("sha256", "changed"), ("owned_rows", [[2]])):
                with self.subTest(table=table, key=key):
                    after = deepcopy(before)
                    after["tables"][table][key] = value
                    self.assertFalse(restoration_matches(before, after))
        self.assertFalse(restoration_matches({}, {}))
        incomplete = deepcopy(before)
        incomplete["tables"]["postal"].pop("counter")
        self.assertFalse(restoration_matches(incomplete, deepcopy(incomplete)))


if __name__ == "__main__":
    unittest.main()
