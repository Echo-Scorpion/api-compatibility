"""Collect, seal and replay a portable directory of local evidence."""

from collections import Counter
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from .codec import PacketError, encode, loads
from .evidence import collect
from .packet import read_packet
from .reports import connect, review
from .views import html, markdown


def summary(entries):
    reports = list(entries.values())
    return {
        "packets": len(entries),
        "complete": sum(r["complete"] for r in reports),
        "actions": dict(Counter(r["action"] for r in reports)),
        "directions": dict(Counter(k for r in reports for k in r["decision"]["affected"])),
        "sdk_findings": sum(len(r["runtime"]) for r in reports),
        "policy_packets": sum(bool(r["policy"]) for r in reports),
        "structural_signals": sum(len(r["warnings"]) for r in reports),
        "rollback_directions": sum(len(r["deployments"][2]["affected"]) for r in reports),
    }


def _files(root):
    result = {}
    for path in sorted(root.rglob("*")):
        name = path.relative_to(root).as_posix()
        if path.is_symlink() or path.is_junction():
            raise PacketError(f"unexpected link in evidence at {name}")
        if name != "manifest.json" and path.is_file():
            result[name] = sha256(path.read_bytes()).hexdigest()
    return result


def _save(path, value):
    path.write_text(encode(value) + "\n", encoding="utf8", newline="\n")


def _read(source):
    packets = {}
    for folder in sorted(source.iterdir()):
        if not folder.is_dir():
            continue
        if folder.is_symlink() or folder.is_junction():
            raise PacketError(f"{folder.name} is a linked directory")
        try:
            packet = read_packet(folder)
            packet.versions()
        except PacketError as e:
            raise PacketError(f"{folder.name}: {e}") from e
        packets[folder.name] = packet
    if not packets:
        raise PacketError("Expected a directory of packet subdirectories")
    return packets


def audit(source, out, *, with_tools=False, tools_dir=".", policies=()):
    """Write only a new complete directory. Modelled findings are legitimate results."""
    source, out = Path(source).resolve(), Path(out).absolute()
    if out.exists() or out.is_symlink():
        raise PacketError("Output already exists. Choose a new directory.")
    if out.resolve().is_relative_to(source):
        raise PacketError("Choose a destination outside the input packet collection")
    packets = _read(source)
    observed = (
        collect(packets.values(), tools_dir=tools_dir) if with_tools else [None] * len(packets)
    )
    entries = connect(
        {
            name: review(p, evidence=ev, policies=policies)
            for (name, p), ev in zip(packets.items(), observed, strict=True)
        }
    )
    return write_review(packets, entries, out)


def write_review(packets, entries, out):
    out = Path(out).absolute()
    if out.exists() or out.is_symlink():
        raise PacketError("Output already exists. Choose a new directory.")
    out.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=out.parent, prefix=".review-") as tmp:
        root = Path(tmp) / "review"
        root.mkdir()
        names = list(entries)
        for i, name in enumerate(names, 1):
            folder = root / "cases" / f"{i:03d}"
            folder.mkdir(parents=True)
            for part, doc in packets[name].as_dict().items():
                _save(folder / (part + ".json"), doc)
            _save(folder / "report.json", entries[name])
            _save(folder / "evidence.json", entries[name]["evidence"])
        (root / "report.md").write_text(markdown(entries), encoding="utf8", newline="\n")
        (root / "index.html").write_text(html(entries), encoding="utf8", newline="\n")
        info = summary(entries)
        _save(
            root / "manifest.json",
            {"format": "api-handoff/1", "cases": names, "files": _files(root), "summary": info},
        )
        if out.exists() or out.is_symlink():
            raise PacketError("Output already exists. Choose a new directory.")
        root.rename(out)
    return info


def _load_manifest(root):
    actual = _files(root)
    manifest = loads((root / "manifest.json").read_bytes())
    if not isinstance(manifest, dict) or manifest.get("format") != "api-handoff/1":
        raise PacketError("Unrecognized evidence format")
    files = manifest.get("files")
    names = manifest.get("cases")
    if (
        not isinstance(files, dict)
        or not isinstance(names, list)
        or not names
        or not all(isinstance(n, str) and n and "/" not in n and "\\" not in n for n in names)
        or len(set(names)) != len(names)
    ):
        raise PacketError("Invalid file or case index")
    required = {"report.md", "index.html"} | {
        f"cases/{i:03d}/{part}.json"
        for i in range(1, len(names) + 1)
        for part in ("previous", "proposed", "sample", "report", "evidence")
    }
    for path in sorted(set(files) | set(actual) | required):
        if path not in required or path not in files:
            raise PacketError(f"unexpected file {path}")
        if path not in actual or actual[path] != files[path]:
            raise PacketError(f"Missing or changed file {path}")
    return manifest


def verified_entries(directory, *, policies=()):
    """Re-evaluate recorded observations, without rerunning SDKs or trusting saved decisions."""
    root = Path(directory)
    manifest = _load_manifest(root)
    entries = {}
    recorded = {}
    for i, name in enumerate(manifest["cases"], 1):
        folder = root / "cases" / f"{i:03d}"
        parsed = loads((folder / "report.json").read_bytes())
        evidence = loads((folder / "evidence.json").read_bytes())
        r = review(read_packet(folder), evidence=evidence, policies=policies)
        # The original interpreter build is provenance, not part of adjudication.
        if isinstance(parsed, dict) and isinstance(parsed.get("environment"), dict):
            r["environment"] = parsed["environment"]
        entries[name] = r
        recorded[name] = parsed
    connect(entries)
    for name, report in entries.items():
        if encode(report) != encode(recorded[name]):
            raise PacketError(f"Could not reproduce saved report for {name}")
    if encode(summary(entries)) != encode(manifest.get("summary")):
        raise PacketError("Could not reproduce the summary")
    for name, render in (("report.md", markdown), ("index.html", html)):
        if render(entries).encode("utf8") != (root / name).read_bytes():
            raise PacketError(
                f"Could not reproduce the {name} view. Check the installed reporter version."
            )
    return entries


def verify_review(directory, *, policies=()):
    return summary(verified_entries(directory, policies=policies))
