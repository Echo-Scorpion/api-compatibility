from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from api_review import PacketError, assess, read_packet
from api_review.codec import loads, encode
from tests.test_packet import ROOT
from tests.test_rollout import example, mutate


class InputContract(unittest.TestCase):
    def test_golden_files_do_not_influence_library(self):
        for case in sorted((ROOT / "examples").iterdir()):
            with self.subTest(case=case.name):
                packet = read_packet(case)
                original = deepcopy(packet)
                wanted = json.loads((ROOT / "expected" / (case.name + ".json")).read_bytes())
                with patch.object(Path, "read_bytes", side_effect=AssertionError("No file I/O")):
                    self.assertEqual(assess(**packet.as_dict()), wanted)
                self.assertEqual(packet, original)

    def test_operation_selection_is_by_exact_id(self):
        p = example(6)
        p.proposed["paths"] = dict(reversed(p.proposed["paths"].items()))
        self.assertEqual(assess(**p.as_dict())["affected"], ["server_request", "client_response"])
        p.sample["operation"] = "PreviewOrder"
        with self.assertRaisesRegex(PacketError, "not found"):
            assess(**p.as_dict())
        p = example(1)
        p.proposed["paths"]["/preview"]["post"]["operationId"] = "lookupStock"
        with self.assertRaisesRegex(PacketError, "duplicate"):
            assess(**p.as_dict())

    def test_policy_ranks_after_wire_errors(self):
        p = example(1)
        p.proposed["paths"]["/lookup"]["post"]["x-manual-review"] = True
        self.assertEqual(assess(**p.as_dict())["status"], "breaking_example")
        del p.sample["request"]["part"]
        self.assertEqual(assess(**p.as_dict())["status"], "invalid_example")
        self.assertEqual(assess(**p.as_dict())["affected"], [])
        p = example(2)
        p.proposed["paths"]["/preview"]["post"]["x-manual-review"] = True
        self.assertEqual(assess(**p.as_dict())["status"], "compatible_example")

    def test_optional_zone_present_and_absent_use_same_contract(self):
        p, q = example(5), example(12)
        self.assertEqual((p.previous, p.proposed), (q.previous, q.proposed))
        self.assertEqual(assess(**p.as_dict())["checks"]["old_response"], False)
        self.assertEqual(assess(**q.as_dict())["checks"]["old_response"], True)

    def test_no_coercion_no_defaults(self):
        p = mutate(example(1), "request", ["properties", "bin", "default"], "west")
        self.assertFalse(assess(**p.as_dict())["checks"]["new_request"])
        for x in ("0", False, -1, None):
            p.sample["response"]["held"] = x
            self.assertEqual(assess(**p.as_dict())["status"], "invalid_example")

    def test_numeric_boundaries(self):
        p = mutate(
            example(12),
            "response",
            ["properties", "held", "minimum"],
            Decimal("0.99999999999999999999"),
        )
        p.sample["response"]["held"] = Decimal("1.00")
        self.assertTrue(assess(**p.as_dict())["checks"]["new_response"])
        self.assertEqual(loads(encode(p.as_dict())), p.as_dict())
        self.assertTrue(assess(**example(13).as_dict())["checks"]["new_response"])

    def test_no_unsupported_or_external_schema_silently_checked(self):
        for keyword, value in (
            ("$ref", "https://example.invalid/never"),
            ("format", "uuid"),
            ("anyOf", [{}]),
            ("pattern", "x"),
        ):
            p = mutate(example(12), "response", ["properties", "on_hand", keyword], value)
            with self.subTest(keyword=keyword), self.assertRaisesRegex(PacketError, "unsupported"):
                assess(**p.as_dict())
        for k, v in [("openapi", "3.0.0"), ("jsonSchemaDialect", "urn:other"), ("paths", [])]:
            p = example(12)
            p.proposed[k] = v
            with self.assertRaises(PacketError):
                assess(**p.as_dict())

    def test_cli_diagnostics_and_bad_json(self):
        with tempfile.TemporaryDirectory(prefix="packet with spaces ") as temp:
            folder = Path(temp)
            for name in ["previous.json", "proposed.json"]:
                (folder / name).write_text("{}", encoding="utf-8")
            for data in (None, '{"a":1,"a":2}', "NaN", "[]", "{"):
                if data is not None:
                    (folder / "sample.json").write_text(data, encoding="utf-8")
                with self.subTest(data=data), self.assertRaises(PacketError):
                    assess(**read_packet(folder).as_dict())
            r = subprocess.run([sys.executable, str(ROOT / "app.py"), temp], capture_output=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn(b"sample.json", r.stderr)
            self.assertEqual(r.stdout, b"")

    def test_reject_root_keyword_disguised_as_another_dialect(self):
        p = example(12)
        p.proposed["paths"]["/lookup"]["post"]["responses"]["200"]["content"]["application/json"][
            "schema"
        ]["$schema"] = "urn:other"
        with self.assertRaises(PacketError):
            assess(**p.as_dict())
