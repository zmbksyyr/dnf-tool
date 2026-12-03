import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from gm_bubble_regress import restoration_matches


class BubbleRestorationTests(unittest.TestCase):
    def test_missing_billing_or_unrestored_data_cannot_pass(self):
        before = {'data': {'targets': [[44, 17000063], [43, 17000062]], 'sources': {'44': 'original'},
                           'datadir': '/root/dnf-tool/mysql/data', 'triggers_sha256': 'triggers',
                           'tables': {name: {'sha256': 'original', 'columns': ['id'], 'owned_rows': [],
                                             'counter': 4, 'count': 0}
                                      for name in ('postal', 'letter', 'user_items', 'creature_items')}},
                  'billing': {name: {'sha256': 'original', 'columns': ['account', 'cera'], 'count': 43}
                              for name in ('cash_cera', 'cash_cera_point')}}
        self.assertTrue(restoration_matches(before, copy.deepcopy(before)))
        for mutate in (
            lambda row: row['billing'].pop('cash_cera'),
            lambda row: row['billing']['cash_cera'].update(sha256='changed'),
            lambda row: row['data']['tables']['postal'].update(counter=5),
            lambda row: row['data']['sources'].update({'43': 'changed'}),
        ):
            after = copy.deepcopy(before)
            mutate(after)
            self.assertFalse(restoration_matches(before, after))
        for missing in ({}, {'data': before['data'], 'billing': {}}):
            self.assertFalse(restoration_matches(missing, missing))


if __name__ == '__main__':
    unittest.main()
