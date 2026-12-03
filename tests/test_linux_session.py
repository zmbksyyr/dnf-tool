import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import linux_session


class LinuxDatabaseLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.state = {'root': '/root/dnf-tool/game-root', 'mysql': {
            'phase': 'stopped', 'root': '/root/dnf-tool/mysql',
            'config': '/root/dnf-tool/mysql/server.cnf', 'basedir': '/opt/mysql57', 'pid': 91}}

    def test_initialized_and_normally_stopped_can_start_once(self):
        for phase in ('initialized', 'stopped'):
            state = copy.deepcopy(self.state)
            state['mysql']['phase'] = phase
            process = MagicMock(pid=123)
            process.poll.return_value = None
            with self.subTest(phase=phase), \
                    patch.object(linux_session, 'ensure_windows_stopped'), \
                    patch.object(linux_session, 'database_processes', return_value=[]), \
                    patch.object(linux_session, 'isolated_root', return_value=Path(state['root'])), \
                    patch.object(linux_session.socket, 'socket') as sock, \
                    patch.object(Path, 'open', return_value=MagicMock()), \
                    patch.object(linux_session.subprocess, 'Popen', return_value=process) as launch, \
                    patch.object(linux_session.subprocess, 'run', return_value=MagicMock(returncode=0)), \
                    patch.object(linux_session, 'save_state'):
                linux_session.start_database(Path('workspace'), state, Path('state.json'))
                self.assertEqual(state['mysql']['phase'], 'running')
                self.assertEqual(state['mysql']['pid'], 123)
                self.assertEqual(launch.call_count, 1)
                sock.return_value.__enter__.return_value.bind.assert_called_once_with(('0.0.0.0', 3306))

    def test_active_unknown_states_and_live_stopped_process_never_launch(self):
        for phase, alive in (('running', []), ('starting', []), ('failed', []),
                             ('stopped', [{'pid': 91}]), ('initialized', [{'pid': 91}])):
            state = copy.deepcopy(self.state)
            state['mysql']['phase'] = phase
            with self.subTest(phase=phase, alive=bool(alive)), \
                    patch.object(linux_session, 'ensure_windows_stopped'), \
                    patch.object(linux_session, 'database_processes', return_value=alive), \
                    patch.object(linux_session.subprocess, 'Popen') as launch:
                with self.assertRaises(ValueError):
                    linux_session.start_database(Path('workspace'), state, Path('state.json'))
                launch.assert_not_called()

    def test_process_match_requires_executable_and_exact_config_argument(self):
        mysql = self.state['mysql']
        expected = (Path(mysql['basedir']) / 'bin/mysqld').resolve()
        row = {'pid': 91, 'exe': str(expected)}
        for command, match in ((b'mysqld\0--defaults-file=/root/dnf-tool/mysql/server.cnf\0', True),
                               (b'mysqld\0--defaults-file=/root/dnf-tool/mysql/server.cnf.other\0', False),
                               (b'mysqld\0--defaults-file=/other/server.cnf\0', False)):
            with self.subTest(command=command), \
                    patch.object(linux_session, 'owned_services', return_value=[row]), \
                    patch.object(Path, 'read_bytes', return_value=command):
                self.assertEqual(bool(linux_session.database_processes(mysql)), match)
        with patch.object(linux_session, 'owned_services', return_value=[{'pid': 91, 'exe': str(expected.with_name('mysqladmin'))}]), \
                patch.object(Path, 'read_bytes') as read:
            self.assertEqual(linux_session.database_processes(mysql), [])
            read.assert_not_called()

    def test_shutdown_request_is_not_a_process_exit(self):
        state = copy.deepcopy(self.state)
        state['mysql']['phase'] = 'running'
        manifest = MagicMock()
        manifest.sections.return_value = []
        with patch.object(linux_session, 'isolated_root', return_value=Path(state['root'])), \
                patch.object(linux_session, 'read_ini', return_value=manifest), \
                patch.object(linux_session, 'owned_services', return_value=[]), \
                patch.object(Path, 'read_text', return_value='{"shutdown_timeout_seconds":0}'), \
                patch.object(Path, 'exists', return_value=True), \
                patch.object(Path, 'read_bytes', return_value=b'mysqld\0--defaults-file=/root/dnf-tool/mysql/server.cnf\0'), \
                patch.object(linux_session.subprocess, 'run') as shutdown, \
                patch.object(linux_session, 'database_processes', return_value=[{'pid': 91}]), \
                patch.object(linux_session, 'save_state'):
            with self.assertRaises(TimeoutError):
                linux_session.stop_session(Path('workspace'), state, Path('state.json'))
            shutdown.assert_called_once()
            self.assertEqual(state['mysql']['phase'], 'running')


if __name__ == '__main__':
    unittest.main()
