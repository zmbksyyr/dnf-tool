import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from gm_bridge_export import FILES, verify_export


class ExportIdentityTests(unittest.TestCase):
    def test_export_must_match_actual_source_connection_channel_and_nonempty_guide(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.lua"
            source.write_bytes(b"-- the selected build's bridge\n")
            (root / FILES[0]).write_bytes(source.read_bytes())
            connection = {"host": "test-host", "port": 1234, "user": "fixture-user", "password": "fixture-value"}
            configuration = dict(connection, channel=3011)
            (root / FILES[1]).write_text(json.dumps(configuration), encoding="utf-8")
            (root / FILES[2]).write_bytes(b"the actual export guide")
            self.assertTrue(all(verify_export(root, source, connection, 3011).values()))
            for key, changed in (("host", "another-host"), ("port", 1235), ("user", "another-user"),
                                 ("password", "another-value"), ("channel", 3012)):
                with self.subTest(key=key):
                    (root / FILES[1]).write_text(json.dumps(dict(configuration, **{key: changed})), encoding="utf-8")
                    self.assertFalse(all(verify_export(root, source, connection, 3011).values()))
            (root / FILES[1]).write_text(json.dumps(configuration), encoding="utf-8")
            (root / FILES[0]).write_bytes(b"-- a previous bridge version\n")
            self.assertFalse(all(verify_export(root, source, connection, 3011).values()))
            (root / FILES[0]).write_bytes(source.read_bytes())
            (root / FILES[2]).write_bytes(b"")
            self.assertFalse(all(verify_export(root, source, connection, 3011).values()))

    def test_missing_or_incomplete_export_cannot_be_accepted(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.assertRaises(FileNotFoundError):
                verify_export(root, root / "source.lua", {}, 3011)


if __name__ == "__main__":
    unittest.main()
