from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from robot_scheduler_cycle import target_matches, store_transition_uids, track_store_transitions


class SchedulerObservationTests(unittest.TestCase):
    def test_web_count_alone_cannot_prove_confirmed_online_or_drained_actors(self):
        sample = {"auto": {"enabled": True, "target_online": 2, "running": 2, "connecting": 0,
                           "actors": 2, "leased": 2, "recycling": 0},
                  "status": {"running": 2, "robots": [{"uid": 1, "online": True}, {"uid": 2, "online": True}]},
                  "database_online": [1, 2], "player_uid": 3, "player_offline": True,
                  "roster_unchanged": True, "rendered": {"online": "2 / 2", "rows": 2, "loaded": 2}}
        self.assertTrue(target_matches(sample, 2, 2, True))
        for key, value in (("database_online", [1]), ("database_online", [1, 4]),
                           ("player_offline", False), ("roster_unchanged", False), ("player_uid", 1)):
            bad = deepcopy(sample)
            bad[key] = value
            self.assertFalse(target_matches(bad, 2, 2, True))
        for key in ("actors", "leased", "recycling", "connecting"):
            bad = deepcopy(sample)
            del bad["auto"][key]
            self.assertFalse(target_matches(bad, 2, 2, True))
        drained = deepcopy(sample)
        drained["auto"].update(enabled=False, running=0, actors=0, leased=0)
        drained["status"] = {"running": 0, "robots": [{"uid": 1, "online": False}, {"uid": 2, "online": False}]}
        drained["database_online"] = []
        drained["rendered"]["online"] = "0 / 2"
        self.assertTrue(target_matches(drained, 0, 2, False))
        drained["auto"]["leased"] = 1
        self.assertFalse(target_matches(drained, 0, 2, False))

    def test_only_explicit_store_preparation_accounts_for_a_temporary_offline_actor(self):
        sample = {"auto": {"enabled": True, "target_online": 2, "running": 1, "connecting": 0,
                           "actors": 2, "leased": 2, "recycling": 0},
                  "status": {"running": 1, "robots": [
                      {"uid": 1, "online": True, "actor_attached": True},
                      {"uid": 2, "online": False, "actor_attached": True, "actor_state": "busy",
                       "robot_state": {"desired_state": "store", "phase": "executing"}}]},
                  "database_online": [1], "player_uid": 3, "player_offline": True,
                  "roster_unchanged": True, "rendered": {"online": "1 / 2", "rows": 2, "loaded": 2}}
        self.assertEqual(store_transition_uids(sample, 2), {2})
        for key, value in (("desired_state", "online"), ("phase", "failed")):
            bad = deepcopy(sample)
            bad["status"]["robots"][1]["robot_state"][key] = value
            self.assertIsNone(store_transition_uids(bad, 2))
        bad = deepcopy(sample)
        bad["database_online"] = [1, 2]
        self.assertEqual(store_transition_uids(bad, 2), {2})
        bad["database_online"] = [2]
        self.assertIsNone(store_transition_uids(bad, 2))

    def test_recovery_observed_after_the_deadline_cannot_erase_an_expired_gap(self):
        gaps, recovered = {}, []
        track_store_transitions(gaps, {2}, recovered, 10, 30)
        track_store_transitions(gaps, set(), recovered, 20, 30)
        self.assertEqual(recovered, [{"uid": 2, "seconds": 10}])
        for pending in ({2}, set()):
            with self.subTest(pending=pending), self.assertRaises(RuntimeError):
                track_store_transitions({2: 10}, pending, [], 41, 30)


if __name__ == "__main__":
    unittest.main()
