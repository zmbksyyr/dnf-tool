"""The owned-asset guard must keep real accounts out and accept our fixtures."""
import sys
import unittest
from pathlib import Path

from dnf_tool.runner import ROOT

sys.path.insert(0, str(ROOT / "tools"))
import owned_assets  # noqa: E402


class OwnedUidTests(unittest.TestCase):
    def test_accepts_range_boundaries(self):
        low, high = owned_assets.owned_uid_range()
        self.assertTrue(owned_assets.is_owned_uid(low))
        self.assertTrue(owned_assets.is_owned_uid(high))

    def test_rejects_real_and_invalid_ids(self):
        low, high = owned_assets.owned_uid_range()
        self.assertFalse(owned_assets.is_owned_uid(low - 1))
        self.assertFalse(owned_assets.is_owned_uid(high + 1))
        self.assertFalse(owned_assets.is_owned_uid(None))
        self.assertFalse(owned_assets.is_owned_uid("not-a-uid"))


class OwnedDatabaseTests(unittest.TestCase):
    def test_accepts_isolated_datadir_with_windows_separators(self):
        root = owned_assets.database_root()
        self.assertTrue(owned_assets.is_owned_linux_database(root))
        self.assertTrue(owned_assets.is_owned_linux_database(root.replace("/", "\\") + "/"))

    def test_rejects_the_real_game_database(self):
        self.assertFalse(owned_assets.is_owned_linux_database("/home/neople/game"))

    def test_repository_profile_declares_the_limits(self):
        profile = owned_assets.profile()
        for key in owned_assets.DEFAULTS:
            self.assertIn(key, profile)
        self.assertLess(profile["owned_robot_uid_start"], profile["owned_robot_uid_end"])


class ProfileFallbackTests(unittest.TestCase):
    def test_missing_profile_falls_back_to_defaults(self):
        original = owned_assets.PROFILE
        try:
            owned_assets.PROFILE = Path("does-not-exist/acceptance-profile.json")
            self.assertEqual(owned_assets.profile(), owned_assets.DEFAULTS)
        finally:
            owned_assets.PROFILE = original


if __name__ == "__main__":
    unittest.main()
