import configparser
import copy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import windows_session


class ExistingWindowsSessionTests(unittest.TestCase):
    def setUp(self):
        self.state = {'phase': 'starting', 'pid': 42, 'package': 'package', 'instance': 'instance'}
        self.manifest = configparser.RawConfigParser()
        self.manifest.read_dict({'robot': {'enabled': '1'}})
        self.gui = MagicMock()
        self.gui.service_row.side_effect = lambda w, name: {'game': '应用已初始化', 'robot': '进程运行中'}[name]
        self.gui.rows.return_value = ['game 应用已初始化', 'robot 进程运行中']

    def test_existing_launch_can_be_confirmed_without_starting_processes(self):
        kernel = MagicMock()
        channel, stun = MagicMock(return_value={'ready': True}), MagicMock(return_value={'ready': True})
        with patch.object(windows_session, 'controller_handle', return_value=(kernel, 99)), \
                patch.object(windows_session, 'read_ini', return_value=self.manifest), \
                patch.object(windows_session, 'save') as save, \
                patch.object(windows_session.subprocess, 'Popen') as launch:
            result = windows_session.confirm_running(self.state, Path('state.json'), 1, self.gui, channel, stun)
            self.assertEqual(self.state['phase'], 'running')
            self.assertFalse(result['launch_performed'])
            self.assertEqual(result['controller_pid'], 42)
            self.assertEqual(result['prior_phase'], 'starting')
            save.assert_called_once()
            channel.assert_called_once_with(7001)
            stun.assert_called_once_with()
            launch.assert_not_called()
            kernel.CloseHandle.assert_called_once_with(99)

    def test_missing_game_robot_or_protocol_never_marks_running(self):
        for problem in ('game', 'robot', 'protocol'):
            state = copy.deepcopy(self.state)
            gui = MagicMock()
            gui.service_row.side_effect = lambda w, n: '' if n == problem else {'game':'应用已初始化', 'robot':'进程运行中'}[n]
            channel = MagicMock(side_effect=RuntimeError('protocol rejected')) if problem == 'protocol' else MagicMock()
            kernel = MagicMock()
            with self.subTest(problem=problem), \
                    patch.object(windows_session, 'controller_handle', return_value=(kernel, 99)), \
                    patch.object(windows_session, 'read_ini', return_value=self.manifest), \
                    patch.object(windows_session, 'save') as save:
                with self.assertRaises((ValueError, RuntimeError)):
                    windows_session.confirm_running(state, Path('state.json'), 1, gui, channel, MagicMock())
                self.assertEqual(state, self.state)
                save.assert_not_called()
                kernel.CloseHandle.assert_called_once_with(99)

    def test_terminal_state_missing_window_or_exited_controller_rejected(self):
        for phase, window in (('stopped', 1), ('starting', None)):
            state = dict(self.state, phase=phase)
            with self.subTest(phase=phase), patch.object(windows_session, 'controller_handle') as handle:
                with self.assertRaises(ValueError):
                    windows_session.confirm_running(state, Path('state.json'), window, self.gui, MagicMock(), MagicMock())
                handle.assert_not_called()
        with patch.object(windows_session, 'controller_handle', return_value=(MagicMock(), None)):
            with self.assertRaises(ValueError):
                windows_session.confirm_running(self.state, Path('state.json'), 1, self.gui, MagicMock(), MagicMock())

    def test_launch_log_baseline_tracks_original_files_without_reading_content(self):
        import json
        location = Path(__file__).resolve().parents[3] / 'x/dnf-tool/tests'
        location.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=location) as temporary:
            directory = Path(temporary)
            instance = directory / 'instance'
            log = instance / 'service-logs/game.stdout.private.log'
            log.parent.mkdir(parents=True)
            log.write_bytes(b'old original output')
            source = instance / 'home/neople/game/df_game_r'
            source.parent.mkdir(parents=True)
            source.write_bytes(b'ELF asset')
            path = windows_session.record_log_baseline(instance, directory)
            data = json.loads(Path(path).read_text(encoding='utf-8'))
            self.assertEqual(set(data['files']), {str(log)})
            self.assertEqual(data['files'][str(log)]['size'], 19)
            self.assertNotIn('old original output', Path(path).read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
