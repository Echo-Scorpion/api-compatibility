import unittest


class Replay(unittest.TestCase):
    def test_frame_precedes_later_commit(self):
        from api_review.replay import stock, compare_trace
        from copy import deepcopy

        fixture = stock()
        trace = dict(
            decoded=fixture["inputs"],
            commits=deepcopy(fixture["commits"]),
            frames=deepcopy(fixture["commits"]),
            restored=fixture["inputs"]["current"],
        )
        trace["frames"][4][2] = "wrong"
        trace["commits"][7][2] = "wrong later"
        diff = compare_trace(fixture, trace)
        self.assertEqual((diff["stage"], diff["step"]), ("frames", 4))

    def test_wrong_item_in_current_generation_is_incompatible(self):
        from api_review.replay import stock

        self.assertIn(["A7 wrong item", "A", "incompatible", "", ""], stock()["commits"])

    def test_trace_requires_first_commit_even_when_final_is_correct(self):
        from api_review.replay import stock, compare_trace
        from copy import deepcopy

        fixture = stock()
        rows = fixture["commits"]
        control = dict(
            decoded=fixture["inputs"],
            commits=rows,
            frames=rows,
            restored=fixture["inputs"]["current"],
        )
        self.assertIsNone(compare_trace(fixture, control))
        late = deepcopy(control)
        late["commits"][4][2:] = ["current", "9007199254740992", "294"]
        self.assertEqual(compare_trace(fixture, late)["stage"], "commits")
        self.assertEqual(compare_trace(fixture, late)["step"], 4)
        late["decoded"]["current"]["revision"] = "9007199254740992"
        self.assertEqual(compare_trace(fixture, late)["stage"], "decoded")

    def test_recovery_requires_revision_and_values(self):
        from api_review.replay import stock, compare_trace

        fixture = stock()
        mixed = {**fixture["inputs"]["current"], "on_hand": "316.00"}
        trace = dict(
            decoded=fixture["inputs"],
            commits=fixture["commits"],
            frames=fixture["commits"],
            restored=mixed,
        )
        self.assertEqual(compare_trace(fixture, trace)["stage"], "restored")
        del trace["frames"]
        self.assertEqual(compare_trace(fixture, trace)["problem"], "missing")
