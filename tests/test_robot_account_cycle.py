import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from robot_account_cycle import data_guard


def table(columns, rows, counter=None):
    return {'columns': columns, 'rows': rows, 'counter': counter, 'engine':'InnoDB', 'collation':'utf8_general_ci'}


class AccountCycleDataGuardTests(unittest.TestCase):
    def setUp(self):
        self.before = {'schema_sha256':'same schema', 'tables':{
            'd_taiwan.accounts':table(['UID','password'],[[17000000,'old'],[17000001,'other']]),
            'taiwan_cain.charac_stat':table(['charac_no','village','last_play_time','total_play_time'],[[1,2,'old',3],[2,5,'old',4]]),
            'taiwan_cain_2nd.inventory':table(['charac_no','money','inventory'],[[1,123,b'asset bytes'],[2,456,b'other bytes']]),
            'taiwan_cain_log.dnf_hack_log':table(['m_id','charac_no','hack_type','cnt','last_time'],[[17000000,1,7,1,'old']]),
            'd_taiwan.member_punish_info':table(['m_id','reason'],[]),
        }}

    def test_expected_target_play_statistics_preserved_without_ignoring_assets(self):
        after=copy.deepcopy(self.before)
        after['tables']['taiwan_cain.charac_stat']['rows'][0][2:] = ['new',8]
        after['tables']['taiwan_cain_log.dnf_hack_log']['rows'].append([17000000,1,8,2,'new'])
        result=data_guard(self.before,after,17000000,1)
        self.assertTrue(result['passed'])
        self.assertEqual(result['natural_changes']['taiwan_cain_log.dnf_hack_log']['added'],1)

    def test_changed_asset_other_account_unrestored_ban_and_location_all_rejected(self):
        mutations=(('d_taiwan.accounts',0,1,'changed password'),
                   ('d_taiwan.accounts',1,1,'other changed password'),
                   ('taiwan_cain_2nd.inventory',0,1,999),
                   ('taiwan_cain_2nd.inventory',1,2,b'other changed asset'),
                   ('taiwan_cain.charac_stat',0,1,9),
                   ('taiwan_cain.charac_stat',1,2,'other login'))
        for name,row,column,value in mutations:
            after=copy.deepcopy(self.before)
            after['tables'][name]['rows'][row][column]=value
            with self.subTest(name=name,column=column), self.assertRaises(ValueError):
                data_guard(self.before,after,17000000,1)
        after=copy.deepcopy(self.before)
        after['tables']['d_taiwan.member_punish_info']['rows'].append([17000000,'still banned'])
        with self.assertRaises(ValueError):data_guard(self.before,after,17000000,1)

    def test_original_log_deletion_other_target_or_rewritten_log_cannot_pass(self):
        original=[17000000,1,7,1,'old']
        for rows in ([],[[17000000,1,8,2,'new']],[original,[17000001,2,8,1,'new']],
                     [original,[17000000,2,8,1,'new']], [[17000000,1,7,0,'new']]):
            after=copy.deepcopy(self.before)
            after['tables']['taiwan_cain_log.dnf_hack_log']['rows']=rows
            with self.subTest(rows=rows),self.assertRaises(ValueError):
                data_guard(self.before,after,17000000,1)

    def test_original_game_may_increase_existing_target_statistics_without_rewriting_identity(self):
        after=copy.deepcopy(self.before)
        after['tables']['taiwan_cain_log.dnf_hack_log']['rows'][0][3:]=[5,'new']
        result=data_guard(self.before,after,17000000,1)
        self.assertEqual(result['natural_changes']['taiwan_cain_log.dnf_hack_log']['kind'],
                         'original-target-aggregated-login-statistics')
        after['tables']['taiwan_cain_log.dnf_hack_log']['rows'][0][2]=9
        with self.assertRaises(ValueError):data_guard(self.before,after,17000000,1)

    def test_schema_or_counter_changes_are_not_hidden_by_same_rows(self):
        for change in ('schema','table','counter','engine'):
            after=copy.deepcopy(self.before)
            if change=='schema':after['schema_sha256']='changed'
            elif change=='table':after['tables'].pop('d_taiwan.accounts')
            elif change=='counter':after['tables']['d_taiwan.accounts']['counter']=999
            else:after['tables']['d_taiwan.accounts']['engine']='changed'
            with self.subTest(change=change),self.assertRaises(ValueError):
                data_guard(self.before,after,17000000,1)


if __name__=='__main__':
    unittest.main()
