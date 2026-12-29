import unittest
from tools.holdout import assess_holdout


class FrozenLabels(unittest.TestCase):
    def test_both_directions_of_each_control_and_mutation(self):
        rows = assess_holdout()
        self.assertEqual(len(rows), 24)
        self.assertEqual([row for row in rows if not row["matched"]], [])
        self.assertEqual(
            {row["case"] for row in rows if row["result"] in ("server_request", "client_response")},
            {"H01-1-forward", "H03-1-forward", "H04-1-reverse"},
        )
