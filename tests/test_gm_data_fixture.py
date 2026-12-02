import copy
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from gm_data_fixture import restore_guard


class GMFixtureOwnershipTests(unittest.TestCase):
    def setUp(self):
        self.record = {"status": "applied", "source": {"character": "original"},
                       "before": {"character_counter": 45, "postal_counter": 8},
                       "applied": {"character_counter": 9920, "postal_counter": 9},
                       "postal": [8, "dnf-tool", 44, 1]}
        self.actual = {"source": {"character": "original"}, "reserved_characters": [],
                       "character_counter": 9920, "postal_counter": 9,
                       "postal": [8, "dnf-tool", 44, 1]}

    def test_changed_mail_or_source_is_not_silently_destroyed(self):
        for change in ({"postal": [8, "another-action", 44, 900]},
                       {"source": {"character": "changed"}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                restore_guard(self.record, dict(self.actual, **change))

    def test_new_characters_or_unrelated_counter_movement_prevents_reset(self):
        for change in ({"reserved_characters": [(46,)]}, {"character_counter": 9921},
                       {"postal_counter": 10}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                restore_guard(self.record, dict(self.actual, **change))

    def test_partial_preparation_and_cleanup_can_be_resumed(self):
        restore_guard(self.record, self.actual)
        record = copy.deepcopy(self.record)
        record["status"] = "prepared"
        restore_guard(record, dict(self.actual, postal=None, postal_counter=8))
        record["status"] = "restored"
        with self.assertRaises(ValueError):
            restore_guard(record, self.actual)
