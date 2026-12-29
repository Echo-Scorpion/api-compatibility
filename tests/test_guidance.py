import unittest
from api_review import PacketError, review, assess
from api_review.evidence import bundle
from tests.test_rollout import example


class Guidance(unittest.TestCase):
    def test_deprecation_is_retirement_work_and_not_a_wire_failure(self):
        p = example(15)
        r = review(p)
        self.assertTrue(r["versions"]["proposed"]["deprecated"])
        self.assertEqual(r["decision"]["status"], "compatible_example")
        self.assertIn("retire", " ".join(r["policy"]).lower())
        self.assertEqual(r["action"], "review")
        p.proposed["paths"]["/lookup"]["post"]["deprecated"] = "no"
        with self.assertRaisesRegex(PacketError, "deprecated"):
            assess(**p.as_dict())

    def test_previous_server_will_not_take_lot(self):
        r = review(example(14))
        self.assertEqual(r["decision"]["status"], "invalid_example")
        self.assertEqual(r["rollback"][0]["direction"], "server_request")
        self.assertEqual(r["rollback"][0]["path"], "/lot")
        self.assertIn("lot", r["rollout"]["rollback"])
        self.assertEqual(r["runtime"], [])

    def test_partial_observations_are_not_a_full_review(self):
        p = example(7)
        incomplete = bundle(
            p,
            sdk={"status": "observed"},
            diff={"status": "observed", "changes": []},
            http={"status": "observed", "checks": assess(**p.as_dict())["checks"]},
        )
        r = review(p, evidence=incomplete)
        self.assertFalse(r["complete"])
        self.assertTrue(any("identity" in m or "identit" in m for m in r["gaps"]))

    def test_prioritize_safety_of_first_deployment(self):
        self.assertIn("senders", review(example(1))["rollout"]["forward"])
        self.assertIn("/zone", review(example(5))["rollout"]["forward"])
        self.assertIn("both", review(example(6))["rollout"]["forward"].lower())

    def test_warnings_can_link_adjacent_packets_without_merging_verdicts(self):
        from api_review.reports import connect

        entries = {}
        for n in (5, 11, 12):
            p = example(n)
            signal = {"id": "response-optional-property-added", "text": "extra field", "level": 3}
            entries[str(n)] = review(
                p, evidence=bundle(p, diff={"status": "observed", "changes": [signal]})
            )
        connect(entries)
        self.assertEqual(entries["12"]["warnings"][0]["related"], ["5"])
        self.assertEqual(entries["11"]["warnings"][0]["related"], [])
        self.assertEqual(entries["12"]["wire"], [])
