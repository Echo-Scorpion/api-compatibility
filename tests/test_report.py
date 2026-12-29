import unittest
from tests.test_rollout import example


class ReportBoundary(unittest.TestCase):
    def test_witness_still_proves_only_the_failing_direction(self):
        from api_review import review

        p = example(5)
        r = review(p)
        self.assertEqual(r["decision"]["status"], "breaking_example")
        (finding,) = r["wire"]
        self.assertEqual(finding["direction"], "client_response")
        self.assertEqual(finding["path"], "/zone")
        self.assertEqual(finding["rule"], "additionalProperties")
        self.assertEqual(finding["witness"], p.sample["response"])
        self.assertEqual(finding["control"], {"on_hand": "0.00", "held": 0})
        self.assertEqual(r["evidence"]["sdk"]["status"], "unavailable")
        self.assertFalse(r["complete"])
        self.assertIn("zone", finding["migration"])

    def test_reduce_request_without_losing_defect(self):
        from api_review import review

        p = example(1)
        schema = p.previous["paths"]["/lookup"]["post"]["requestBody"]["content"][
            "application/json"
        ]["schema"]
        schema["properties"]["optional"] = {"type": "string"}
        p.sample["request"]["optional"] = "X"
        notes = review(p)["wire"]
        bin_error = next(n for n in notes if n["path"] == "/bin")
        self.assertEqual(bin_error["witness"], {"part": "0007"})
        self.assertEqual(bin_error["control"], {"part": "0007", "bin": None})
        self.assertEqual(bin_error["direction"], "server_request")
        self.assertIn("optional", p.sample["request"])

    def test_only_eligible_consumers_count(self):
        from api_review import review

        for case in (8, 9):
            r = review(example(case))
            self.assertEqual(r["action"], "repair")
            self.assertEqual(r["wire"], [])
            self.assertTrue(r["invalid"])
        r = review(example(10))
        self.assertEqual(r["action"], "review")
        self.assertTrue(r["policy"])

    def test_mixed_rollout_and_raw_compatibility_do_not_collapse(self):
        from api_review import review

        r = review(example(12))
        self.assertFalse(r["complete"])
        self.assertEqual(r["action"], "review")
        self.assertEqual(r["decision"]["status"], "compatible_example")
        self.assertEqual(len(r["deployments"]), 4)

    def test_reject_evidence_for_another_input(self):
        from api_review import review
        from api_review.evidence import bundle

        ev = bundle(example(5), sdk={"status": "observed", "observations": []})
        q = example(12)
        report = review(q, evidence=ev)
        self.assertEqual(report["evidence"]["sdk"]["status"], "stale")
        self.assertEqual(report["action"], "review")

    def test_custom_policy_can_escalate_but_cannot_change_the_packet(self):
        from api_review import review

        def owner_rule(packet):
            return "Inventory owner must establish precision."

        r = review(example(13), policies=[owner_rule])
        self.assertEqual(r["decision"]["status"], "compatible_example")
        self.assertIn("precision", r["policy"][0])

    def test_advisory_changes_are_not_confirmed_runtime_failures(self):
        from api_review import review
        from api_review.evidence import bundle

        p = example(11)
        ev = bundle(
            p,
            diff={
                "status": "observed",
                "changes": [
                    {
                        "id": "request-property-became-required",
                        "text": "bin required",
                        "level": 3,
                        "operationId": "lookupStock",
                    }
                ],
            },
        )
        r = review(p, evidence=ev)
        self.assertEqual(r["decision"]["status"], "compatible_example")
        self.assertFalse(r["runtime"])
        self.assertIn("witness", r["warnings"][0]["next"])
