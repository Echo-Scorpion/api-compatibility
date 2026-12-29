"""Regression checks for the local release rehearsal."""

from io import BytesIO
import os
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools import pack


class Packaging(unittest.TestCase):
    def test_builder_keeps_venv_path(self):
        # On POSIX, reproduce the common venv layout. On Windows, symlink
        # creation may need extra privileges. Also check absolute conversion.
        with TemporaryDirectory() as d:
            root = Path(d).resolve()
            for filename in ("LICENSE", "NOTICE"):
                (root / filename).write_bytes((pack.ROOT / filename).read_bytes())
            exe = root / "venv" / "bin" / "python"
            exe.parent.mkdir(parents=True)
            if os.name != "nt":
                target = root / "system-python"
                target.touch()
                exe.symlink_to(target)
                self.assertNotEqual(exe.resolve(), exe)
            relative = Path("venv") / "bin" / "python"
            with patch.object(pack, "ROOT", root), patch.object(
                pack, "call", side_effect=RuntimeError("stop before running compiler")
            ) as invoke:
                with self.assertRaisesRegex(RuntimeError, "stop before running compiler"):
                    pack.build(root / "out", builder=exe if os.name != "nt" else relative)
                actual = invoke.call_args.args[0][0]
                self.assertEqual(actual, exe if os.name != "nt" else Path.cwd() / relative)

    def test_node_inventory_rejects_a_missing_notice_or_extra_file(self):
        paths = {"README.md", "package.json"} | pack.RIGHTS | {
            name for name in pack.PACKAGE if name.startswith("api_review/js/")
        }
        with TemporaryDirectory() as d:
            path = Path(d) / "tools.tgz"
            for variant in ("correct", "missing", "extra", "changed"):
                with self.subTest(variant=variant):
                    with tarfile.open(path, "w:gz") as archive:
                        for name in sorted(paths):
                            if variant == "missing" and name == "NOTICE":
                                continue
                            data = (pack.ROOT / name).read_bytes()
                            if variant == "changed" and name == "LICENSE":
                                data += b"changed"
                            item = tarfile.TarInfo("package/" + name)
                            item.size = len(data)
                            archive.addfile(item, BytesIO(data))
                        if variant == "extra":
                            archive.addfile(tarfile.TarInfo("package/work/local.bin"))
                    if variant == "correct":
                        self.assertEqual(pack.inspect_node(path)["filename"], path.name)
                    else:
                        with self.assertRaises(RuntimeError):
                            pack.inspect_node(path)

    def test_license_expression_and_notices_required(self):
        meta = (
            f"Name: {pack.PROJECT['name']}\nVersion: {pack.VERSION}\n"
            "License-Expression: Apache-2.0\nLicense-File: LICENSE\n"
            "License-File: NOTICE\nLicense-File: THIRD_PARTY_NOTICES.md\n\n"
        ).encode()
        pack.check_metadata(meta)
        for bad in (meta.replace(b"Apache-2.0", b"MIT"), meta.replace(b"License-File: NOTICE\n", b"")):
            with self.assertRaises(RuntimeError):
                pack.check_metadata(bad)
