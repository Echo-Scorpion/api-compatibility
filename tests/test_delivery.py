import contextlib
import io
from pathlib import Path
import tempfile
import unittest

from api_review.codec import loads, encode, PacketError
from tests.test_rollout import example


def write_packets(root):
    for name, n in [("spaces & bin", 1), ("Strict", 5), ("loss", 13), ("blocked", 14)]:
        folder = root / name
        folder.mkdir(parents=True)
        for k, v in example(n).as_dict().items():
            (folder / (k + ".json")).write_text(encode(v), encoding="utf8")


class Delivery(unittest.TestCase):
    def test_handoff_is_portable_verifiable_and_non_destructive(self):
        from api_review.workflow import audit, verify_review

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            source = root / "example packets"
            write_packets(source)
            out = root / "handoff"
            summary = audit(source, out)
            self.assertEqual(summary["packets"], 4)
            self.assertEqual(summary["complete"], 0)
            page = (out / "index.html").read_text(encoding="utf8")
            self.assertIn("9007199254740993", page)
            self.assertNotIn("https://cdn.", page)
            self.assertNotIn(str(root), page)
            report = (out / "report.md").read_text(encoding="utf8")
            self.assertIn("server_request", report)
            self.assertIn("client_response", report)
            self.assertIn("Rollback", report)
            self.assertIn("bin", report)
            self.assertEqual(verify_review(out)["packets"], 4)
            with self.assertRaisesRegex(PacketError, "exist"):
                audit(source, out)
            (out / "report.md").write_text("modified", encoding="utf8")
            with self.assertRaisesRegex(PacketError, "report.md"):
                verify_review(out)

    def test_verify_rejects_extra_and_stale_reports(self):
        from api_review.workflow import audit, verify_review

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            write_packets(root / "packets")
            out = root / "handoff"
            audit(root / "packets", out)
            (out / "surprise").write_text("untracked", encoding="utf8")
            with self.assertRaisesRegex(PacketError, "unexpected"):
                verify_review(out)
            (out / "surprise").unlink()
            f = next((out / "cases").glob("*/report.json"))
            j = loads(f.read_bytes())
            j["decision"]["affected"] = ["invented"]
            f.write_text(encode(j), encoding="utf8")
            from hashlib import sha256

            manifest = loads((out / "manifest.json").read_bytes())
            manifest["files"][f.relative_to(out).as_posix()] = sha256(f.read_bytes()).hexdigest()
            (out / "manifest.json").write_text(encode(manifest), encoding="utf8")
            with self.assertRaisesRegex(PacketError, "reproduce"):
                verify_review(out)

    def test_unavailable_tools_do_not_make_a_green_gate(self):
        from api_review.cli import main

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            write_packets(root)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = main(
                    ["review", str(root / "Strict"), "--require-evidence", "--format", "json"]
                )
            self.assertEqual(code, 3)
            data = loads(output.getvalue())
            self.assertFalse(data["complete"])
            self.assertEqual(data["action"], "hold")
            self.assertEqual(data["decision"]["affected"], ["client_response"])

    def test_display_preserves_markup_as_text(self):
        from api_review.views import html
        from api_review import review

        p = example(5)
        text = "</script><img src=x onerror=alert(1)>"
        p.sample["response"]["zone"] = text
        body = html({"demo": review(p)})
        self.assertNotIn(text, body)
        self.assertIn("onerror=alert", body)

    def test_one_bad_packet_cannot_create_an_incomplete_handoff(self):
        from api_review.workflow import audit

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            write_packets(root / "packets")
            (root / "packets" / "Strict" / "sample.json").write_text("{}", encoding="utf8")
            with self.assertRaisesRegex(PacketError, "Strict"):
                audit(root / "packets", root / "out")
            self.assertFalse((root / "out").exists())
