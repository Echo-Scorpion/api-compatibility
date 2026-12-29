"""A malformed observation cannot turn a provider gap into a client failure."""

import unittest
from copy import deepcopy
from tempfile import TemporaryDirectory
from pathlib import Path

from api_review import review, observe_client
from api_review.evidence import bundle
from api_review.reports import connect
from api_review.views import markdown
from api_review.workflow import write_review, verify_review
from tests.test_integrity import sdk, rejected
from tests.test_rollout import example


def generated(p):
    data = sdk(p)
    data.update(
        tool="@hey-api/openapi-ts",
        adapter="a" * 64,
        versions={name: "1" for name in ("node", "@hey-api/openapi-ts", "typescript", "zod")},
        typeChecks={
            side: {"outcome": "compiled", "diagnostics": []} for side in ("previous", "proposed")
        },
    )
    for row in data["observations"]:
        if row["profile"] == "validated":
            row["direct"] = {"outcome": "accepted", "body": row["response"]["body"]}
    data["observations"][2]["response"] = rejected()
    return data


class Provenance(unittest.TestCase):
    def test_incomplete_generator_capture_is_a_gap(self):
        p = example(5)
        original = generated(p)
        self.assertEqual(len(review(p, evidence=bundle(p, sdk=original))["runtime"]), 1)
        for label in (
            "adapter",
            "version",
            "types",
            "missing side",
            "contradiction",
            "diagnostic",
            "parser",
            "direct",
        ):
            with self.subTest(label):
                data = deepcopy(original)
                if label == "adapter":
                    data.pop("adapter")
                if label == "version":
                    data["versions"].pop("zod")
                if label == "types":
                    data["typeChecks"] = []
                if label == "missing side":
                    data["typeChecks"].pop("previous")
                if label == "contradiction":
                    data["typeChecks"]["previous"]["outcome"] = "diagnostic"
                if label == "diagnostic":
                    data["typeChecks"]["previous"] = {"outcome": "diagnostic", "diagnostics": [{}]}
                if label == "parser":
                    data["observations"][1].pop("direct")
                if label == "direct":
                    data["observations"][1]["direct"] = {"outcome": "accepted", "body": "{"}
                r = review(p, evidence=bundle(p, sdk=data))
                self.assertTrue(any("sdk" in g for g in r["gaps"]))
                self.assertFalse(r["complete"])
                self.assertIn("Missing evidence", markdown({"case": r}))

    def test_non_text_warning_identifier_never_links(self):
        p = example(5)
        change = {
            "id": "response-optional-property-added",
            "text": "zone added",
            "fingerprint": [],
            "level": 3,
        }
        r = review(p, evidence=bundle(p, diff={"status": "observed", "changes": [change]}))
        self.assertEqual(connect({"case": r})["case"]["warnings"], [])
        self.assertFalse(r["complete"])

    def test_stale_custom_observation_is_still_readable_after_sealing(self):
        p = example(5)
        ev = None
        for name in ("z-client", "a-client"):
            ev = observe_client(
                p,
                lambda side, packet: sdk(packet)["observations"][0],
                name=name,
                versions={"previous": "1", "proposed": "2"},
                evidence=ev,
            )
        ev["clients"]["z-client"]["input"] = "0" * 64
        report = review(p, evidence=ev)
        self.assertTrue(any("z-client" in g for g in report["gaps"]))
        with TemporaryDirectory() as d:
            dest = Path(d) / "out"
            write_review({"fiction": p}, {"fiction": report}, dest)
            self.assertEqual(verify_review(dest)["complete"], 0)

    def test_replay_canonicalizes_non_alphabetical_oneof_instance(self):
        from api_review.codec import loads, encode

        p = example(6)
        p.sample["response"] = dict(reversed(p.sample["response"].items()))
        r = review(p)
        canonical = deepcopy(p)
        canonical.sample["response"] = loads(encode(p.sample["response"]))
        self.assertEqual(r["wire"], review(canonical)["wire"])
