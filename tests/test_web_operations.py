from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from robot_web_session import operation_result, operation_success


class WebOperationTests(unittest.TestCase):
    def test_completed_job_with_failed_targets_is_not_success(self):
        self.assertFalse(operation_success({"state": "done", "summary": "requested=43 accepted=42 confirmed=42 failed=1"}, 43))
        self.assertFalse(operation_success({"state": "done", "summary": "requested=1 accepted=1 confirmed=0 failed=0"}, 1))
        self.assertFalse(operation_success({"state": "done", "summary": "failed=0"}, 1))
        self.assertTrue(operation_success({"state": "done", "summary": "requested=1 accepted=1 confirmed=1 failed=0"}, 1))

    def test_old_or_different_operation_cannot_prove_new_request(self):
        operations = [{"id": 4, "type": "robotsLogoutAsync"}, {"id": 3, "type": "robotsOnlineAsync"}]
        self.assertEqual(operation_result(operations, "robotsOnlineAsync", 3), {})
        self.assertEqual(operation_result(operations, "robotsLogoutAsync", 3), operations[0])


if __name__ == "__main__":
    unittest.main()
