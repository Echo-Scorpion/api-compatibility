from copy import deepcopy
from decimal import Decimal
import unittest

from api_review import Packet, PacketError, assess, read_packet
from tests.test_packet import ROOT


def example(number):
    return read_packet(next((ROOT / "examples").glob(f"{number:02d}-*")))


def mutate(packet, side, field, replacement):
    """Apply a single schema change to a copy of the lookup candidate."""
    altered = deepcopy(packet)
    op = altered.proposed["paths"]["/lookup"]["post"]
    root = op["requestBody"] if side == "request" else op["responses"]["200"]
    node = root["content"]["application/json"]["schema"]
    for part in field[:-1]:
        node = node[part]
    node[field[-1]] = replacement
    return altered


class HeldOut(unittest.TestCase):
    """Directional controls for fictional stock requests, replies and rollback."""

    def setUp(self):
        old = example(1).previous
        self.base = Packet(
            old,
            deepcopy(old),
            {
                "operation": "lookupStock",
                "request": {"part": "0007", "bin": None},
                "response": {"on_hand": "12.500000", "held": 0},
            },
        )

    def direction(self, packet, client, expected, affected=()):
        from api_review import deployment

        actual = deployment(
            packet, client=client, server="proposed" if client == "previous" else "previous"
        )
        self.assertEqual(actual["status"], expected)
        self.assertEqual(actual["affected"], list(affected))

    def test_h01_new_requirement_and_rollback(self):
        p = mutate(self.base, "request", ["required"], ["part", "bin"])
        self.direction(p, "proposed", "compatible_example")
        del p.sample["request"]["bin"]
        self.direction(p, "previous", "breaking_example", ["server_request"])
        self.direction(p, "proposed", "invalid_example")

    def test_h02_disjoint_alternatives(self):
        p = mutate(
            self.base,
            "request",
            ["properties", "bin"],
            {"oneOf": [{"type": "string"}, {"const": None}]},
        )
        for req in (
            {"part": "0007"},
            {"part": "0007", "bin": None},
            {"part": "0007", "bin": "A03"},
        ):
            p.sample["request"] = req
            for c in ("previous", "proposed"):
                self.direction(p, c, "compatible_example")

    def test_h03_only_the_new_producer_can_emit_extra_key(self):
        p = mutate(self.base, "response", ["additionalProperties"], True)
        self.direction(p, "proposed", "compatible_example")
        p.sample["response"]["zone"] = "N"
        self.direction(p, "previous", "breaking_example", ["client_response"])
        self.direction(p, "proposed", "invalid_example")

    def test_h04_overlapping_oneof_zero_is_invalid_for_new_producer(self):
        p = mutate(
            self.base,
            "response",
            ["properties", "held"],
            {"oneOf": [{"type": "integer", "minimum": 0}, {"const": 0}]},
        )
        self.direction(p, "previous", "invalid_example")
        self.direction(p, "proposed", "breaking_example", ["client_response"])
        p.sample["response"]["held"] = 1
        self.direction(p, "previous", "compatible_example")

    def test_h05_fractional_minimum_does_not_admit_negative_integers(self):
        p = mutate(self.base, "response", ["properties", "held", "minimum"], Decimal("-0.5"))
        for c in ("previous", "proposed"):
            p.sample["response"]["held"] = 0
            self.direction(p, c, "compatible_example")
            p.sample["response"]["held"] = -1
            self.direction(p, c, "invalid_example")

    def test_h06_malformed_minimum_cannot_earn_a_verdict(self):
        p = mutate(self.base, "response", ["properties", "held", "minimum"], "0")
        with self.assertRaisesRegex(PacketError, "invalid schema"):
            assess(**p.as_dict())


class Rollout(unittest.TestCase):
    def test_new_optional_request_field_breaks_rollback(self):
        from api_review import deployment

        p = example(2)
        p.sample["request"]["lot"] = "B"
        self.assertEqual(
            deployment(p, client="proposed", server="previous")["affected"], ["server_request"]
        )
        for client, server in (("previous", "previous"), ("previous", "proposed")):
            self.assertEqual(
                deployment(p, client=client, server=server)["status"], "invalid_example"
            )
        self.assertEqual(
            deployment(p, client="proposed", server="proposed")["status"], "compatible_example"
        )
        with self.assertRaisesRegex(PacketError, "version"):
            deployment(p, client="latest", server="previous")
