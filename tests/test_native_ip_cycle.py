import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from native_ip_cycle import check_changes
from native_probe import IP_CHECKS, probe_passed


class NativeIPTests(unittest.TestCase):
    def test_endpoint_updates_preserve_comments_database_fields_and_line_endings(self):
        before = b'[server]\r\n this_ip = 127.0.0.1  # comment\r\ndb_ip=127.0.0.1\r\n# this_ip=old\r\n'
        after = before.replace(b' = 127.0.0.1', b' = 192.0.2.42')
        self.assertEqual(check_changes(before, after, '192.0.2.42'), (True, 1))
        self.assertFalse(check_changes(before, after.replace(b'db_ip=127.0.0.1', b'db_ip=192.0.2.42'), '192.0.2.42')[0])
        self.assertFalse(check_changes(before, after.replace(b'\r\n', b'\n'), '192.0.2.42')[0])

    def test_missing_wrong_and_positional_endpoints_are_checked(self):
        before = b'5.Define_DBMW_TCP_IP 127.0.0.1 100\nRelay foo 127.0.0.1 7000\nudp_ip_of_channel=127.0.0.1\n'
        after = before.replace(b'127.0.0.1', b'192.0.2.42')
        self.assertEqual(check_changes(before, after, '192.0.2.42'), (True, 3))
        self.assertFalse(check_changes(before, before, '192.0.2.42')[0])
        self.assertFalse(check_changes(before, after.replace(b'192.0.2.42', b'192.0.2.43', 1), '192.0.2.42')[0])
        self.assertFalse(check_changes(before, after+b'extra=1\n', '192.0.2.42')[0])

    def test_acceptance_rejects_missing_checks_wrong_binary_bad_input_and_partial_samples(self):
        receipt = {'passed': True, 'checks': dict.fromkeys(IP_CHECKS, True), 'gui_sha256': 'actual',
                   'forced_cleanup': False, 'exit_code': 0, 'pids': [10, 11], 'copied_cfg_count': 1,
                   'updated_cfg_count': 1, 'updated_endpoints': 3,
                   'configuration_samples': [{'path': 'channel.cfg', 'changed': True, 'endpoints': 3,
                                              'before_sha256': 'old', 'after_sha256': 'new'}],
                   'invalid_attempts': [{'requested': v, 'actual': v, 'set_result': 1}
                                        for v in ('0.0.0.0', '255.255.255.255', '999.1.2.3', '::1')]}
        self.assertTrue(probe_passed('ip', receipt, 0, 'actual'))
        for field, value in [('exit_code', 1), ('normal_stop_pending', True), ('pids', [10]),
                             ('copied_cfg_count', 2), ('updated_cfg_count', 2), ('updated_endpoints', 4),
                             ('invalid_attempts', []), ('configuration_samples', [])]:
            bad = copy.deepcopy(receipt)
            bad[field] = value
            with self.subTest(field=field):
                self.assertFalse(probe_passed('ip', bad, 0, 'actual'))
        for check in IP_CHECKS:
            bad = copy.deepcopy(receipt)
            del bad['checks'][check]
            self.assertFalse(probe_passed('ip', bad, 0, 'actual'))
        bad = copy.deepcopy(receipt)
        bad['invalid_attempts'][0]['actual'] = '127.0.0.1'
        self.assertFalse(probe_passed('ip', bad, 0, 'actual'))
        self.assertFalse(probe_passed('ip', receipt, 0, 'wrong'))


if __name__ == '__main__':
    unittest.main()
