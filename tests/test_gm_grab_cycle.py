import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from gm_grab_cycle import cycle_passed


class GrabCycleTests(unittest.TestCase):
    def test_collected_skip_wrong_item_or_unrestored_state_cannot_pass(self):
        facts = {'assets_unchanged': True, 'configuration_restored': True, 'window_order_restored': True,
                 'before': {'inventory_rows_sha256': 'original'}, 'after': {'inventory_rows_sha256': 'original'},
                 'command': {'returncode': 0}, 'expected_id': 27600, 'observed_ids': [27600],
                 'report': {'passed': True, 'counts': {'pass': 1, 'fail': 0, 'skip': 0},
                            'cases': {'env.grab_live': {'status': 'pass'}}}}
        self.assertTrue(cycle_passed(facts))
        for field, value in (('observed_ids', []), ('observed_ids', [19210]), ('observed_ids', [27600, 19210]),
                             ('expected_id', None), ('assets_unchanged', False), ('configuration_restored', False),
                             ('window_order_restored', False), ('after', {'inventory_rows_sha256': 'changed'}),
                             ('command', {'returncode': 1}), ('error', 'failed'), ('restoration_error', 'changed')):
            partial = copy.deepcopy(facts)
            partial[field] = value
            self.assertFalse(cycle_passed(partial), (field, value))
        partial = copy.deepcopy(facts)
        partial['report'].update(passed=False, counts={'pass': 0, 'fail': 0, 'skip': 1},
                                 cases={'env.grab_live': {'status': 'skip'}})
        self.assertFalse(cycle_passed(partial))
        self.assertFalse(cycle_passed({}))


if __name__ == '__main__':
    unittest.main()
