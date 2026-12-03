import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from party_low_mp_observe import observe_low_mp


def evidence():
    def row(at, sequence, command, **values):
        return dict(timestamp=at, src=60, dst=15, kind=1, sequence=sequence,
                    command=command, actor='1101b303', **values)
    def stop(at, sequence):
        return row(at, sequence, 4, motion=[{'actor': '1101b303', 'controller': '1101b303',
                                           'speed': {'6': 0.0, '7': 0.0}}])
    return [row(100, 1, 13, mp=0), stop(100.3, 2), row(100.3, 2, 5, state=8),
            row(102, 3, 13, mp=112), stop(102.5, 4),
            row(102.5, 4, 25, skill=26, level=1, mp=111), row(102.5, 4, 5, state=43)]


def observe(rows, **kwargs):
    return observe_low_mp(rows, **dict(uid=60, peer=15, actor='1101b303', started=99,
                                      finished=101, skill=26, **kwargs))


class LowMPObservationTests(unittest.TestCase):
    def test_deduplicated_stopped_attack_then_paid_skill_only_proves_capture_sequence(self):
        rows = evidence()
        rows.append(dict(rows[2], timestamp=100.8))
        result = observe(rows)
        self.assertTrue(result['fallback_sequence_observed'])
        self.assertEqual(len(result['zero_mp_attacks']), 1)
        self.assertEqual(result['duplicate_records_ignored'], 1)
        self.assertEqual(result['later_paid_skills'][0]['observed_cost'], 1)

    def test_positive_mp_interleaving_stale_or_missing_zero_cannot_pass(self):
        rows = evidence()
        for prior in [[], [dict(rows[0], mp=28)], [dict(rows[0], timestamp=97)],
                      [rows[0], dict(rows[0], sequence=7, timestamp=100.2, kind=2, mp=28)]]:
            with self.subTest(prior=prior):
                self.assertFalse(observe(prior + rows[1:])['fallback_sequence_observed'])
        self.assertFalse(observe(rows + [dict(rows[0], sequence=2, timestamp=100.3, mp=28)])
                         ['fallback_sequence_observed'])

    def test_wrong_uid_peer_actor_or_unreliable_zero_cannot_pass(self):
        for field, value in [('src', 61), ('dst', 16), ('actor', '1101b403'), ('kind', 2)]:
            rows = evidence()
            rows[0][field] = value
            with self.subTest(field=field):
                self.assertFalse(observe(rows)['fallback_sequence_observed'])

    def test_moving_unknown_or_missing_motion_and_wrong_controller_cannot_pass(self):
        for change in ('moving', 'unknown', 'missing', 'controller', 'actor', 'unreliable'):
            rows = evidence()
            motion = rows[1]['motion'][0]
            if change == 'moving': motion['speed']['7'] = 120.0
            elif change == 'unknown': motion['speed']['6'] = None
            elif change == 'controller': motion['controller'] = '1101b403'
            elif change == 'actor': motion['actor'] = '1101b403'
            elif change == 'unreliable': rows[1]['kind'] = 2
            else: rows.pop(1)
            with self.subTest(change=change):
                self.assertFalse(observe(rows)['fallback_sequence_observed'])

    def test_missing_free_wrong_skill_or_unconfirmed_cast_cannot_pass(self):
        rows = evidence()
        variants = [rows[:3], rows[:5] + rows[6:], rows[:6]]
        for field, value in [('mp', 112), ('skill', 27), ('level', 0), ('kind', 2), ('mp', -1)]:
            changed = copy.deepcopy(rows)
            changed[5][field] = value
            variants.append(changed)
        for candidate in variants:
            with self.subTest(candidate=candidate):
                self.assertFalse(observe(candidate)['fallback_sequence_observed'])

    def test_conflicting_retransmissions_raise_and_input_window_cannot_be_relabelled(self):
        rows = evidence()
        with self.assertRaisesRegex(ValueError, 'Conflicting'):
            observe(rows + [dict(rows[0], mp=1)])
        with self.assertRaisesRegex(ValueError, 'sequence regression'):
            observe(rows + [dict(rows[0], sequence=0, timestamp=100.2, mp=28)])
        self.assertFalse(observe_low_mp(rows, 60, 15, '1101b303', 101, 103, 26)['fallback_sequence_observed'])
        for start, finish in [(99, 99), (99, 160), (float('nan'), 101)]:
            with self.subTest(start=start), self.assertRaises(ValueError):
                observe_low_mp(rows, 60, 15, '1101b303', start, finish, 26)


if __name__ == '__main__':
    unittest.main()
