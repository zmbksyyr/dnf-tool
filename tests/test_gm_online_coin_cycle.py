from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from gm_online_coin_cycle import cycle_matches


def observed_cycle():
    before = {"21": {"coin": 5, "money": 0, "inventory_sha256": "a" * 64},
              "16": {"coin": 5, "money": 1000000, "inventory_sha256": "b" * 64}}
    changed = deepcopy(before)
    changed["21"]["coin"] = 7
    command = {"m_id": 15, "charac_no": 21, "operation": "set_coin", "state": "done", "note": "saved",
               "ui_log": ["设置复活币 完成"]}
    return {"uid": 15, "target_cid": 21, "other_cid": 16, "queue_clear": True, "before": before, "wrong_after": deepcopy(before),
            "changed": changed, "after": deepcopy(before), "commands": {
                "wrong_active": dict(command, token="rejection", charac_no=16, amount=7, state="rejected",
                    note="wrong_active_character", before_value=None, after_value=None, ui_log=["未执行（wrong_active_character）"]),
                "change": dict(command, token="change", amount=7, before_value=5, after_value=7),
                "restore": dict(command, token="restore", amount=5, before_value=7, after_value=5)}}


class OnlineCycleTests(unittest.TestCase):
    def test_unknown_wrong_identity_or_incomplete_receipts_never_pass(self):
        baseline = observed_cycle()
        self.assertTrue(cycle_matches(baseline))
        for label in baseline["commands"]:
            for key, value in (("m_id", 99), ("charac_no", 99), ("operation", "inspect"),
                               ("state", "unknown"), ("note", "unconfirmed"), ("token", ""), ("ui_log", [])):
                with self.subTest(label=label, key=key):
                    facts = deepcopy(baseline)
                    facts["commands"][label][key] = value
                    self.assertFalse(cycle_matches(facts))
        facts = deepcopy(baseline)
        facts["commands"]["restore"]["token"] = facts["commands"]["change"]["token"]
        self.assertFalse(cycle_matches(facts))
        facts["commands"].pop("restore")
        self.assertFalse(cycle_matches(facts))
        facts = deepcopy(baseline)
        facts["queue_clear"] = False
        self.assertFalse(cycle_matches(facts))

    def test_changed_non_target_assets_and_unrestored_or_missing_inventory_cannot_pass(self):
        baseline = observed_cycle()
        for stage in ("wrong_after", "changed", "after"):
            for cid, key in (("16", "coin"), ("16", "money"), ("21", "money"), ("21", "inventory_sha256")):
                facts = deepcopy(baseline)
                facts[stage][cid][key] = "unexpected"
                self.assertFalse(cycle_matches(facts))
        facts = deepcopy(baseline)
        for stage in ("before", "wrong_after", "changed", "after"):
            facts[stage]["21"].pop("inventory_sha256")
        self.assertFalse(cycle_matches(facts))
        facts = deepcopy(baseline)
        facts["commands"]["restore"]["after_value"] = 7
        self.assertFalse(cycle_matches(facts))


if __name__ == "__main__":
    unittest.main()
