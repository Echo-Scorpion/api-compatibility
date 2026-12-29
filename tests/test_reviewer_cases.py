"""Fixes and controls for the independent downstream reading of the first reports."""

from copy import deepcopy
import unittest

from api_review import review
from api_review.views import markdown
from tests.test_rollout import example
from tools.challenge import boundary_packets
from tools.holdout import valid_packets


class DownstreamReview(unittest.TestCase):
    def test_overlap_and_absent_variant_have_distinct_migrations(self):
        overlap = review(valid_packets()["H04-1-reverse"])
        self.assertEqual(overlap["wire"][0]["path"], "/held")
        self.assertIn("2 alternatives", overlap["wire"][0]["reason"])
        self.assertIn("disjoint", overlap["rollout"]["forward"])
        self.assertIn("original value", overlap["rollout"]["forward"])
        self.assertNotIn("new variant", overlap["rollout"]["forward"])
        self.assertIn("variant", review(example(6))["rollout"]["forward"])

    def test_reducer_cannot_change_the_cause_of_a_oneof_failure(self):
        p = example(5)
        # With zone both alternatives match. Removing it matches neither.
        node = p.previous["paths"]["/lookup"]["post"]["responses"]["200"]["content"][
            "application/json"
        ]
        node["schema"] = {
            "oneOf": [
                {"type": "object", "required": ["zone"]},
                {"type": "object", "required": ["zone", "held"]},
            ]
        }
        f = review(p)["wire"][0]
        self.assertIn("zone", f["witness"])
        self.assertIn("disjoint", f["migration"])

    def test_summary_separates_forward_and_reverse_and_names_both_commands(self):
        text = markdown({"lot": review(example(14))})
        line = next(x for x in text.splitlines() if "cases/001/report.json" in x)
        self.assertIn("invalid_example", line)
        self.assertIn("server_request", line)
        self.assertIn("Reverse", text)
        self.assertIn("Contract checks", text)
        self.assertIn("api-review verify .", text)
        self.assertIn("single packet", text)

    def test_migration_controls_prove_precise_claims(self):
        cases = boundary_packets()
        before = example(14)
        without = deepcopy(before)
        del without.sample["request"]["lot"]
        self.assertEqual(cases["lookup-lot-disabled"], without)
        self.assertFalse(review(without)["rollback"])
        self.assertTrue(review(before)["rollback"])
        same = review(cases["held-string-on-v1"])
        self.assertEqual(same["decision"]["affected"], ["client_response"])
        versioned = cases["held-string-v2"]
        self.assertEqual(versioned.sample["response"]["held"], "9007199254740993")
        self.assertTrue(all(review(versioned)["decision"]["checks"].values()))
        self.assertEqual({op.path for op in versioned.versions()}, {"/v2/lookup"})
        for value in (0, 1):
            fixed = cases[f"disjoint-held-{value}"]
            self.assertEqual(fixed.sample["response"]["held"], value)
            self.assertTrue(all(review(fixed)["decision"]["checks"].values()))
