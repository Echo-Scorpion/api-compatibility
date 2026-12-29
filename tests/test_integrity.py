"""A tool result can be missing, for another packet, or internally inconsistent."""

from copy import deepcopy
import unittest
from unittest.mock import patch

from api_review import PacketError, assess, review
from api_review.codec import encode
from api_review.evidence import bundle, fingerprint, http_checks
from api_review.replay import replay, stock
from tests.test_rollout import example


def identity(p):
    return [fingerprint(d) for d in (p.previous, p.proposed)]


def sdk(p):
    return {
        "status": "observed",
        "input": fingerprint(p.as_dict()),
        "documents": identity(p),
        "versions": {"node": "example", "generator": "v1"},
        "tool": "local test",
        "observations": [
            {
                "profile": profile,
                "side": side,
                "sourceHash": "4" * 64,
                "request": {
                    "outcome": "sent",
                    "body": encode(p.sample["request"]),
                    "method": "POST",
                    "path": "/lookup",
                },
                "response": {
                    "outcome": "accepted",
                    "body": encode(p.sample["response"]),
                    "isolated": False,
                },
            }
            for side in ("previous", "proposed")
            for profile in ("plain", "validated", "strict")
        ],
    }


def rejected():
    return {
        "outcome": "rejected",
        "isolated": False,
        "issues": [
            {
                "code": "unrecognized_keys",
                "message": "Unrecognized key",
                "keys": ["zone"],
                "path": [],
            }
        ],
    }


class Integrity(unittest.TestCase):
    def test_swapped_observations_same_documents_do_not_frame_good_client(self):
        extra, absent = example(5), example(12)
        observations = sdk(extra)
        observations["observations"][2]["response"] = rejected()
        true_result = review(extra, evidence=bundle(extra, sdk=observations))
        self.assertEqual([x["path"] for x in true_result["runtime"]], ["/zone"])
        wrong = review(absent, evidence=bundle(absent, sdk=observations))
        self.assertFalse(wrong["runtime"])
        self.assertEqual(wrong["evidence"]["sdk"]["status"], "stale")
        self.assertFalse(wrong["complete"])

    def test_duplicate_or_unknown_evidence_does_not_confirm_a_failure(self):
        p = example(12)
        for label in (
            "duplicate",
            "hash",
            "malformed",
            "missing",
            "isolation",
            "code",
            "path",
            "identity",
        ):
            data = sdk(p)
            obs = data["observations"][2]
            if label == "duplicate":
                data["observations"].append(deepcopy(obs))
            obs["response"] = rejected()
            if label == "hash":
                obs["sourceHash"] = "not a fingerprint"
            if label == "malformed":
                obs["response"]["issues"] = [{}]
            if label == "missing":
                del obs["request"]
            if label == "isolation":
                obs["response"]["isolated"] = True
            if label == "code":
                obs["response"]["issues"][0]["code"] = ""
            if label == "path":
                obs["response"]["issues"][0]["path"] = "untyped"
            if label == "identity":
                data.pop("versions")
            with self.subTest(label):
                r = review(p, evidence=bundle(p, sdk=data))
                self.assertEqual(r["runtime"], [])
                self.assertFalse(r["complete"])
                self.assertTrue(r["gaps"])

    def test_reject_incomplete_peer_matrix_even_if_summary_says_passed(self):
        f = stock()
        capture = {
            "status": "passed",
            "format": "stock-serializers/1",
            "input": fingerprint(f),
            "routes": [{"name": "py-old-to-js-new", "decoded": f["inputs"]}],
        }
        with patch(
            "api_review.replay.run_node", side_effect=AssertionError("No browser should launch")
        ):
            with self.assertRaises(PacketError):
                replay(peer=capture)

    def test_reject_ambiguous_endpoints_and_indirect_inputs(self):
        for path in ("//foreign", "/a?x=2", "/a#b", "/a/../b", "/a b"):
            p = example(5)
            paths = p.proposed["paths"]
            paths[path] = paths.pop("/lookup")
            with self.subTest(path), self.assertRaises(PacketError):
                assess(**p.as_dict())
        for member in ("requestBody", "responses"):
            p = example(12)
            p.previous["paths"]["/lookup"]["post"][member]["$ref"] = "other.json"
            with self.assertRaises(PacketError):
                assess(**p.as_dict())

    def test_missing_http_evidence_when_schema_references_another_document(self):
        p = example(1)
        p.proposed["components"] = {"schemas": {"other": {"$ref": "unavailable.json"}}}
        self.assertEqual(http_checks(p)["status"], "unsupported")
