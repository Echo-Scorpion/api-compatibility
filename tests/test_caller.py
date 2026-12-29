from pathlib import Path
import shutil
import subprocess
import unittest

from api_review.codec import encode, loads
from callers.local import preview_policy
from tests.test_rollout import example


class ExtensionExamples(unittest.TestCase):
    def test_zero_policy_only_targets_preview(self):
        self.assertIn("zero-pack", preview_policy(example(10)))
        self.assertIsNone(preview_policy(example(7)))
        self.assertIsNone(preview_policy(example(2)))

    @unittest.skipUnless(shutil.which("node"), "The optional independent Node reader is missing")
    def test_numeric_zero_two_place_decimal_and_extra_precision(self):
        path = Path(__file__).parents[1] / "callers" / "decimal.mjs"
        for side, quantity, expect in (
            ("previous", "0.00", "accepted"),
            ("previous", 0, "TypeError"),
            ("proposed", 0, "accepted"),
            ("proposed", "0.005", "RangeError"),
            ("previous", "12.5", "RangeError"),
        ):
            with self.subTest(side=side, quantity=quantity):
                v = encode({"side": side, "body": encode({"on_hand": quantity, "held": 0})})
                result = subprocess.run(
                    ["node", str(path)],
                    input=v.encode(),
                    capture_output=True,
                    timeout=30,
                    check=True,
                )
                obs = loads(result.stdout)
                value = obs["issues"][0]["code"] if obs["outcome"] == "rejected" else obs["outcome"]
                self.assertEqual(value, expect)
