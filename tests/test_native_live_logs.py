from pathlib import Path
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from native_live_logs import read_fresh_source, displayed_source_matches


class RealLogSourceTests(unittest.TestCase):
    def test_old_ready_marker_is_not_fresh_start_evidence(self):
        location = Path(__file__).resolve().parents[3] / 'x/dnf-tool/tests'
        location.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=location) as temp:
            path = Path(temp) / 'game.init'
            path.write_bytes(b'actual ready marker\n')
            old = {str(path): {'size': path.stat().st_size, 'mtime_ns': path.stat().st_mtime_ns - 1}}
            path.write_bytes(path.read_bytes() + b'new unrelated line\n')
            with self.assertRaises(ValueError):
                read_fresh_source(path, old, time.time() - 5, b'actual ready marker')
            observed = read_fresh_source(path, old, time.time() - 5, b'new unrelated line')
            self.assertEqual(observed['fresh'], b'new unrelated line\n')

    def test_unchanged_old_mtime_and_missing_marker_are_rejected(self):
        location = Path(__file__).resolve().parents[3] / 'x/dnf-tool/tests'
        location.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=location) as temp:
            path = Path(temp) / 'source.log'
            path.write_bytes(b'current actual original source\n')
            old = {str(path): {'size': 0, 'mtime_ns': path.stat().st_mtime_ns}}
            with self.assertRaises(ValueError):
                read_fresh_source(path, old, time.time() - 5, b'actual')
            with self.assertRaises(ValueError):
                read_fresh_source(path, {}, time.time() + 5, b'actual')
            with self.assertRaises(ValueError):
                read_fresh_source(path, {}, time.time() - 5, b'missing')

    def test_truncated_source_starts_at_zero_and_capture_is_bounded(self):
        location = Path(__file__).resolve().parents[3] / 'x/dnf-tool/tests'
        location.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=location) as temp:
            path = Path(temp) / 'source.log'
            path.write_bytes(b'fresh actual source\n' + b'x' * 600000)
            old = {str(path): {'size': 700000, 'mtime_ns': 0}}
            observed = read_fresh_source(path, old, time.time() - 5, b'fresh actual source')
            self.assertEqual(observed['fresh_offset'], 0)
            self.assertEqual(len(observed['fresh']), 262144)
            self.assertEqual(len(observed['tail']), 262144)

    def test_same_text_in_different_file_or_absent_original_text_is_rejected(self):
        path = Path('instance/current-game.log')
        raw = b'original source line with content\n'
        self.assertTrue(displayed_source_matches(path, str(path), raw.decode(), raw))
        self.assertTrue(displayed_source_matches(path, 'instance/./current-game.log', raw.decode(), raw))
        self.assertTrue(displayed_source_matches(path, 'instance\\.\\current-game.log', raw.decode(), raw))
        self.assertFalse(displayed_source_matches(path, 'instance/old-game.log', raw.decode(), raw))
        self.assertFalse(displayed_source_matches(path, 'instance/current-game.log.other', raw.decode(), raw))
        self.assertFalse(displayed_source_matches(path, str(path), 'unrelated view text', raw))
        self.assertFalse(displayed_source_matches(path, str(path), 'short', b'short\n'))


if __name__ == '__main__':
    unittest.main()
