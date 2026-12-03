import io
from pathlib import Path
import sys
import unittest
import warnings
import zipfile
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from robot_web_session import key_archive_matches, market_services_match, operation_outcome, operation_result, operation_success, party_debug_cycle_matches, unconfirmed_operation
from gm_data_fixture import fingerprint
from robot_login_fixture import restore_guard, stale_login


class WebOperationTests(unittest.TestCase):
    def test_unconfirmed_negative_check_rejects_false_done_wrong_counts_and_missing_terminal(self):
        observed = {'type': 'robotsOnlineAsync', 'state': 'failed', 'finished_at': '2026-12-03T12:00:00Z',
                    'summary': 'requested=1 accepted=1 confirmed=0 failed=0', 'error': '1/1 robot actions not confirmed'}
        self.assertTrue(unconfirmed_operation(observed, 1))
        self.assertFalse(operation_success(observed, 1))
        for changes in ({'state':'done'}, {'state':'running'}, {'type':'robotsLogoutAsync'},
                        {'finished_at':''}, {'error':''}, {'error':'unrelated failure'},
                        {'summary':'requested=1 accepted=0 confirmed=0 failed=1'},
                        {'summary':'requested=1 accepted=1 confirmed=1 failed=0'},
                        {'summary':'requested=1 accepted=1 confirmed=0 failed=0 failed=0'}):
            with self.subTest(changes=changes):
                self.assertFalse(unconfirmed_operation(dict(observed, **changes), 1))
        self.assertFalse(unconfirmed_operation(observed, 2))
        self.assertFalse(unconfirmed_operation(observed, 0))

    def test_key_download_wrong_pair_extra_duplicate_or_missing_file_cannot_pass(self):
        expected = {'privatekey.pem': b'private sample', 'publickey.pem': b'public sample'}

        def archive(rows):
            stream = io.BytesIO()
            with warnings.catch_warnings():
                warnings.simplefilter('ignore', UserWarning)
                with zipfile.ZipFile(stream, 'w') as output:
                    for name, content in rows:
                        output.writestr(name, content)
            return stream.getvalue()

        self.assertTrue(key_archive_matches(archive(expected.items()), expected))
        for rows in ([('privatekey.pem', b'other'), ('publickey.pem', b'public sample')],
                     [('privatekey.pem', b'private sample')],
                     [*expected.items(), ('extra.txt', b'extra')],
                     [('privatekey.pem', b'private sample'), ('privatekey.pem', b'private sample')],
                     [('../privatekey.pem', b'private sample'), ('publickey.pem', b'public sample')]):
            self.assertFalse(key_archive_matches(archive(rows), expected))
        self.assertFalse(key_archive_matches(b'not a zip', expected))
        self.assertFalse(key_archive_matches(b'x' * 65537, expected))

    def test_party_debug_stale_or_incomplete_report_cannot_prove_new_cycle(self):
        before = {"state": "ready", "started_at": "old"}
        capturing = {"state": "capturing", "started_at": "new", "event_count": 0, "dropped": 0}
        after = {"state": "ready", "started_at": "new", "stopped_at": "stopped", "stop_reason": "USER",
                 "event_count": 0, "dropped": 0,
                 "report_lines": ["Party debug", "RESULT=NO_DATA  BREAK=NO_PARTY_EVENT_CAPTURED"]}
        report = "\n".join(after["report_lines"])
        self.assertTrue(party_debug_cycle_matches(before, capturing, after, report))
        for changed in ({"started_at": "old"}, {"state": "analyzing"}, {"stopped_at": ""},
                        {"stop_reason": "TIME_LIMIT"}, {"event_count": 1}, {"dropped": 1},
                        {"report_lines": []}, {"report_lines": [None]}):
            with self.subTest(changed=changed):
                self.assertFalse(party_debug_cycle_matches(before, capturing, {**after, **changed}, report))
        self.assertFalse(party_debug_cycle_matches(before, capturing, after, "Party debug"))
        self.assertFalse(party_debug_cycle_matches(before, capturing, {**after, "report_lines": [""]}, ""))
        self.assertFalse(party_debug_cycle_matches(before, capturing, {**after, "report_lines": ["OK"]}, "OK"))
        self.assertFalse(party_debug_cycle_matches({"state": "capturing"}, capturing, after, report))
        self.assertFalse(party_debug_cycle_matches(before, {**capturing, "started_at": "old"}, after, report))
        self.assertFalse(party_debug_cycle_matches(before, {**capturing, "dropped": 1}, after, report))

    def test_market_port_or_unrelated_process_cannot_prove_owned_service_ready(self):
        observed = {name: {"bin": "/owned/" + name, "pids": [pid], "listening": True}
                    for name, pid in (("auction", 21), ("point", 22))}
        services = {name: {"bin": row["bin"], "pid": row["pids"][0], "listening": True, "status": "ready"}
                    for name, row in observed.items()}
        self.assertTrue(market_services_match(services, observed))
        for changed in ({"pid": 0}, {"pid": 99}, {"bin": "./df_auction_r"},
                        {"status": "port_ready_process_missing"}, {"listening": False}):
            with self.subTest(changed=changed):
                self.assertFalse(market_services_match({**services, "auction": {**services["auction"], **changed}}, observed))
        self.assertFalse(market_services_match(services, {"auction": observed["auction"]}))
        self.assertFalse(market_services_match(services, {**observed, "point": {**observed["point"], "pids": [22, 23]}}))

    def test_completed_job_with_failed_targets_is_not_success(self):
        self.assertFalse(operation_success({"state": "done", "summary": "requested=43 accepted=42 confirmed=42 failed=1"}, 43))
        self.assertFalse(operation_success({"state": "done", "summary": "requested=1 accepted=1 confirmed=0 failed=0"}, 1))
        self.assertFalse(operation_success({"state": "done", "summary": "failed=0"}, 1))
        self.assertTrue(operation_success({"state": "done", "summary": "requested=1 accepted=1 confirmed=1 failed=0"}, 1))

    def test_old_or_different_operation_cannot_prove_new_request(self):
        operations = [{"id": 4, "type": "robotsLogoutAsync"}, {"id": 3, "type": "robotsOnlineAsync"}]
        self.assertEqual(operation_result(operations, "robotsOnlineAsync", 3), {})
        self.assertEqual(operation_result(operations, "robotsLogoutAsync", 3), operations[0])

    def test_mixed_result_requires_complete_counts_and_failed_terminal_state(self):
        mixed = {"state": "failed", "error": "one target was not confirmed",
                 "summary": "requested=2 accepted=1 confirmed=1 failed=1"}
        self.assertTrue(operation_outcome(mixed, 2, 1))
        for changed in ({"state": "done"}, {"state": "running"}, {"error": ""},
                        {"summary": "requested=2 accepted=1 confirmed=0 failed=1"},
                        {"summary": "requested=2 accepted=0 confirmed=0 failed=2"},
                        {"summary": "requested=2 accepted=1 failed=1"},
                        {"summary": mixed["summary"] + " failed=1"}):
            with self.subTest(changed=changed):
                self.assertFalse(operation_outcome({**mixed, **changed}, 2, 1))

    def test_stale_login_restore_rejects_unrelated_row_changes(self):
        record = {"status": "applied", "before": 0, "applied": 1,
                  "other_fields_sha256": fingerprint({"m_id": 17000001, "charac_no": 2})}
        restore_guard(record, {"m_id": 17000001, "charac_no": 2, "login_status": 1})
        for row in (None, {"m_id": 17000001, "charac_no": 3, "login_status": 1},
                    {"m_id": 17000001, "charac_no": 2, "login_status": 2}):
            with self.subTest(row=row), self.assertRaises(ValueError):
                restore_guard(record, row)

    def test_existing_receipt_is_not_applied_or_restored_implicitly(self):
        path = Mock()
        path.exists.return_value = True
        with patch("robot_login_fixture.change") as mutation:
            with self.assertRaises(ValueError):
                with stale_login(None, None, path, 17000001, {}):
                    self.fail("An existing receipt cannot start another fixture")
            mutation.assert_not_called()


if __name__ == "__main__":
    unittest.main()
