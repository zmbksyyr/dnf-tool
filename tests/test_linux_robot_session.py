from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from linux_robot_session import fresh_config, market_environment, status
from linux_session import owned_services
from windows_session import read_ini


class LinuxRobotSessionTests(unittest.TestCase):
    def test_stopped_robot_has_status_when_the_game_failed_to_stop(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            server = workspace / 'x/dnf-tool/sessions/linux'
            server.mkdir(parents=True)
            (server / 'state.json').write_text(json.dumps({'phase': 'stop-incomplete'}), encoding='utf-8')
            binary = workspace / 'robot'
            binary.write_bytes(b'fixture')
            state = {'phase': 'stopped', 'executable': str(binary), 'sha256': sha256(b'fixture').hexdigest(),
                     'config': str(workspace / 'config'), 'source_commit': 'fixture'}
            with patch('linux_robot_session.processes', return_value=[]), patch('linux_robot_session.runtime_facts') as game, \
                    patch('linux_robot_session.subprocess.check_output', return_value='127.0.0.1'):
                receipt = status(workspace, state)
            game.assert_not_called()
            self.assertIsNone(receipt['server_runtime'])
            self.assertIsNone(receipt['main_pid'])
            self.assertFalse(receipt['ready'])

    def test_market_children_get_private_32bit_libraries_without_host_64bit_override(self):
        root = Path('/root/dnf-tool/game-root')
        inherited = {'PATH': '/usr/bin', 'LD_LIBRARY_PATH': '/other', 'GCONV_PATH': '/other'}
        environment = market_environment(root, inherited)
        self.assertEqual(environment['PATH'], '/usr/bin')
        self.assertEqual(environment['LD_LIBRARY_PATH'].split(':'),
                         [str(root / part) for part in ('lib', 'usr/lib', 'dp2/lib', 'home/neople/game')])
        self.assertEqual(environment['GCONV_PATH'], str(root / 'usr/lib/gconv'))
        self.assertEqual(inherited['LD_LIBRARY_PATH'], '/other')

    def test_fresh_config_points_iteminfo_at_private_services(self):
        location = Path(__file__).resolve().parents[3] / 'x/dnf-tool/tests'
        location.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=location) as temporary:
            workspace = Path(temporary)
            source = workspace / 'source'
            config = workspace / 'runtime/config'
            defaults = source / 'internal/bootstrap/runtime/defaults'
            defaults.mkdir(parents=True)
            (defaults / 'robot_config.ini').write_text('[auto]\nauto_target_online_count=20\nauto_actions=true\n')
            original = workspace / 'x/dnf-tool/sessions/windows/instance/robot/conf'
            original.mkdir(parents=True)
            (original / 'config.ini').write_text('[Robot]\nDfGameR=old\n[Services]\nRoot=old\n')
            server_root = workspace / 'private-game'
            fresh_config(workspace, source, {'root': str(server_root)}, config, workspace / 'runtime', '192.168.1.5')
            market = read_ini(config / 'conf/market_config.ini')
            self.assertEqual(market['iteminfo']['targets'].split(','),
                             [str(server_root / 'home/neople' / name / 'iteminfo.dat') for name in ('auction', 'point')])
            self.assertEqual(read_ini(config / 'conf/robot_config.ini')['auto']['auto_actions'], 'false')

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux /proc ownership check')
    def test_private_image_is_owned_when_robot_starts_it_outside_chroot(self):
        location = Path(__file__).resolve().parents[3] / 'x/dnf-tool/tests'
        location.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=location) as temporary:
            root = Path(temporary).resolve()
            image = root / 'df_point_r'
            shutil.copy2('/bin/sleep', image)
            child = subprocess.Popen([str(image), '30'])
            try:
                observed = next(row for row in owned_services(root) if row['pid'] == child.pid)
                self.assertEqual(observed['exe'], str(image))
                self.assertEqual(observed['process_root'], '/')
                self.assertNotIn(os.getpid(), [row['pid'] for row in owned_services(root)])
            finally:
                child.terminate()
                child.wait(timeout=5)


if __name__ == '__main__':
    unittest.main()
