import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
from town_motion_observe import ELF_SHA256, observe_destination, observe_motion


def evidence():
    player = {'uid': 15, 'cid': 21, 'unique_id': 10, 'user_pointer': '0x10000',
              'village': 1, 'area': 0, 'x': 300, 'y': 250, 'state': 3, 'movement': 5}
    robot = dict(player, uid=60, cid=41, unique_id=11, user_pointer='0x20000', x=200)
    samples = []
    for i, (x, direction) in enumerate(((200, 6), (210, 6), (220, 5), (220, 5))):
        samples.append({'seconds': i*.2, 'users': [dict(player), dict(robot, x=x, movement=direction)]})
    return {'at': '2026-12-03T00:00:10+00:00', 'game_pid': 100, 'game_sha256': ELF_SHA256,
            'requested': [15, 60], 'samples': samples}


class TownMotionTests(unittest.TestCase):
    def test_requires_actual_directional_displacement_and_later_stop(self):
        self.assertTrue(observe_motion(evidence(), [60], 15, 21)['motion_observed'])
        for kind in ('only_positions', 'no_stop', 'wrong_direction', 'store', 'missing', 'replaced', 'player_moved'):
            candidate = evidence()
            if kind == 'only_positions':
                for sample in candidate['samples']: sample['users'][1]['movement'] = 5
            elif kind == 'no_stop':
                for sample in candidate['samples']: sample['users'][1]['movement'] = 6
            elif kind == 'wrong_direction': candidate['samples'][0]['users'][1]['movement'] = 4
            elif kind == 'store':
                for sample in candidate['samples']: sample['users'][1]['movement'] = 0
            elif kind == 'missing': candidate['samples'][1]['users'].pop()
            elif kind == 'replaced': candidate['samples'][1]['users'][1]['unique_id'] = 12
            else: candidate['samples'][1]['users'][0]['x'] += 1
            with self.subTest(kind=kind):
                self.assertFalse(observe_motion(candidate, [60], 15, 21)['motion_observed'])

    def test_rejects_ambiguous_identity_stale_offsets_and_wrong_elf(self):
        for kind in ('duplicate', 'offset', 'nan', 'elf', 'timezone', 'unrequested'):
            candidate = evidence()
            if kind == 'duplicate': candidate['samples'][0]['users'].append(copy.deepcopy(candidate['samples'][0]['users'][1]))
            elif kind == 'offset': candidate['samples'][1]['seconds'] = 0
            elif kind == 'nan': candidate['samples'][1]['seconds'] = float('nan')
            elif kind == 'elf': candidate['game_sha256'] = 'other'
            elif kind == 'timezone': candidate['at'] = '2026-12-03T00:00:10'
            else: candidate['requested'] = [15]
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                observe_motion(candidate, [60], 15, 21)
        with self.assertRaises(ValueError): observe_motion(evidence(), [60, 60], 15, 21)

    def test_destination_requires_same_actor_and_real_location_change(self):
        after = evidence()
        before = copy.deepcopy(after)
        before['at'] = '2026-12-03T00:00:00+00:00'
        for sample in before['samples']: sample['users'][1]['village'] = 2
        self.assertTrue(observe_destination(before, after, [60], 1, 0)['destination_observed'])
        for kind in ('same_place', 'replaced', 'missing', 'wrong_destination'):
            candidate = copy.deepcopy(before)
            if kind == 'same_place':
                for sample in candidate['samples']: sample['users'][1]['village'] = 1
            elif kind == 'replaced': candidate['samples'][-1]['users'][1]['cid'] = 42
            elif kind == 'missing': candidate['samples'][-1]['users'].pop()
            else:
                for sample in candidate['samples']: sample['users'][1]['state'] = 5
            with self.subTest(kind=kind):
                self.assertFalse(observe_destination(candidate, after, [60], 1, 0)['destination_observed'])
        for changed in (dict(before, game_pid=101), dict(before, at='2026-12-02T00:00:00+00:00')):
            with self.assertRaises(ValueError): observe_destination(changed, after, [60], 1, 0)


if __name__ == '__main__':
    unittest.main()
