"""Session-file helpers must keep their historical formatting and hash values."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from dnf_tool.runner import ROOT

import sys

sys.path.insert(0, str(ROOT / "tools"))
import session_files  # noqa: E402


class SaveJsonTests(unittest.TestCase):
    def test_writes_indented_utf8_without_escaping_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "record.json"
            session_files.save_json(path, {"名字": "测试", "ok": True})
            text = path.read_text(encoding="utf-8")
            self.assertIn("测试", text)
            self.assertNotIn("\\u", text)
            self.assertEqual(json.loads(text), {"名字": "测试", "ok": True})
            self.assertIn('\n  "ok"', text)

    def test_can_escape_non_ascii_for_byte_stable_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "record.json"
            session_files.save_json(path, {"名字": "测试"}, ensure_ascii=True)
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("测试", text)
            self.assertIn("\\u", text)
            self.assertEqual(json.loads(text), {"名字": "测试"})

    def test_matches_the_previous_body_exactly(self):
        value = {"b": [1, 2, {"c": None}], "a": "x"}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "record.json"
            session_files.save_json(path, value)
            expected = json.dumps(value, ensure_ascii=False, indent=2)
            self.assertEqual(path.read_text(encoding="utf-8"), expected)


class HashTests(unittest.TestCase):
    def test_file_hash_matches_hashlib_across_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.bin"
            payload = bytes(range(256)) * 8192  # 2 MiB: exercises the block loop
            path.write_bytes(payload)
            self.assertEqual(session_files.file_sha256(path),
                             hashlib.sha256(payload).hexdigest())

    def test_bytes_hash_matches_hashlib(self):
        self.assertEqual(session_files.bytes_sha256(b"abc"),
                         hashlib.sha256(b"abc").hexdigest())


if __name__ == "__main__":
    unittest.main()
