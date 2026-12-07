"""Dummylist access must not depend on physical column order or table-name case."""
import sys
import unittest

from dnf_tool.runner import ROOT

CREATE = ROOT / "tools" / "robot_create_cycle.py"
sys.path.insert(0, str(ROOT / "tools"))
import robot_create_cycle  # noqa: E402
import robot_town_cycle  # noqa: E402

# Column order of the CREATE TABLE in dnf-robot/internal/scheduler/repository/repository.go
COLUMNS = ["ID", "YID", "UID", "port", "curvill", "curarea", "curx", "cury",
           "CID", "ip", "function_type", "discost"]


class DummylistColumnsTest(unittest.TestCase):
    def test_town_cycle_requires_owned_robot_uids(self):
        low, high = robot_town_cycle.owned_uid_range()
        targets = {low, high}
        player_uid = high + 1
        self.assertTrue(robot_town_cycle.valid_town_targets(
            targets, len(targets), player_uid))
        self.assertFalse(robot_town_cycle.valid_town_targets(
            {low - 1}, 1, player_uid))
        self.assertFalse(robot_town_cycle.valid_town_targets(
            targets, len(targets) + 1, player_uid))
        self.assertFalse(robot_town_cycle.valid_town_targets(
            targets, len(targets), low))

    def row(self, columns, **changes):
        values = {name: index for index, name in enumerate(columns)}
        values.update(UID=17000001, CID=88, function_type="0",
                      curvill="1", curarea="2", curx="3", cury="4")
        values.update(changes)
        return tuple(values[name] for name in columns)

    def test_projection_covers_actual_columns_in_physical_order(self):
        columns = [*COLUMNS, "site_extension"]
        projection = robot_town_cycle.dummylist_projection(columns)
        self.assertEqual(projection.split(","), [f"`{name}`" for name in columns])

    def test_restore_accepts_only_coordinate_changes(self):
        columns = [*COLUMNS, "site_extension"]
        original = [self.row(columns, site_extension="kept")]
        current = [self.row(columns, curvill="9", curx="10", site_extension="kept")]
        self.assertEqual(
            robot_town_cycle.candidate_position_restore_plan(columns, original, current),
            [("1", "2", "3", "4", 17000001, "9", "2", "10", "4")],
        )

    def test_restore_rejects_added_column_change_before_update(self):
        columns = [*COLUMNS, "site_extension"]
        original = [self.row(columns, site_extension="before")]
        current = [self.row(columns, curvill="9", site_extension="changed")]
        with self.assertRaisesRegex(ValueError, "Non-position candidate data changed"):
            robot_town_cycle.candidate_position_restore_plan(columns, original, current)


class SnapshotLookupTest(unittest.TestCase):
    def test_snapshot_lookup_is_case_insensitive(self):
        text = CREATE.read_text(encoding="utf-8")
        self.assertIn("def table_by_name(", text)
        self.assertNotIn("before_cid['tables'][table]", text)
        self.assertNotIn("after_cid['tables'][table]", text)
        self.assertIn("table_by_name(before_cid, table)", text)
        self.assertIn("table_by_name(after_cid, table)", text)
        self.assertIn("table_by_name(after_purge, name)", text)

    def test_mixed_case_snapshots_support_cid_and_uid_checks(self):
        before = {"tables": {"d_starsky.Dummylist": {
            "columns": ["UID", "CID"], "rows": [[17000001, 81], [17000002, 82]]}}}
        after_cid = {"tables": {"d_starsky.Dummylist": {
            "columns": ["UID", "CID"], "rows": [[17000002, 82]]}}}
        initial = robot_create_cycle.table_by_name(before, "d_starsky.dummylist")
        current = robot_create_cycle.table_by_name(after_cid, "d_starsky.dummylist")
        cid_index = initial["columns"].index("CID")
        self.assertEqual([row for row in initial["rows"] if row[cid_index] != 81], current["rows"])

        after_uid = {"tables": {"d_starsky.Dummylist": {
            "columns": ["UID", "CID"], "rows": []}}}
        final = robot_create_cycle.table_by_name(after_uid, "d_starsky.dummylist")
        uid_index = final["columns"].index("UID")
        self.assertFalse(any(row[uid_index] in {17000001, 17000002} for row in final["rows"]))


if __name__ == "__main__":
    unittest.main()
