"""Ordered, offline release rehearsal. Nothing here publishes, uploads or approves a release."""

import argparse
from contextlib import contextmanager
from math import ceil
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from api_review.codec import encode, loads
from api_review.evidence import fingerprint
from api_review.replay import stock, check_replay, SEEDS
from api_review.workflow import verify_review
from tools.challenge import boundary_packets
from tools.holdout import valid_packets
from tools.pack import ROOT, WHEEL, build, install, call, executable, digest
from tools.qualification import verify_qualification
import verify


@contextmanager
def timed(result, label):
    print("Running", label, flush=True)
    before = perf_counter()
    yield
    value = round((perf_counter() - before) * 1000)
    result["duration_ms"][label] = value
    print("PASS", label, value, "ms", flush=True)


def check(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def save(path, value):
    with path.open("x", encoding="utf8", newline="\n") as handle:
        handle.write(encode(value) + "\n")


def write_packets(parent, items):
    for name, p in items.items():
        folder = parent / name
        folder.mkdir(parents=True)
        for key, doc in p.as_dict().items():
            save(folder / f"{key}.json", doc)


def provision_node(stage):
    for filename in ("package-lock.json", "package.json"):
        shutil.copyfile(ROOT / filename, stage / filename)
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise RuntimeError("Install npm before the offline rehearsal")
    call(
        [
            npm,
            "ci",
            "--offline",
            "--ignore-scripts",
            "--no-audit",
            "--no-fund",
            "--update-notifier=false",
        ],
        cwd=stage,
        timeout=900,
    )
    name = "oasdiff.exe" if os.name == "nt" else "oasdiff"
    binary = ROOT / "work" / "bin" / name
    if binary.is_file() and "OASDIFF" not in os.environ:
        (stage / "work/bin").mkdir(parents=True, exist_ok=True)
        shutil.copy2(binary, stage / "work" / "bin" / name)
    shutil.copyfile(ROOT / "tools/check_review.mjs", stage / "check_review.mjs")


def check_source(result):
    py = sys.executable
    with timed(result, "source tests"):
        call([py, "verify.py"], cwd=ROOT)
        matched = call([py, "verify.py", "--run", py, "app.py"], cwd=ROOT, timeout=600)
        result["packet_checker"] = matched.strip().splitlines()[-1]
        # The test runner writes progress to stderr. Keep both streams for skip detection.
        log = call(
            [
                py,
                "-B",
                "-c",
                "import sys,unittest; sys.stderr=sys.stdout; unittest.main(module=None)",
                "discover",
                "-s",
                "tests",
                "-v",
            ],
            cwd=ROOT,
            timeout=600,
        )
        count = re.search(r"Ran (\d+) tests?", log)
        check(
            count and int(count[1]) > 0 and log.rstrip().endswith("OK"),
            "Missing or skipped tests. Inspect the verbose unit run.",
        )
        result["unit_tests"] = int(count[1])


def check_install(v, stage, info):
    installed = executable(v, "api-packet")
    stats = {}
    for example in sorted((ROOT / "examples").iterdir()):
        if not example.is_dir():
            continue
        t = perf_counter()
        expected = verify.parse_file(ROOT / "expected" / (example.name + ".json"))
        try:
            verify.run_case([str(installed)], list(example.iterdir()), expected)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"{example.name} exceeded {exc.timeout} s on install") from exc
        # A subprocess timeout does not include OS process creation, input
        # copying, comparison or cleanup. Measure the entire installed check.
        stats[example.name] = ceil((perf_counter() - t) * 1000)
        print("  ", example.name, stats[example.name], "ms including copy", flush=True)
    expected_names = {p.stem for p in (ROOT / "expected").glob("*.json")}
    check(expected_names and stats.keys() == expected_names, "Incomplete packet inventory")
    for name, elapsed in stats.items():
        check(0 < elapsed <= 30_000, f"{name} took {elapsed} ms including file handling")
    info["installed_packet_ms"] = stats
    output = call(
        [
            executable(v, "python"),
            "-I",
            "-B",
            "-c",
            "import pathlib,api_review,sys; print(pathlib.Path(api_review.__file__).is_relative_to(sys.prefix))",
        ],
        cwd=stage,
    )
    check(output.strip() == "True", "The caller imported the source checkout")
    # The fixture checker launches commands in the repository. Exercise the
    # installed entry point once more from the consumer directory on its own.
    sample = "05-strict-old-client"
    decision = loads(call([installed, ROOT / "examples" / sample], cwd=stage, timeout=30))
    verify.compare(verify.parse_file(ROOT / "expected" / f"{sample}.json"), decision)


def exercise_reports(stage, cli, out, info):
    for name, packets in [("holdout", valid_packets()), ("boundaries", boundary_packets())]:
        write_packets(stage / name, packets)
    for group, packets in [
        ("review", ROOT / "examples"),
        ("holdout", stage / "holdout"),
        ("boundaries", stage / "boundaries"),
    ]:
        with timed(info, group + " live tools"):
            destination = out / group
            actual = loads(
                call(
                    [
                        cli,
                        "audit",
                        packets,
                        "--with-tools",
                        "--require-evidence",
                        "--out",
                        destination,
                    ],
                    cwd=stage,
                    timeout=1500,
                )
            )
            verified = loads(
                call([cli, "verify", destination, "--require-evidence"], cwd=stage, timeout=600)
            )
            check(
                verified == actual and actual["packets"] == actual["complete"],
                "Unverified provider run",
            )
            check(actual == verify_review(destination), "Installed and local reports differ")
            info[group] = actual
    with timed(info, "independent expectations"):
        qualified = verify_qualification(out)
        save(out / "acceptance.json", qualified)
        checked = loads(
            call(
                [
                    cli,
                    "review",
                    "cases/005",
                    "--evidence",
                    "cases/005/evidence.json",
                    "--format",
                    "json",
                    "--require-evidence",
                ],
                cwd=out / "review",
            )
        )
        check(checked["runtime"][0]["path"] == "/zone", "Single-packet replay failed")


def exercise_readers(python, cli, stage, out, info):
    with timed(info, "caller"):
        for name in ("local.py", "decimal.mjs"):
            shutil.copyfile(ROOT / "callers" / name, stage / name)
        output = call([python, "-I", "-B", "local.py", out / "review"], cwd=stage)
        save(out / "caller.json", loads(output))
    with timed(info, "stock replay"):
        args = [cli, "replay", "--out", out / "stock.json"]
        controls = ["json", "columns-v1"]
        output = loads(call(args, cwd=stage, timeout=500))
        data = loads((out / "stock.json").read_bytes())
        check(
            data["input"] == fingerprint(stock()) and output["status"] == "passed",
            "Stock replay failed",
        )
        checked = check_replay(data, stock(), controls)
        check(
            checked["status"] == "passed" and len(checked["seeded"]) == len(SEEDS),
            "Stock faults missed",
        )
        check(data["runs"] == checked["runs"], "Saved trace labels disagree")
        info["stock"] = {
            "controls": len(controls),
            "seeded": len(SEEDS),
            "versions": output["versions"],
        }
    with timed(info, "browser review"):
        info["browser"] = loads(
            call(
                ["node", "check_review.mjs", out / "review", out / "screens"],
                cwd=stage,
                timeout=360,
            )
        )


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--out", type=Path, required=True, help="New local evidence directory")
    args.add_argument(
        "--builder", type=Path, help="Existing Python with pinned setuptools and wheel"
    )
    opts = args.parse_args()
    out = opts.out.resolve()
    if out.exists() or out.is_relative_to(ROOT / "examples"):
        args.error("Choose a new output outside the packet directory")
    out.mkdir(parents=True)
    info = {
        "format": "local-rehearsal/1",
        "duration_ms": {},
        "locks": {
            str(name): digest(ROOT / name)
            for name in ["requirements.lock", "package-lock.json", "tools/build.lock"]
        },
    }
    check_source(info)
    with timed(info, "double wheel build"):
        info["wheel"] = build(out, builder=opts.builder)
    (ROOT / "work").mkdir(exist_ok=True)
    with TemporaryDirectory(dir=ROOT / "work", prefix="clean checkout ") as tmp:
        stage = Path(tmp)
        v = stage / "consumer"
        with timed(info, "clean install and bytecode"):
            python = install(v, out / WHEEL)
        with timed(info, "installed packet checks"):
            check_install(v, stage, info)
        with timed(info, "offline Node install"):
            provision_node(stage)
        cli = executable(v, "api-review")
        exercise_reports(stage, cli, out, info)
        exercise_readers(python, cli, stage, out, info)
    info["artifacts"] = {
        name: digest(out / name)
        for name in ("caller.json", "acceptance.json", "stock.json", "review/manifest.json",
                     "holdout/manifest.json", "boundaries/manifest.json")
    }
    info["status"] = "passed"
    save(out / "ci.json", info)
    print("Offline rehearsal passed.", flush=True)


if __name__ == "__main__":
    main()
