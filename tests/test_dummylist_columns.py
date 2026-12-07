"""Dummylist access must not depend on physical column order or table-name case."""
import re
import unittest

from dnf_tool.runner import ROOT

TOWN = ROOT / "tools" / "robot_town_cycle.py"
CREATE = ROOT / "tools" / "robot_create_cycle.py"

# Column order of the CREATE TABLE in dnf-robot/internal/scheduler/repository/repository.go
COLUMNS = ["ID", "YID", "UID", "port", "curvill", "curarea", "curx", "cury",
           "CID", "ip", "function_type", "discost"]


class DummylistColumnsTest(unittest.TestCase):
    def setUp(self):
        self.text = TOWN.read_text(encoding="utf-8")

    def test_no_select_star_on_dummylist(self):
        self.assertNotIn("SELECT * FROM d_starsky.Dummylist", self.text)

    def test_explicit_column_list_covers_every_column(self):
        match = re.search(r'^DUMMY_COLUMNS = "([^"]+)"$', self.text, re.M)
        self.assertIsNotNone(match, "DUMMY_COLUMNS must stay a module-level constant")
        self.assertEqual(match.group(1).split(","), COLUMNS)

    def test_restore_skips_only_position_columns(self):
        # restoring positions must keep every other column under comparison
        self.assertIn("a[:DM_VILL]+a[DM_Y+1:]", self.text)
        self.assertIn("row[DM_VILL:DM_Y+1]+(row[DM_UID],)", self.text)


class SnapshotLookupTest(unittest.TestCase):
    def test_snapshot_lookup_is_case_insensitive(self):
        text = CREATE.read_text(encoding="utf-8")
        self.assertIn("def table_by_name(", text)
        self.assertNotIn("before_cid['tables'][table]", text)
        self.assertNotIn("after_cid['tables'][table]", text)
        self.assertIn("table_by_name(before_cid, table)", text)
        self.assertIn("table_by_name(after_cid, table)", text)


if __name__ == "__main__":
    unittest.main()
