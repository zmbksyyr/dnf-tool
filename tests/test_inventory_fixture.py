from pathlib import Path
import struct
import sys
import unittest
import zlib


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from inventory_fixture import occupied, remove_slots, unpack_inventory
from linux_session import game_launch_record


def fixture():
    plain = bytearray(4 * 61)
    for slot, code in ((0, 27600), (2, 690426041)):
        plain[slot * 61 + 1] = 1
        struct.pack_into("<I", plain, slot * 61 + 2, code)
        plain[slot * 61 + 40] = 123
    return struct.pack("<I", len(plain)) + zlib.compress(plain)


class InventoryFixtureTests(unittest.TestCase):
    def test_latest_full_or_single_game_launch_wins_after_restarts(self):
        state = {"started_at": "2026-12-02T15:59:00+00:00",
                 "services": [{"name": "game", "launch_pid": 2767, "log_offset": 100}],
                 "game_attempts": [{"at": "2026-12-02T15:25:00+00:00", "pid": 2452, "log_offset": 50}]}
        self.assertEqual(game_launch_record(state)["launch_pid"], 2767)
        state["game_attempts"].append({"at": "2026-12-02T16:02:00+00:00", "pid": 3000, "log_offset": 150})
        self.assertEqual(game_launch_record(state)["pid"], 3000)

    def test_selected_invalid_slot_removed_without_changing_other_bytes(self):
        original = fixture()
        changed = remove_slots(original, {2: 690426041}, {27600})
        expected = bytearray(unpack_inventory(original))
        expected[122:183] = bytes(61)
        self.assertEqual(unpack_inventory(changed), expected)
        self.assertEqual(occupied(unpack_inventory(changed)), [{"slot": 0, "type": 1, "id": 27600}])

    def test_valid_item_stale_selection_and_out_of_range_are_refused(self):
        for selected in ({0: 27600}, {2: 99999}, {-1: 1}, {4: 1}, {}):
            with self.subTest(selected=selected), self.assertRaises(ValueError):
                remove_slots(fixture(), selected, {27600})

    def test_truncated_trailing_and_length_mismatched_blobs_are_refused(self):
        blob = fixture()
        for invalid in (blob[:3], blob[:-2], blob + b"trailing", struct.pack("<I", 61) + blob[4:]):
            with self.subTest(size=len(invalid)), self.assertRaises((ValueError, zlib.error)):
                unpack_inventory(invalid)


if __name__ == "__main__":
    unittest.main()
