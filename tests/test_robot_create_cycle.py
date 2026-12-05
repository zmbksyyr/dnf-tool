import copy
import json
from pathlib import Path
import struct
import sys
import unittest
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from robot_create_cycle import action_state_matches, additions, allocations, blob_payload, channel_clock_matches, eligible_equipment_by_slot, purge_success, restoration_plan, restored, table_sql


class CreationGuardTests(unittest.TestCase):
    def test_command_done_does_not_replace_actual_release_and_database_confirmation(self):
        status = {'robots': [{'uid': 2, 'online': True, 'actor_attached': True}], 'running': 1}
        self.assertTrue(action_state_matches(status, {2}, {2}, True))
        self.assertFalse(action_state_matches(status, {2}, set(), False))
        status['robots'][0]['online'] = False
        self.assertFalse(action_state_matches(status, {2}, set(), False))
        status['robots'][0]['actor_attached'] = False
        self.assertFalse(action_state_matches(status, {2}, set(), False))
        status['running'] = 0
        self.assertTrue(action_state_matches(status, {2}, set(), False))
        self.assertFalse(action_state_matches(status, {3}, set(), False))
        self.assertFalse(action_state_matches(status, {2}, {2}, False))

    def test_purge_requires_exact_uid_and_nonzero_actual_deletions(self):
        receipt = {'type': 'dangerous_delete', 'scope': 'uid=2', 'state': 'done', 'finished_at': 'now',
                   'summary': 'accounts=1 characters=1 registry=1 deleted=true'}
        self.assertTrue(purge_success(receipt, 2))
        self.assertFalse(purge_success(receipt, 3))
        self.assertFalse(purge_success(receipt, 2, 'cid'))
        self.assertTrue(purge_success({**receipt, 'scope': 'cid=2'}, 2, 'cid'))
        for key, value in (('type', 'dangerousDeleteAsync'), ('state', 'running'), ('finished_at', ''),
                           ('summary', 'accounts=0 characters=0 registry=0 deleted=true')):
            self.assertFalse(purge_success({**receipt, key: value}, 2))

    def test_observed_mysql_identifiers_are_quoted_without_dropping_real_tables(self):
        self.assertEqual(table_sql('taiwan_login.log_query_ref~'), '`taiwan_login`.`log_query_ref~`')
        self.assertEqual(table_sql('schema.a`b'), '`schema`.`a``b`')
        for invalid in ('no_schema', '.empty', 'schema.\0'):
            with self.assertRaises(ValueError):
                table_sql(invalid)

    def baseline(self):
        return {'schema_sha256': 'same', 'tables': {
            name: {'columns': columns, 'rows': rows, 'sha256': name, 'counter': 10,
                   'engine': 'InnoDB', 'collation': 'latin1_swedish_ci'} for name, columns, rows in (
                ('d_taiwan.accounts', ['UID', 'accountname'], [[1, 'human']]),
                ('taiwan_cain.charac_info', ['charac_no', 'm_id'], [[1, 1]]),
                ('d_starsky.robot_create_batch', ['batch_id', 'payload', 'state'], []),
                ('d_taiwan.dnf_gm_hosts_v1', ['channel_no', 'heartbeat'], [[1, 100]]))}}

    def test_replaced_original_or_unattributed_rows_cannot_be_cleaned(self):
        before = self.baseline()
        after = copy.deepcopy(before)
        after['tables']['d_taiwan.accounts']['rows'].append([17000000, '17000000'])
        plan = restoration_plan(before, after, {17000000}, {2}, {'batch'}, 17999999)
        self.assertEqual(len(plan), 1)
        for rows in ([[1, 'changed'], [17000000, '17000000']], [[1, 'human'], [2, 'unrelated']]):
            after['tables']['d_taiwan.accounts']['rows'] = rows
            with self.assertRaises(ValueError):
                restoration_plan(before, after, {17000000}, {2}, {'batch'}, 17999999)
        with self.assertRaises(ValueError):
            additions([[1], [1]], [[1]])

    def test_only_documented_heartbeat_rows_may_change(self):
        before = self.baseline()
        after = copy.deepcopy(before)
        after['tables']['d_taiwan.dnf_gm_hosts_v1'].update(rows=[[1, 101]], sha256='new heartbeat')
        self.assertTrue(restored(before, after))
        self.assertEqual(restoration_plan(before, after, set(), set(), set(), 17999999), [])
        after['tables']['d_taiwan.accounts']['sha256'] = 'changed'
        self.assertFalse(restored(before, after))
        after = copy.deepcopy(before)
        after['tables']['d_taiwan.dnf_gm_hosts_v1']['counter'] = 11
        self.assertFalse(restored(before, after))
        after['schema_sha256'] = 'changed'
        with self.assertRaises(ValueError):
            restoration_plan(before, after, set(), set(), set(), 17999999)

    def test_terminal_creation_receipt_cannot_overlap_old_identities(self):
        before = self.baseline()
        after = copy.deepcopy(before)
        table = after['tables']['d_starsky.robot_create_batch']
        table['rows'] = [['batch', json.dumps({'uids': [17000000], 'cids': [2]}), 'complete']]
        config = {'robot_uid_start': 17000000, 'robot_uid_end': 17000999}
        self.assertEqual(allocations(before, after, config, 1), ({17000000}, {2}, {'batch'}))
        for payload, state in (({'uids': [17000000], 'cids': [1]}, 'complete'),
                               ({'uids': [17000000], 'cids': [2]}, 'running'),
                               ({'uids': [17000000, 17000000], 'cids': [2, 3]}, 'complete')):
            table['rows'] = [['batch', json.dumps(payload), state]]
            with self.assertRaises(ValueError):
                allocations(before, after, config, len(payload['uids']))

    def test_resource_blobs_require_complete_exact_payloads(self):
        raw = b'actual resource'
        good = struct.pack('<I', len(raw)) + zlib.compress(raw)
        self.assertEqual(blob_payload(good), raw)
        for invalid in (b'', good[:-2], good + b'extra', struct.pack('<I', 2) + good[4:]):
            with self.assertRaises(ValueError):
                blob_payload(invalid)

    def test_equipment_catalog_distinguishes_level_locked_slots_and_eligible_items(self):
        config = {'equip_slots': [1, 11], 'equip_rarity_min': 1, 'equip_rarity_max': 5}
        weapon = {'id': 100, 'item_type': 1, 'level': 50, 'rarity': 2, 'use_job': [2], 'required_skill': 4}
        late_item = {'id': 200, 'item_type': 11, 'level': 60, 'rarity': 3, 'use_job': [100]}
        catalog = [weapon, late_item, {**weapon, 'id': 101, 'client_incompatible': True},
                   {**weapon, 'id': 102, 'character_item_check': True}, {**weapon, 'id': 103, 'expire': True}]
        self.assertEqual(eligible_equipment_by_slot(catalog, config, 50, 2, b'\x04\x01'), {1: {100}, 11: set()})
        self.assertEqual(eligible_equipment_by_slot(catalog, config, 60, 2, b'\x04\x00'), {1: set(), 11: {200}})
        self.assertEqual(eligible_equipment_by_slot(catalog, config, 60, 1, b'\x04\x01'), {1: set(), 11: {200}})

    def test_periodic_telemetry_keeps_original_rows_and_allows_only_append(self):
        before = self.baseline()
        table = copy.deepcopy(before['tables']['d_taiwan.accounts'])
        table.update(columns=['id', 'value'], rows=[[1, 'old']], sha256='old')
        before['tables']['taiwan_cain_log.log_game_channel'] = table
        after = copy.deepcopy(before)
        current = after['tables']['taiwan_cain_log.log_game_channel']
        current.update(rows=[[1, 'old'], [2, 'new']], sha256='new', counter=11)
        self.assertTrue(restored(before, after))
        self.assertEqual(restoration_plan(before, after, set(), set(), set(), 17999999), [])
        current['rows'][0] = [1, 'modified']
        self.assertFalse(restored(before, after))
        with self.assertRaises(ValueError):
            restoration_plan(before, after, set(), set(), set(), 17999999)

    def test_channel_clock_does_not_hide_occupancy_or_other_identity_changes(self):
        before = {'columns': ['gc_no', 'gc_now', 'gc_up_time'],
                  'rows': [[3011, 0, {'datetime': '2026-12-03 10:00:00'}],
                           [3026, 0, {'datetime': '2026-12-03 10:00:00'}]]}
        after = copy.deepcopy(before)
        after['rows'][0][2] = {'datetime': '2026-12-03 10:01:00'}
        self.assertTrue(channel_clock_matches(before, after))
        after['rows'][0][1] = 2
        self.assertFalse(channel_clock_matches(before, after))
        after = copy.deepcopy(before)
        after['rows'][1][2] = {'datetime': '2026-12-03 10:01:00'}
        self.assertFalse(channel_clock_matches(before, after))


if __name__ == '__main__':
    unittest.main()
