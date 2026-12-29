"""Independent expectations for exact stock reads and their first visible commits."""

from pathlib import Path
import re
import subprocess
from typing import NamedTuple

from .codec import PacketError, encode, loads
from .evidence import _tool_error, fingerprint, run_node


def stock():
    return loads((Path(__file__).parent / "fixtures/stock.json").read_bytes())


# These expectations are kept out of the browser. The driver receives just the fault names.
class Fault(NamedTuple):
    stage: str
    step: int | str | None
    actual: list | dict


_OLD = ["9007199254740992", "294"]
_NOW = ["9007199254740993", "301"]
_INITIAL = {"part": "0007", "on_hand": "316.00", "held": 22, "revision": _OLD[0]}
_CURRENT = {"part": "0007", "on_hand": "323.00", "held": 22, "revision": _NOW[0], "bin": None}
SEEDS = {
    "round-revision": Fault("decoded", "current", {**_CURRENT, "revision": _OLD[0]}),
    "missing-as-null": Fault("decoded", "initial", {**_INITIAL, "bin": None}),
    "null-as-missing": Fault(
        "decoded", "current", {k: v for k, v in _CURRENT.items() if k != "bin"}
    ),
    "wrong-held": Fault("decoded", "current", {**_CURRENT, "held": 23}),
    "wrong-available": Fault(
        "values",
        "current",
        {"part": "0007", "presence": "null", "revision": _NOW[0], "available": "22"},
    ),
    "flash-cached": Fault("commits", 4, ["return A4", "A", "current", *_OLD]),
    "stale-frame": Fault("frames", 4, ["return A4", "A", "loading", "", "294"]),
    "cleanup": Fault("commits", 5, ["B3 cleanup", "A", "cleanup", "", ""]),
    "accept-same-key": Fault("commits", 6, ["A2 late reply", "A", "current", *_OLD]),
    "accept-wrong-key": Fault("commits", 8, ["B3 late reply", "A", "current", "9", "8"]),
    "late-error": Fault("commits", 9, ["B3 late failure", "A", "error", "", ""]),
    "late-cleanup": Fault("commits", 10, ["A2 late cleanup", "A", "cleanup", "", ""]),
    "accept-extra": Fault("commits", 11, ["A5 incompatible", "A", "current", *_NOW]),
    "wrong-item": Fault("commits", 13, ["A7 wrong item", "A", "current", "9", "8"]),
    "retain-revoked": Fault("commits", 15, ["access revoked", "A", "current", *_NOW]),
    "torn-write": Fault("interrupted", None, {**_INITIAL, "revision": _NOW[0]}),
    "mixed-restoration": Fault("restored", None, {**_CURRENT, "on_hand": "316.00"}),
    "restart-revoked": Fault(
        "restart_commits", 0, ["restart without access", "A", "current", *_NOW]
    ),
    "restart-cached": Fault("restart_commits", 1, ["restart", "A", "current", *_OLD]),
    "restart-frame": Fault("restart_frames", 1, ["restart", "A", "current", *_OLD]),
}


def _first(stage, expected, actual, step=None):
    if encode(expected) != encode(actual):
        return dict(stage=stage, step=step, problem="mismatch", expected=expected, actual=actual)
    return None


def compare_trace(fixture, trace, *, extended=False):
    """Compare observations in causal order. Never let a corrected last value erase a fault."""
    stages = {"decoded": fixture["inputs"]}
    if extended:
        stages["values"] = fixture["expect"]
    stages["display"] = fixture["commits"]
    if extended:
        stages["interrupted"] = fixture["inputs"]["initial"]
    stages["restored"] = fixture["inputs"]["current"]
    if extended:
        recovered = [
            "restart",
            "A",
            "current",
            fixture["expect"]["current"]["revision"],
            fixture["expect"]["current"]["available"],
        ]
        stages["restart"] = [["restart without access", "A", "revoked", "", ""], recovered]
        stages["reopened"] = recovered
    for stage, expected in stages.items():
        if stage in ("display", "restart"):
            streams = (
                ("commits", "frames")
                if stage == "display"
                else ("restart_commits", "restart_frames")
            )
            for key in streams:
                if not isinstance(trace.get(key), list):
                    return dict(stage=key, problem="missing", step=None)
            for i, want in enumerate(expected):
                for key in streams:
                    if i >= len(trace[key]):
                        return dict(stage=key, problem="length", step=i)
                    if error := _first(key, want, trace[key][i], i):
                        return error
            for key in streams:
                if len(trace[key]) != len(expected):
                    return dict(stage=key, problem="length", step=len(expected))
            continue
        if stage not in trace:
            return dict(stage=stage, problem="missing", step=None)
        actual = trace[stage]
        if stage in {"decoded", "values"} and isinstance(actual, dict):
            for name in ("initial", "other", "current"):
                if error := _first(stage, expected[name], actual.get(name), name):
                    return error
            if error := _first(stage, expected, actual):
                return error
        elif error := _first(stage, expected, actual):
            return error
    return None


def check_replay(observation, fixture, names):
    versions = observation.get("versions")
    if not isinstance(versions, dict) or any(
        not isinstance(versions.get(k), str) or not versions[k].strip()
        for k in ("browser", "react", "playwright", "node")
    ):
        raise PacketError("Missing runtime versions for the browser replay")
    runs = observation.get("runs")
    keys = [*names, *SEEDS]
    if not isinstance(runs, dict) or sorted(runs) != sorted(keys) or len(keys) != len(set(keys)):
        raise PacketError("Replay coverage differs from the requested controls")
    unexpected = []
    checked = {}
    streams = {
        "commits": len(fixture["commits"]),
        "frames": len(fixture["commits"]),
        "restart_commits": 2,
        "restart_frames": 2,
    }
    required = {"decoded", "values", "interrupted", "restored", "reopened", *streams}
    for name in keys:
        trace = runs[name]
        if (
            not isinstance(trace, dict)
            or not required.issubset(trace)
            or not all(
                isinstance(trace[k], list)
                and len(trace[k]) >= size
                and all(
                    isinstance(row, list) and len(row) == 5 and all(isinstance(v, str) for v in row)
                    for row in trace[k]
                )
                for k, size in streams.items()
            )
        ):
            raise PacketError(f"Incomplete observations in {name}")
        diff = compare_trace(fixture, trace, extended=True)
        target = SEEDS.get(name)
        ok = (
            diff is None
            if target is None
            else (
                diff is not None
                and diff["problem"] == "mismatch"
                and (diff["stage"], diff["step"]) == (target.stage, target.step)
                and encode(diff["actual"]) == encode(target.actual)
            )
        )
        if not ok:
            unexpected.append(name)
        checked[name] = {**trace, "first_difference": diff, "matched": ok}
    return {
        "format": "stock-results/2",
        "input": fingerprint(fixture),
        "status": "failed" if unexpected else "passed",
        "unexpected": unexpected,
        "controls": list(names),
        "seeded": list(SEEDS),
        "runs": checked,
        "versions": versions,
    }


def _routes(peer, fixture):
    if (
        not isinstance(peer, dict)
        or peer.get("format") != "stock-serializers/1"
        or peer.get("input") != fingerprint(fixture)
        or peer.get("status") != "passed"
        or not isinstance(peer.get("packages"), dict)
        or len(peer["packages"]) != 2
        or not isinstance(peer.get("routes"), list)
    ):
        raise PacketError("Missing, failed or stale serializer observations")
    if not isinstance(peer.get("frame_sets"), dict):
        raise PacketError("Missing serializer frame identities")
    hashes = [peer.get("template"), *peer["frame_sets"].values()]
    for key, artifacts in peer["packages"].items():
        if (
            not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", key)
            or not isinstance(artifacts, dict)
            or set(artifacts) != {"wheel", "typescript"}
        ):
            raise PacketError("Unexpected serializer package identity")
        hashes.extend(artifacts.values())
    if not all(isinstance(h, str) and re.fullmatch("[0-9a-f]{64}", h) for h in hashes):
        raise PacketError("Missing serializer artifact or frame identity")
    clients = {f"{kind}-{v}" for kind in ("py", "ts") for v in peer["packages"]}
    want = {f"{a}-to-{b}" for a in clients for b in clients}
    if set(peer.get("frame_sets", {})) != clients or len(peer["routes"]) != len(want):
        raise PacketError("Incomplete cross-version serializer capture")
    for route in peer["routes"]:
        if (
            not isinstance(route, dict)
            or route.get("name") not in want
            or route.get("replay_rejected") is not True
            or route.get("differences") != []
            or not isinstance(route.get("decoded"), dict)
        ):
            raise PacketError("Duplicate, failed or malformed serializer route")
        want.remove(route["name"])
        yield route


def replay(*, tools_dir=".", node="node", peer=None):
    fixture = stock()
    controls = {"json": fixture["inputs"], "columns-v1": fixture["inputs"]}
    if peer is not None:
        for route in _routes(peer, fixture):
            name = "peer/" + route["name"]
            controls[name] = route["decoded"]
    try:
        observed = run_node(
            "replay.mjs",
            {"controls": controls, "seeds": list(SEEDS)},
            tools_dir=tools_dir,
            node=node,
        )
        result = check_replay(observed, fixture, controls)
        result["peer"] = (
            {"status": "observed", "input": fingerprint(peer)}
            if peer is not None
            else {
                "status": "unavailable",
                "reason": "No optional cross-version serializer capture supplied.",
            }
        )
        return result
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        return _tool_error(exc)
