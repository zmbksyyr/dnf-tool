import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from robot_market_iteminfo import iteminfo_result_matches


class MarketItemInfoTests(unittest.TestCase):
    def test_failed_call_skipped_targets_or_missing_observation_cannot_pass(self):
        paths = {'auction': '/private/auction/iteminfo.dat', 'point': '/private/point/iteminfo.dat', 'source': '/private/pvf/iteminfo.dat'}
        observed = {'game_pid': 10, 'stock_counts': {'auction': 0, 'point': 0},
                    'services': {name: {'bin': '/private/' + name, 'pids': [pid], 'listening': True}
                                 for name, pid in (('auction', 21), ('point', 22))},
                    'iteminfo': [{'name': name, 'path': path, 'sha256': 'same', 'size': 50, 'mode': 420} for name, path in paths.items()]}
        before = {'auto_running': False, 'services': {
            name: {'bin': value['bin'], 'pid': value['pids'][0], 'listening': True, 'status': 'ready'}
            for name, value in observed['services'].items()}}
        after, observed_after = copy.deepcopy(before), copy.deepcopy(observed)
        for name in ('auction', 'point'):
            after['services'][name]['pid'] += 10
            observed_after['services'][name]['pids'][0] += 10
        result = {'targets': [paths['auction'], paths['point']], 'synced': 2, 'skipped': 0}
        calls = [{'cmd': 'marketSyncItemInfo', 'response': {'ok': True, 'result': {'ok': True, 'result': result}}}]
        self.assertTrue(iteminfo_result_matches(calls, before, after, observed, observed_after))
        for changed in ({'error': 'restart failed'}, {'response': {'ok': True, 'result': {'ok': False, 'error': 'failed'}}}):
            self.assertFalse(iteminfo_result_matches([{**calls[0], **changed}], before, after, observed, observed_after))
        for changed in ({'targets': ['/wrong']}, {'synced': 0, 'skipped': 4}, {'error': 'startup failed'}):
            bad = copy.deepcopy(calls)
            bad[0]['response']['result']['result'].update(changed)
            self.assertFalse(iteminfo_result_matches(bad, before, after, observed, observed_after))
        for mutate in (
            lambda row: row['iteminfo'].pop(),
            lambda row: row['iteminfo'][0].update(sha256='old'),
            lambda row: row['iteminfo'][0].update(mode=511),
            lambda row: row.update(game_pid=11),
            lambda row: row['stock_counts'].update(auction=1),
            lambda row: row['services']['point'].update(pids=[]),
        ):
            bad = copy.deepcopy(observed_after)
            mutate(bad)
            self.assertFalse(iteminfo_result_matches(calls, before, after, observed, bad))
        self.assertFalse(iteminfo_result_matches(calls, before, before, observed, observed))
        self.assertFalse(iteminfo_result_matches(calls * 2, before, after, observed, observed_after))


if __name__ == '__main__':
    unittest.main()
