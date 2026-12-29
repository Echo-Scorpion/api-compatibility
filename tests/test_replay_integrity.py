"""The intended planted fault must be the first wrong observation."""

import unittest
from copy import deepcopy

from api_review import PacketError
from api_review.replay import check_replay, stock
from tests.test_stock_report import rehearsal


class ReplayIntegrity(unittest.TestCase):
    def test_same_step_different_error_cannot_receive_credit(self):
        r = rehearsal()
        for seed in ("round-revision", "wrong-item"):
            with self.subTest(seed=seed):
                r["runs"][seed] = deepcopy(r["runs"]["json"])
                if seed == "round-revision":
                    r["runs"][seed]["decoded"]["current"]["held"] = 23
                else:
                    r["runs"][seed]["commits"][13] = ["A7 wrong item", "A", "error", "", ""]
                checked = check_replay(r, stock(), r["controls"])
                self.assertIn(seed, checked["unexpected"])
                self.assertFalse(checked["runs"][seed]["matched"])

    def test_versions_are_required_for_an_execution_claim(self):
        r = rehearsal()
        r.pop("versions", None)
        with self.assertRaisesRegex(PacketError, "versions"):
            check_replay(r, stock(), r["controls"])
        r["versions"] = {"browser": "1", "react": "1", "node": "1", "playwright": "  "}
        with self.assertRaisesRegex(PacketError, "versions"):
            check_replay(r, stock(), r["controls"])

    def test_correct_reopened_result_cannot_hide_stale_commit_or_frame(self):
        for stage, step in (("restart_commits", 0), ("restart_commits", 1), ("restart_frames", 1)):
            r = rehearsal()
            clean = r["runs"]["json"]
            self.assertEqual(clean["reopened"][-1], "301")
            self.assertEqual(clean["restart_commits"][0][2:], ["revoked", "", ""])
            clean[stage][step][3:] = ["9007199254740992", "294"]
            check = check_replay(r, stock(), r["controls"])
            self.assertEqual(check["unexpected"], ["json"])
            diff = check["runs"]["json"]["first_difference"]
            self.assertEqual((diff["stage"], diff["step"]), (stage, step))

    def test_recovery_captures_are_required_even_on_a_seeded_run(self):
        for name in ("restart_commits", "restart_frames"):
            r = rehearsal()
            r["runs"]["wrong-held"].pop(name, None)
            with self.assertRaisesRegex(PacketError, "Incomplete"):
                check_replay(r, stock(), r["controls"])
