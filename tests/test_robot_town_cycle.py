import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from robot_town_cycle import character_location_plan, town_action_success, town_data_unchanged


class TownCycleGuardTests(unittest.TestCase):
    def test_login_metadata_does_not_hide_asset_or_non_target_changes(self):
        before={'schema_sha256':'same','tables':{
            'taiwan_cain.charac_stat':{'columns':['charac_no','village','last_play_time','total_play_time'],
                                     'rows':[[1,2,100,10],[2,3,100,10]],'counter':None,'engine':'InnoDB','collation':'same','sha256':'old'},
            'taiwan_cain.inventory':{'columns':['charac_no','gold'],'rows':[[1,10]],
                                    'counter':None,'engine':'InnoDB','collation':'same','sha256':'old'}}}
        after=copy.deepcopy(before)
        after['tables']['taiwan_cain.charac_stat']['rows'][0][2:]=[101,11]
        self.assertTrue(town_data_unchanged(before,after,{10},{1}))
        after['tables']['taiwan_cain.charac_stat']['rows'][1][2]=101
        self.assertFalse(town_data_unchanged(before,after,{10},{1}))
        after=copy.deepcopy(before)
        after['tables']['taiwan_cain.charac_stat']['rows'][0][1]=1
        self.assertFalse(town_data_unchanged(before,after,{10},{1}))
        after=copy.deepcopy(before)
        after['tables']['taiwan_cain.inventory']['sha256']='changed asset'
        self.assertFalse(town_data_unchanged(before,after,{10},{1}))

    def test_partial_or_duplicate_results_cannot_pass(self):
        response = {'ok': True, 'result': {'ok': True, 'result': {
            'requested': 2, 'accepted': 2, 'confirmed': 2, 'failed': 0,
            'robots': [{'uid': 1, 'ok': True}, {'uid': 2, 'ok': True}]}}}
        self.assertTrue(town_action_success(response, {1, 2}))
        for robots in ([{'uid': 1, 'ok': True}], [{'uid': 1, 'ok': True}] * 2,
                       [{'uid': 1, 'ok': True}, {'uid': 2, 'ok': False}]):
            bad = copy.deepcopy(response)
            bad['result']['result']['robots'] = robots
            self.assertFalse(town_action_success(bad, {1, 2}))
        for key in ('ok',):
            bad = copy.deepcopy(response)
            bad[key] = False
            self.assertFalse(town_action_success(bad, {1, 2}))
        bad = copy.deepcopy(response)
        bad['result']['result']['confirmed'] = 1
        self.assertFalse(town_action_success(bad, {1, 2}))

    def test_restoration_updates_only_the_two_location_fields(self):
        self.assertEqual(character_location_plan([(11, 2, 2), (12, 3, 2)],
                                                [(11, 1, 1), (12, 3, 1)], 1),
                         [(2, 2, 11, 1, 1), (3, 2, 12, 3, 1)])
        self.assertEqual(character_location_plan([(11, 2, 2)], [(11, 2, 2)], 1), [])

    def test_unrelated_move_or_character_identity_change_is_preserved(self):
        for current in ([], [(11, 4, 1)], [(12, 1, 1)], [(11, 1, 1)] * 2,
                        [(11, 1, 1), (12, 1, 1)]):
            with self.assertRaises(ValueError):
                character_location_plan([(11, 2, 2)], current, 1)


if __name__ == '__main__':
    unittest.main()
