import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from gm_account_session import unchanged_except_password
from client_login_probe import launcher_outcome
from gm_password_cycle import EXPECTED, cycle_passed


class AccountProbeTests(unittest.TestCase):
    def test_restore_refuses_unrelated_account_changes(self):
        original = {'UID': 42, 'accountname': 'dedicated', 'password': 'old', 'VIP': '0'}
        self.assertTrue(unchanged_except_password(original, dict(original, password='new')))
        self.assertFalse(unchanged_except_password(original, dict(original, UID=43)))
        self.assertFalse(unchanged_except_password(original, dict(original, VIP='1')))
        self.assertFalse(unchanged_except_password(original, {'UID': 42, 'password': 'new'}))

    def test_launcher_requires_decision_and_matching_owned_process_count(self):
        self.assertEqual(launcher_outcome('账号密码错误或不存在!', []), 'credential_rejected')
        self.assertEqual(launcher_outcome('登录成功!', [42]), 'credential_accepted_game_started')
        for message, pids in [('登录成功!', []), ('登录成功!', [42, 43]), ('', [42]),
                              ('账号密码错误或不存在!', [42]), ('数据库连接失败!', [])]:
            with self.subTest(message=message, pids=pids):
                self.assertEqual(launcher_outcome(message, pids), 'unresolved')

    def test_password_cycle_requires_all_decisions_and_restoration(self):
        steps = set(EXPECTED) | {'prepare', 'password', 'restore',
                                 'baseline-old-stop', 'reset-new-stop', 'restored-old-stop'}
        facts = {'commands': {name: {'returncode': 0} for name in steps},
                 'results': {name: {'outcome': outcome} for name, outcome in EXPECTED.items()}}
        facts['results']['password'] = {'operation_completed': True, 'gm_normal_exit_code': 0}
        facts['results']['restore'] = {name: True for name in ('account_restored', 'punishments_restored',
                                                             'protected_unchanged', 'configuration_restored')}
        self.assertTrue(cycle_passed(facts))
        facts['results']['reset-old']['outcome'] = 'credential_accepted_game_started'
        self.assertFalse(cycle_passed(facts))
        facts['results']['reset-old']['outcome'] = EXPECTED['reset-old']
        facts['results']['restore']['protected_unchanged'] = False
        self.assertFalse(cycle_passed(facts))
        facts['results']['restore']['protected_unchanged'] = True
        del facts['commands']['restored-old-stop']
        self.assertFalse(cycle_passed(facts))
