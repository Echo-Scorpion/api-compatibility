"""Provision the pinned Windows CLI once. No packet is read or sent."""

import hashlib
import io
from pathlib import Path
import platform
import subprocess
import tarfile
import urllib.request

ARCHIVE = "https://github.com/oasdiff/oasdiff/releases/download/v1.46.0/oasdiff_1.46.0_windows_amd64.tar.gz"
DIGEST = "972b2ebd524e16100839f1e476f4844df4fa2e3ed88ccbabc3e5406eb48a5474"


def main():
    if platform.system() != "Windows" or platform.machine().lower() not in {"amd64", "x86_64"}:
        raise SystemExit("Install oasdiff 1.46.0 for your platform on PATH.")
    dest = Path("work/bin/oasdiff.exe")
    if not dest.exists():
        with urllib.request.urlopen(ARCHIVE, timeout=120) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != DIGEST:
            raise SystemExit("Archive checksum mismatch")
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            (item,) = [f for f in archive if f.isfile() and Path(f.name).name == dest.name]
            binary = archive.extractfile(item).read()
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as out:
            out.write(binary)
    subprocess.run([str(dest.resolve()), "--version"], check=True)


if __name__ == "__main__":
    main()
