import unittest
from api_review import review, PacketError
from api_review.codec import encode
from tests.test_rollout import example


class Profiles(unittest.TestCase):
    @staticmethod
    def reader(side, packet):
        return {
            "sourceHash": "0" * 64,
            "request": {
                "outcome": "sent",
                "body": encode(packet.sample["request"]),
                "method": "POST",
                "path": "/lookup",
            },
            "response": {
                "outcome": "accepted",
                "isolated": False,
                "body": encode(packet.sample["response"]),
            }
            if side == "proposed"
            else {
                "outcome": "rejected",
                "isolated": False,
                "issues": [{"code": "scale", "path": ["on_hand"], "message": "Wrong scale"}],
            },
        }

    def test_third_party_observation_is_visible_even_without_builtin_software(self):
        from api_review import observe_client

        p = example(4)
        evidence = observe_client(
            p, self.reader, name="scale-reader", versions={"previous": "1", "proposed": "2"}
        )
        r = review(p, evidence=evidence)
        self.assertEqual(len(r["runtime"]), 1)
        f = r["runtime"][0]
        self.assertEqual(
            (f["side"], f["profile"], f["path"]), ("previous", "scale-reader", "/on_hand")
        )
        self.assertEqual(f["witness"], encode(p.sample["response"]))
        self.assertFalse(r["complete"])
        self.assertEqual(r["decision"]["affected"], ["client_response"])
        self.assertFalse(review(example(7), evidence=evidence)["runtime"])
        with self.assertRaises(PacketError):
            observe_client(
                p,
                self.reader,
                evidence=evidence,
                name="scale-reader",
                versions={"previous": "1", "proposed": "2"},
            )

    def test_failed_observer_is_a_gap_and_mutating_caller_cannot_change_sample(self):
        from api_review import observe_client

        def broken(side, p):
            p.sample["response"].clear()
            raise OSError("missing local tool")

        p = example(2)
        e = observe_client(p, broken, name="custom", versions={"previous": "1", "proposed": "2"})
        r = review(p, evidence=e)
        self.assertTrue(any("custom" in gap for gap in r["gaps"]))
        self.assertFalse(r["runtime"])
        self.assertEqual(r["decision"]["status"], "compatible_example")
        self.assertTrue(p.sample["response"])

    def test_extra_consumer_does_not_override_a_required_profile(self):
        from api_review import observe_client

        for name in ("plain", "strict", "validated", ""):
            with self.subTest(name), self.assertRaises(PacketError):
                observe_client(
                    example(5), self.reader, name=name, versions={"previous": "1", "proposed": "2"}
                )
