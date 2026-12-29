import hashlib
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from api_review import PacketError, review, deployment
from api_review.codec import encode, loads
from api_review.evidence import bundle
from api_review.reports import connect
from api_review.workflow import audit, verify_review
from tests.test_delivery import write_packets
from tests.test_rollout import example
from tools.challenge import boundary_packets


class ReviewLinks(unittest.TestCase):
    def test_warning_with_no_packet_break_in_that_direction(self):
        cases = boundary_packets()
        entries = {}
        for name in ("preview-one-pack-paused", "preview-one-pack-review"):
            p = cases[name]
            changes = [
                {"id": "request-property-min-increased", "level": 3, "text": "packs minimum"},
                {"id": "response-body-one-of-added", "level": 3, "text": "paused state"},
            ]
            ev = bundle(p, diff={"status": "observed", "changes": changes})
            entries[name] = review(p, evidence=ev)
        connect(entries)
        signal = entries["preview-one-pack-review"]["warnings"]
        self.assertEqual(signal[0]["related"], [])
        self.assertEqual(signal[1]["related"], ["preview-one-pack-paused"])

    def test_same_id_different_field(self):
        a, b = example(1), example(11)
        for p in (a, b):
            root = p.proposed["paths"]["/lookup"]["post"]["requestBody"]["content"][
                "application/json"
            ]["schema"]
            root["required"].append("lot")
            root["properties"]["lot"] = {"type": "string"}
            p.sample["request"]["lot"] = "B"
            old = p.previous["paths"]["/lookup"]["post"]["requestBody"]["content"][
                "application/json"
            ]["schema"]
            old["properties"]["lot"] = {"type": "string"}
        signals = [
            dict(id="request-property-became-required", text=name, level=3, fingerprint=name)
            for name in ("bin", "lot")
        ]

        def with_signal(p, s):
            return review(
                p, evidence=bundle(p, diff={"status": "observed", "changes": [deepcopy(s)]})
            )

        entries = connect({"a": with_signal(a, signals[0]), "b": with_signal(b, signals[1])})
        self.assertFalse(entries["b"]["warnings"][0]["related"])

    def test_saved_pages_are_reproducible_from_captures(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_packets(root / "in")
            out = root / "example"
            audit(root / "in", out)
            page = out / "index.html"
            page.write_text("Wrong decision", encoding="utf8")
            m = loads((out / "manifest.json").read_bytes())
            m["files"]["index.html"] = hashlib.sha256(page.read_bytes()).hexdigest()
            (out / "manifest.json").write_text(encode(m), encoding="utf8")
            with self.assertRaisesRegex(PacketError, "reproduce"):
                verify_review(out)

    def test_matrix_matches_standalone_deployments_including_policy(self):
        for i in (1, 2, 3, 4, 5, 6, 8, 9, 10, 14, 15):
            p = example(i)
            with self.subTest(i):
                for row in review(p)["deployments"]:
                    self.assertEqual(row, deployment(p, client=row["client"], server=row["server"]))
