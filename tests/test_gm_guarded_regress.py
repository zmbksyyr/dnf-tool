import copy
import hashlib
from pathlib import Path
import sys
import unittest
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from gm_guarded_regress import TABLES, preserve_configuration, restoration_matches, restore_route, verified_tables


class GuardedRestorationTests(unittest.TestCase):
    def test_config_restores_equivalent_ini_bytes_but_keeps_unexpected_changes(self):
        location = Path(__file__).resolve().parents[3] / 'x/dnf-tool/tests'
        location.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=location) as temporary:
            workspace = Path(temporary)
            path = workspace / 'x/dnf-tool/sessions/gm/config/settings.ini'
            path.parent.mkdir(parents=True)
            original = b'\xef\xbb\xbf[grab]\r\nauto=1\r\n[ui]\r\nhotkey=Tab\r\n'
            path.write_bytes(original)
            receipt = preserve_configuration(workspace, workspace)
            changed = b'[grab]\nauto = 0\n[ui]\nhotkey = Tab\n'
            path.write_bytes(changed)
            with self.assertRaises(ValueError):
                restore_route(receipt, workspace)
            self.assertEqual(path.read_bytes(), changed)
            path.write_bytes(b'[grab]\nauto = 1\n[ui]\nhotkey = Tab\n')
            self.assertTrue(restore_route(receipt, workspace))
            self.assertEqual(path.read_bytes(), original)
            Path(receipt['backup']).write_bytes(b'changed backup')
            with self.assertRaises(ValueError):
                restore_route(receipt, workspace)

    def test_route_restoration_preserves_later_configuration_changes(self):
        location = Path(__file__).resolve().parents[3] / 'x/dnf-tool/tests'
        location.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=location) as temporary:
            directory = Path(temporary)
            path, backup = directory / 'settings.ini', directory / 'before.ini'
            backup.write_bytes(b'original')
            path.write_bytes(b'direct')
            receipt = {'path': str(path), 'backup': str(backup), 'status': 'applied',
                       'before_sha256': hashlib.sha256(b'original').hexdigest(),
                       'applied_sha256': hashlib.sha256(b'direct').hexdigest()}
            path.write_bytes(b'later change')
            with self.assertRaises(ValueError):
                restore_route(receipt, directory)
            self.assertEqual(path.read_bytes(), b'later change')
            path.write_bytes(b'direct')
            self.assertTrue(restore_route(receipt, directory))
            self.assertEqual(path.read_bytes(), b'original')
            backup.write_bytes(b'[db]\nhost=127.0.0.1\nport=3306\n')
            receipt.update(before_sha256=hashlib.sha256(backup.read_bytes()).hexdigest(), direct_host='172.26.1.2')
            path.write_bytes(b'[db]\r\nhost = 172.26.1.2\r\nport = 3307\r\n')
            with self.assertRaises(ValueError):
                restore_route(receipt, directory)
            path.write_bytes(b'[db]\r\nhost = 172.26.1.2\r\nport = 3306\r\n')
            self.assertTrue(restore_route(receipt, directory))
            self.assertEqual(path.read_bytes(), backup.read_bytes())

    def test_database_wide_changes_and_missing_observations_cannot_pass(self):
        before = {'rewards': {'data': {'targets': [[44, 17000063], [43, 17000062]],
                     'sources': {'44': 'original'}, 'datadir': '/root/dnf-tool/mysql/data',
                     'triggers_sha256': 'triggers',
                     'tables': {name: {'sha256': 'original', 'columns': ['id'], 'owned_rows': [],
                                      'counter': 4, 'count': 0}
                                for name in ('postal', 'letter', 'user_items', 'creature_items')}},
                     'billing': {name: {'sha256': 'original', 'columns': ['account', 'cera'], 'count': 43}
                                 for name in ('cash_cera', 'cash_cera_point')}},
                  'tables': {name: {'sha256': 'original', 'columns': ['id'], 'count': 44} for name in TABLES},
                  'schema_sha256': 'original'}
        self.assertTrue(restoration_matches(before, copy.deepcopy(before)))
        for mutate in (
            lambda row: row['tables']['taiwan_cain_2nd.inventory'].update(sha256='changed'),
            lambda row: row.update(schema_sha256='temporary_table_left'),
            lambda row: row['rewards']['data']['tables']['letter'].update(counter=5),
            lambda row: row['tables'].pop('taiwan_cain.charac_view'),
        ):
            after = copy.deepcopy(before)
            mutate(after)
            self.assertFalse(restoration_matches(before, after))
        for missing in ({}, {'rewards': before['rewards']}, {**before, 'schema_sha256': ''}):
            self.assertFalse(restoration_matches(missing, missing))
        extra = ('taiwan_cain.new_charac_quest', 'taiwan_cain.charac_quest_shop')
        for table in extra:
            before['tables'][table] = {'sha256': 'quest-original', 'columns': ['charac_no', 'data'], 'count': 44}
        self.assertTrue(restoration_matches(before, copy.deepcopy(before), extra))
        after = copy.deepcopy(before)
        after['tables'][extra[0]]['sha256'] = 'lost-other-character-quest'
        self.assertFalse(restoration_matches(before, after, extra))
        before['tables'].pop(extra[1])
        self.assertFalse(restoration_matches(before, copy.deepcopy(before), extra))

    def test_extra_table_names_cannot_inject_queries(self):
        self.assertEqual(verified_tables([TABLES[0], 'taiwan_cain.new_charac_quest']),
                         TABLES + ('taiwan_cain.new_charac_quest',))
        for table in ('quest', 'a.b;drop table c', 'a.b c', 'a.`b`', 'a.b.c'):
            with self.subTest(table=table), self.assertRaises(ValueError):
                verified_tables([table])


if __name__ == '__main__':
    unittest.main()
