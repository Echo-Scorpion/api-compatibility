import unittest
from unittest.mock import patch
from tests.test_rollout import example


class EvidenceTools(unittest.TestCase):
    def test_declared_missing_diff_stays_missing(self):
        from api_review.evidence import structural_diff

        e = structural_diff(example(5), binary="definitely-missing-oasdiff")
        self.assertEqual(e["status"], "unavailable")
        self.assertNotIn("changes", e)

    def test_external_ref_in_unselected_operation_never_reaches_tool(self):
        from api_review.evidence import structural_diff, http_checks

        p = example(5)
        p.proposed["paths"]["/preview"]["post"]["responses"]["200"]["$ref"] = (
            "https://example.invalid/never"
        )
        with patch("subprocess.run", side_effect=AssertionError("must stay offline")):
            for func in (structural_diff, http_checks):
                result = func(p)
                self.assertEqual(result["status"], "unsupported")
                self.assertIn("$ref", result["reason"])

    def test_sdk_absence_does_not_look_like_success(self):
        from api_review.evidence import sdk_checks

        results = sdk_checks([example(1), example(5)], node="this-node-does-not-exist")
        self.assertEqual([r["status"] for r in results], ["unavailable", "unavailable"])
