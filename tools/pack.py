"""Build and compare local Python artifacts. Never upload them."""

import argparse
from email.parser import BytesParser
import gzip
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import tomllib
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))["project"]
VERSION = PROJECT["version"]
WHEEL = f"api_packet_review-{VERSION}-py3-none-any.whl"
SOURCE = f"api_packet_review-{VERSION}"
SDIST = SOURCE + ".tar.gz"
RIGHTS = {"LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.md"}
APACHE_SHA256 = "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"
PACKAGE = {
    "api_review/" + name
    for name in (
        "__init__.py",
        "__main__.py",
        "packet.py",
        "captures.py",
        "cli.py",
        "codec.py",
        "evidence.py",
        "replay.py",
        "reductions.py",
        "reports.py",
        "views.py",
        "witness.py",
        "workflow.py",
        "js/sdk.mjs",
        "js/replay.mjs",
        "js/review.js",
        "fixtures/stock.json",
        "assets/review.html",
    )
}
INPUTS = PACKAGE | RIGHTS | {"README.md", "MANIFEST.in", "pyproject.toml"}
ENV = dict(
    os.environ,
    UV_OFFLINE="1",
    PIP_NO_INDEX="1",
    PIP_DISABLE_PIP_VERSION_CHECK="1",
    PYTHONDONTWRITEBYTECODE="1",
    SOURCE_DATE_EPOCH="1767225600",
    UV_CONCURRENT_INSTALLS="1",
    UV_CONCURRENT_BUILDS="1",
    UV_PYTHON_DOWNLOADS="never",
    UV_LINK_MODE="copy",
)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def call(args, *, cwd, env=None, timeout=300):
    r = subprocess.run(
        [str(x) for x in args], cwd=cwd, capture_output=True, env=env or ENV, timeout=timeout
    )
    if r.returncode:
        detail = (r.stdout + r.stderr).decode("utf8", "replace")[-2000:]
        raise RuntimeError(f"{Path(args[0]).name} exited {r.returncode}. {detail}")
    return r.stdout.decode("utf8", "replace")


def executable(venv, name):
    return (
        venv
        / ("Scripts" if os.name == "nt" else "bin")
        / (name + (".exe" if os.name == "nt" else ""))
    )


def environment(venv, lock):
    call(["uv", "venv", "--offline", "--no-project", "--python", sys.executable, venv], cwd=ROOT)
    python = executable(venv, "python")
    call(
        [
            "uv",
            "pip",
            "install",
            "--offline",
            "--python",
            python,
            "--require-hashes",
            "--only-binary",
            ":all:",
            "-r",
            lock,
        ],
        cwd=ROOT,
    )
    return python


def check_metadata(data):
    meta = BytesParser().parsebytes(data)
    if (
        meta["Name"] != PROJECT["name"]
        or meta["Version"] != VERSION
        or meta["License-Expression"] != "Apache-2.0"
        or set(meta.get_all("License-File", [])) != RIGHTS
    ):
        raise RuntimeError("Distribution identity or license metadata mismatch")


def inspect_wheel(path):
    metadata = f"api_packet_review-{VERSION}.dist-info/"
    expected = PACKAGE | {
        metadata + suffix
        for suffix in ("RECORD", "WHEEL", "entry_points.txt", "METADATA", "top_level.txt")
    }
    expected |= {metadata + "licenses/" + name for name in RIGHTS}
    with ZipFile(path) as z:
        names = z.namelist()
        if len(names) != len(expected) or set(names) != expected:
            raise RuntimeError(f"Unexpected package files {set(names) ^ expected}")
        check_metadata(z.read(metadata + "METADATA"))
        for name in RIGHTS:
            if z.read(metadata + "licenses/" + name) != (ROOT / name).read_bytes():
                raise RuntimeError(f"Changed notice in wheel: {name}")
        for name in PACKAGE:
            if z.read(name) != (ROOT / name).read_bytes():
                raise RuntimeError(f"Packaged file differs from source {name}")
    return {"filename": path.name, "runtime_files": len(PACKAGE), "sha256": digest(path)}


def inspect_sdist(path):
    generated = {"PKG-INFO", "setup.cfg", "api_packet_review.egg-info/SOURCES.txt"}
    expected = {SOURCE + "/" + name for name in INPUTS | generated}
    files = {}
    with tarfile.open(path, "r:gz") as archive:
        for member in archive:
            if member.isdir():
                continue
            if member.name not in expected or not member.isfile() or member.name in files:
                raise RuntimeError(f"Unexpected source archive member {member.name!r}")
            files[member.name] = archive.extractfile(member).read()
    if expected != files.keys():
        raise RuntimeError(f"Missing source files {sorted(expected - files.keys())}")
    for name in INPUTS:
        if files[SOURCE + "/" + name] != (ROOT / name).read_bytes():
            raise RuntimeError(f"Changed source in sdist: {name}")
    check_metadata(files[SOURCE + "/PKG-INFO"])
    return files


def normalized_sdist(path):
    # setuptools includes the current time and OS identity in the source archive.
    # Repack only the inspected regular files, in order, with fixed headers.
    files = inspect_sdist(path)
    buf = BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as archive:
        for name, data in sorted(files.items()):
            item = tarfile.TarInfo(name)
            item.mtime = int(ENV["SOURCE_DATE_EPOCH"])
            item.size = len(data)
            archive.addfile(item, BytesIO(data))
    return gzip.compress(buf.getvalue(), compresslevel=9, mtime=0)


def inspect_node(path):
    """Check the private tooling tarball and both npm manifests against the source."""
    pkg = json.loads((ROOT / "package.json").read_bytes())
    lock = json.loads((ROOT / "package-lock.json").read_bytes())
    locked = lock["packages"][""]
    if (
        pkg["private"] is not True
        or pkg["license"] != "Apache-2.0"
        or pkg["version"] != VERSION
        or any(locked[k] != pkg[k] for k in ("version", "name", "license", "dependencies", "engines"))
        or any(lock[k] != pkg[k] for k in ("version", "name"))
    ):
        raise RuntimeError("Node metadata does not match the lock or Python distribution")
    scripts = {p for p in PACKAGE if p.startswith("api_review/js/")}
    if set(pkg["files"]) != RIGHTS | scripts:
        raise RuntimeError("Unexpected npm files declaration")
    expected = {"package/" + name for name in RIGHTS | scripts | {"package.json", "README.md"}}
    with tarfile.open(path, "r:gz") as archive:
        for item in archive:
            if not item.isfile() or item.name not in expected:
                raise RuntimeError(f"Unexpected npm package member {item.name!r}")
            expected.remove(item.name)
            data = archive.extractfile(item).read()
            if item.name == "package/package.json":
                if json.loads(data) != pkg:
                    raise RuntimeError("Packaged Node metadata changed")
            elif data != (ROOT / item.name.removeprefix("package/")).read_bytes():
                raise RuntimeError(f"Changed npm package member {item.name}")
    if expected:
        raise RuntimeError(f"Missing npm package files {sorted(expected)}")
    return {"filename": path.name, "sha256": digest(path)}


def build(output, *, builder=None):
    if digest(ROOT / "LICENSE") != APACHE_SHA256:
        raise RuntimeError("LICENSE must match the Apache-2.0 text byte for byte")
    if "Copyright 2026 Echo-Scorpion" not in (ROOT / "NOTICE").read_text(encoding="utf8"):
        raise RuntimeError("Missing project attribution")
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    work = ROOT / "work"
    work.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=work, prefix="build-") as tmp:
        build_dir = Path(tmp)
        python = (
            # A venv interpreter can be a symlink into the system installation.
            # Keep its invoked path so Python picks up the adjacent pyvenv.cfg.
            Path(builder).absolute()
            if builder
            else environment(build_dir / "venv", ROOT / "tools/build.lock")
        )
        builder_info = call(
            [python, "-I", "-B", ROOT / "tools/verify_builder.py", ROOT / "pyproject.toml"],
            cwd=build_dir,
        ).splitlines()
        for i in (1, 2):
            source = build_dir / f"copy{i}"
            for name in sorted(INPUTS):
                path = source / name
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, path)
            call(
                [
                    python,
                    "-I",
                    "-B",
                    "-c",
                    "import setuptools.build_meta as backend; backend.build_sdist('dist')",
                ],
                cwd=source,
            )
            archive = source / "dist" / SDIST
            archive.write_bytes(normalized_sdist(archive))
            files = inspect_sdist(archive)
            wheel_source = source
            if i == 2:
                # The second wheel is built from the exact bytes going to the user.
                for name, data in files.items():
                    dest = build_dir / name
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(data)
                wheel_source = build_dir / SOURCE
            call(
                [python, "-I", "-B", "-c",
                 "import setuptools.build_meta as backend; backend.build_wheel('dist')"],
                cwd=wheel_source,
            )
            wheel = wheel_source / "dist" / WHEEL
            info = inspect_wheel(wheel)
        for artifact in (wheel, archive):
            if digest(build_dir / "copy1" / "dist" / artifact.name) != digest(artifact):
                raise RuntimeError(f"Builds differ for {artifact.name}")
            dest = output / artifact.name
            if dest.exists():
                if digest(dest) != digest(artifact):
                    raise RuntimeError("Different build already exists. Use a new destination.")
            else:
                with dest.open("xb") as f:
                    f.write(artifact.read_bytes())
        return {**info, "identical_builds": 2, "builder": builder_info,
                "sdist": {"filename": SDIST, "sha256": digest(archive)}}


def install(venv, wheel):
    python = environment(venv, ROOT / "requirements.lock")
    call(["uv", "pip", "install", "--offline", "--no-deps", "--python", python, wheel], cwd=ROOT)
    call(["uv", "pip", "check", "--offline", "--python", python], cwd=ROOT)
    # Charge compilation to installation and keep the first packet inside the same
    # 30 s limit as every subsequent CLI run. Only visit the new environment.
    call(
        [
            python,
            "-I",
            "-B",
            "-c",
            "import compileall, pathlib, sys, sysconfig; "
            "root = pathlib.Path(sysconfig.get_path('purelib')).resolve(); "
            "sys.exit(0 if root.is_relative_to(pathlib.Path(sys.argv[1]).resolve()) "
            "and compileall.compile_dir(root, quiet=1, workers=1) else 1)",
            venv,
        ],
        cwd=ROOT,
        timeout=600,
    )
    return python


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("dist"))
    parser.add_argument(
        "--builder", type=Path, help="Use an existing Python with the exact locked build tools"
    )
    parser.add_argument("--check-node", type=Path, help="Inspect an npm pack archive instead")
    args = parser.parse_args()
    if args.check_node:
        print(inspect_node(args.check_node))
    else:
        print(build(args.out, builder=args.builder))
