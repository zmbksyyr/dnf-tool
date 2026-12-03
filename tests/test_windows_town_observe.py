from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from windows_town_observe import game_pid


class NativeOriginalGameSelectionTests(unittest.TestCase):
    def test_exact_initialized_game_does_not_select_other_services(self):
        rows = ['robot  |  进程运行中 · PID 51', 'game  |  进程运行中（应用已初始化） · PID 123',
                'game-extra  |  进程运行中（应用已初始化） · PID 66']
        self.assertEqual(game_pid(rows), 123)

    def test_missing_ambiguous_uninitialized_or_malformed_identity_rejected(self):
        valid = 'game  |  进程运行中（应用已初始化） · PID 123'
        for rows in ([], [valid, valid], ['game  |  进程运行中 · PID 123'],
                     ['game  |  进程运行中（应用已初始化） · PID 0'],
                     [valid + ' stale'], ['robot  |  进程运行中（应用已初始化） · PID 123']):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                game_pid(rows)


if __name__ == '__main__':
    unittest.main()
