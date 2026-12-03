from pathlib import Path
import struct
import sys
import unittest
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
from inventory_attachment import remove_received_attachment
from inventory_fixture import unpack_inventory


def blob(plain):
    return struct.pack('<I', len(plain)) + zlib.compress(plain)


def material(plain, slot, code, quantity):
    offset = slot*61
    plain[offset+1] = 3
    struct.pack_into('<I', plain, offset+2, code)
    # A different byte at offset 6 detects the historically mistaken quantity offset.
    plain[offset+6] = 9
    struct.pack_into('<I', plain, offset+7, quantity)


class InventoryAttachmentTests(unittest.TestCase):
    def test_actual_quantity_offset_and_other_current_changes_are_preserved(self):
        before = bytearray(4*61)
        material(before, 0, 100, 5)
        current = bytearray(before)
        material(current, 2, 3037, 1)
        material(current, 0, 100, 8)  # Natural acquisition must survive restoration.
        current[3*61+40] = 77
        restored, received = remove_received_attachment(blob(before), blob(current), 3037, 1)
        expected = bytearray(current)
        expected[2*61:3*61] = bytes(61)
        self.assertEqual(unpack_inventory(restored), expected)
        self.assertEqual(received, [{'slot':2, 'type':3, 'quantity':1}])

    def test_missing_duplicate_wrong_quantity_type_and_initial_stack_refused(self):
        empty = bytearray(4*61)
        actual = bytearray(empty)
        material(actual, 2, 3037, 1)
        duplicate = bytearray(actual)
        material(duplicate, 3, 3037, 1)
        wrong_type = bytearray(actual)
        wrong_type[2*61+1] = 1
        for before, current, count in [(empty, empty, 1), (empty, duplicate, 1),
                                        (empty, actual, 2), (empty, wrong_type, 1),
                                        (actual, actual, 1)]:
            with self.subTest(count=count), self.assertRaises(ValueError):
                remove_received_attachment(blob(before), blob(current), 3037, count)

    def test_preoccupied_slot_and_changed_capacity_refused(self):
        before = bytearray(4*61)
        material(before, 2, 100, 1)
        current = bytearray(4*61)
        material(current, 2, 3037, 1)
        with self.assertRaises(ValueError):
            remove_received_attachment(blob(before), blob(current), 3037, 1)
        with self.assertRaises(ValueError):
            remove_received_attachment(blob(bytearray(3*61)), blob(current), 3037, 1)


if __name__ == '__main__':
    unittest.main()
