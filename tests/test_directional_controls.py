"""Direction-specific repairs and the difference between a null and an absent control."""

import unittest

from api_review import Packet, review
from api_review.packet import Validator
from api_review.views import display_data, markdown
from tests.test_rollout import example


def body(doc, kind):
    operation = doc["paths"]["/lookup"]["post"]
    item = operation["requestBody"] if kind == "request" else operation["responses"]["200"]
    return item["content"]["application/json"]["schema"]


class DirectionalControls(unittest.TestCase):
    def test_missing_reply_field_must_still_be_sent_to_a_reader_that_requires_it(self):
        p = example(5)
        body(p.proposed, "response")["required"].remove("held")
        p.sample["response"] = {"on_hand": "0.00"}
        r = review(p)
        self.assertEqual(r["decision"]["affected"], ["client_response"])
        self.assertEqual(r["wire"][0]["path"], "/held")
        self.assertIn("Keep emitting /held", r["rollout"]["forward"])
        self.assertNotIn("optional", r["rollout"]["forward"])
        self.assertEqual(r["wire"][0]["control"]["held"], 0)
        other = review(Packet(p.proposed, p.previous, p.sample))
        self.assertEqual(other["decision"]["status"], "invalid_example")
        self.assertIn("Keep emitting /held", other["rollout"]["rollback"])

    def test_lower_reply_minimum_needs_readers_first(self):
        p = example(12)
        body(p.proposed, "response")["properties"]["held"]["minimum"] = -1
        p.sample["response"]["held"] = -1
        r = review(p)
        self.assertEqual(r["decision"]["affected"], ["client_response"])
        self.assertIn("Upgrade readers", r["rollout"]["forward"])
        self.assertIn("/held", r["rollout"]["forward"])
        self.assertEqual(r["wire"][0]["control"]["held"], 0)

    def test_previously_allowed_request_field_rejected_by_the_proposed_server(self):
        p = example(14)
        r = review(Packet(p.proposed, p.previous, p.sample))
        self.assertEqual(r["decision"]["affected"], ["server_request"])
        self.assertNotIn("previous server", r["rollout"]["forward"])
        self.assertIn("/lot", r["rollout"]["forward"])
        self.assertEqual(r["wire"][0]["control"], {"part": "0007"})

    def test_null_body_control_is_distinct_from_no_common_value(self):
        p = example(12)
        for shape, request in [("string", "A"), ("object", {})]:
            with self.subTest(shape=shape):
                old = body(p.previous, "request")
                new = body(p.proposed, "request")
                old.clear()
                new.clear()
                old["type"] = [shape, "null"]
                new["type"] = "null"
                p.sample["request"] = request
                r = review(p)
                self.assertEqual(r["decision"]["affected"], ["server_request"])
                w = r["wire"][0]
                self.assertIsNone(w["control"])
                self.assertTrue(w["control_found"])
                for schema in (old, new):
                    self.assertTrue(Validator(schema).is_valid(w["control"]))
                self.assertEqual(display_data(r)["wire"][0]["control"], "null")
                self.assertIn("Passing control ` null `", markdown({"value": r}))
                old["type"] = shape
                no_common = review(p)
                self.assertFalse(no_common["wire"][0]["control_found"])
                self.assertIsNone(display_data(no_common)["wire"][0]["control"])
                self.assertIn("none found", markdown({"value": no_common}))
