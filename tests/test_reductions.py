import unittest
from copy import deepcopy

from api_review import review
from api_review.evidence import bundle
from api_review.reports import connect
from tests.test_integrity import sdk, rejected
from tests.test_rollout import example


def witness(packet, *, fail=False, change=None):
    capture = sdk(packet)
    index = 2
    if fail:
        capture["observations"][index]["response"] = rejected()
    if change:
        change(capture)
    return review(packet, evidence=bundle(packet, sdk=capture))


class RuntimeReductions(unittest.TestCase):
    def test_minimality_needs_an_executed_neighbor(self):
        failed = witness(example(5), fail=True)
        self.assertEqual(failed["reproductions"][0]["status"], "needs_replay")
        reports = connect({"strict": failed, "absent": witness(example(12))})
        evidence = reports["strict"]["reproductions"][0]
        self.assertEqual(evidence["status"], "single_deletions_exhausted")
        self.assertEqual(evidence["controls"], ["absent"])
        self.assertEqual(evidence["checked"], 3)
        self.assertEqual(len(evidence["candidate_inputs"]), 1)
        self.assertEqual(
            connect({"strict": failed})["strict"]["reproductions"][0]["status"], "needs_replay"
        )

    def test_version_source_or_unrelated_request_cannot_prove_a_control(self):
        for bad in ("source", "version", "request", "dropped", "altered", "isolated"):
            with self.subTest(bad):
                p = example(12)
                if bad == "request":
                    p.sample["request"]["part"] = "other"

                def change(data):
                    o = data["observations"][2]
                    if bad == "version":
                        data["versions"]["node"] = "different"
                    if bad == "source":
                        o["sourceHash"] = "f" * 64
                    if bad == "dropped":
                        data["observations"].pop(2)
                    if bad == "altered":
                        o["response"]["body"] = "{}"
                    if bad == "isolated":
                        o["request"] = {k: v for k, v in rejected().items() if k != "isolated"}
                        o["response"]["isolated"] = True

                replies = connect(
                    {"large": witness(example(5), fail=True), "small": witness(p, change=change)}
                )
                check = replies["large"]["reproductions"][0]
                self.assertFalse(check["controls"])
                self.assertEqual(check["status"], "needs_replay")

    def test_recognize_smaller_failure_without_claiming_minimality(self):
        large = example(5)
        # The producer allows either optional key. Only zone triggers this consumer.
        large.proposed["paths"]["/lookup"]["post"]["responses"]["200"]["content"][
            "application/json"
        ]["schema"]["properties"]["note"] = {"type": "string"}
        small = deepcopy(large)
        large.sample["response"]["note"] = "optional"
        entries = connect({"big": witness(large, fail=True), "smaller": witness(small, fail=True)})
        proof = entries["big"]["reproductions"][0]
        self.assertEqual(proof["status"], "smaller_failure")
        self.assertEqual(proof["smaller"], ["smaller"])
        self.assertFalse(proof["controls"])

    def test_no_removals_accepted_by_the_producer(self):
        p = example(5)
        p.proposed["paths"]["/lookup"]["post"]["responses"]["200"]["content"]["application/json"][
            "schema"
        ]["required"].append("zone")
        row = witness(p, fail=True)["reproductions"][0]
        self.assertFalse(row["candidate_inputs"])
        self.assertEqual(row["status"], "single_deletions_exhausted")
