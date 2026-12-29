from copy import deepcopy
import unittest

from api_review import review, PacketError
from api_review.replay import SEEDS, check_replay, stock
from tests.test_rollout import example
from tools.challenge import boundary_packets


class Acceptance(unittest.TestCase):
    def test_same_answer_on_a_different_packet_cannot_qualify(self):
        from tools.qualification import _qualify_group

        packet = example(1)
        replacement = deepcopy(packet)
        replacement.sample["request"]["part"] = "0008"
        substituted = review(replacement)
        expected = review(packet)["decision"]
        self.assertEqual(substituted["decision"], expected)
        with self.assertRaisesRegex(PacketError, "challenge input changed"):
            _qualify_group({"case": substituted}, {"case": expected}, {"case": packet})

    def test_qualifier_catches_invented_and_missing_sdk_breaks(self):
        from tools.qualification import compare_clients

        r = review(example(5))
        failures = compare_clients({"05-strict-old-client": r})
        self.assertEqual(len(failures["missing"]), 1)
        self.assertEqual(failures["false_confirmed"], [])
        f = dict(
            side="previous", profile="strict", boundary="response", problem="rejected", path="/zone"
        )
        r["runtime"].append(f)
        self.assertEqual(compare_clients({"05-strict-old-client": r})["missing"], [])
        self.assertEqual(len(compare_clients({"12-zone-absent": r})["false_confirmed"]), 1)

    def test_larger_request_does_not_hide_response_change(self):
        packets = boundary_packets()
        r = review(packets["preview-one-pack-paused"])
        self.assertEqual(r["decision"]["affected"], ["client_response"])
        self.assertTrue(r["decision"]["checks"]["new_request"])
        control = review(packets["preview-one-pack-review"])
        self.assertEqual(control["decision"]["status"], "compatible_example")

    def test_replay_summary_cannot_override_observations(self):
        from tests.test_stock_report import clean_case

        fixture = stock()
        case = clean_case(fixture)
        forged = {
            "status": "passed",
            "versions": dict.fromkeys(("node", "playwright", "browser", "react"), "test"),
            "runs": {name: deepcopy(case) for name in ["json", *SEEDS]},
        }
        self.assertEqual(check_replay(forged, fixture, ["json"])["status"], "failed")
        del forged["runs"]["json"]["frames"]
        with self.assertRaisesRegex(PacketError, "Incomplete"):
            check_replay(forged, fixture, ["json"])
