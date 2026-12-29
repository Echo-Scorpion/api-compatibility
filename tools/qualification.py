"""Acceptance checks for the frozen fictional suite. This is an external caller of the wheel."""

from collections import Counter
from pathlib import Path

from api_review import read_packet
from api_review.codec import encode, loads, PacketError
from api_review.evidence import fingerprint
from api_review.workflow import verified_entries
from tools.challenge import boundary_packets
from tools.holdout import assess_holdout, valid_packets

ROOT = Path(__file__).parents[1]
SIDES = ("previous", "proposed")


def expected_clients(name):
    # Derived in docs/verification.md. These refer to actual, named parsing profiles.
    validators = ("validated", "strict")
    if name == "04-decimal-string-lost":
        return [("previous", p, "response", "rejected", "/on_hand") for p in validators]
    if name == "held-string-on-v1":
        return [("previous", p, "response", "rejected", "/held") for p in validators]
    if name in ("06-two-directions", "preview-one-pack-paused"):
        return [("previous", p, "response", "rejected", "") for p in validators]
    if name == "05-strict-old-client":
        return [("previous", "strict", "response", "rejected", "/zone")]
    if name == "H03-1-forward":
        return [(s, "strict", "response", "rejected", "/zone") for s in SIDES]
    if name in ("13-js-integer-loss", "held-9007199254740993", "held-9007199254740992"):
        expected = [(s, p, "response", "rejected", "/held") for s in SIDES for p in validators]
        if name != "held-9007199254740992":
            expected.extend((s, "plain", "response", "altered", "/held") for s in SIDES)
        return expected
    return []


def compare_clients(entries):
    expected = Counter((n, *item) for n in entries for item in expected_clients(n))
    observed = Counter(
        (n, row["side"], row["profile"], row["boundary"], row["problem"], row["path"])
        for n, r in entries.items()
        for row in r["runtime"]
    )
    return {
        "expected": expected.total(),
        "confirmed": observed.total(),
        "missing": [list(k) for k in (expected - observed).elements()],
        "false_confirmed": [list(k) for k in (observed - expected).elements()],
    }


def structural(entries):
    affected = set()
    flagged = set()
    unclassified = []
    for name, r in entries.items():
        if r["decision"]["status"] == "invalid_example":
            continue
        affected.update((name, d) for d in r["decision"]["affected"])
        for signal in r["warnings"]:
            tag = signal["id"].split("-", 1)[0]
            direction = {"request": "server_request", "response": "client_response"}.get(tag)
            if direction is not None:
                flagged.add((name, direction))
            else:
                unclassified.append([name, signal["id"]])
    return {
        "wire_breaks": len(affected),
        "flagged_breaks": len(affected & flagged),
        "no_signal": [list(x) for x in sorted(affected - flagged)],
        "signals_without_this_packet_break": [list(x) for x in sorted(flagged - affected)],
        "other": unclassified,
    }


def _require(condition, reason):
    if not condition:
        raise PacketError(reason)


def _observed(r, side, profile):
    rows = r["evidence"]["sdk"]["observations"]
    result = [o for o in rows if o["side"] == side and o["profile"] == profile]
    _require(len(result) == 1, "Ambiguous SDK observation")
    return result[0]


def _qualify_group(entries, labels, packets):
    _require(entries.keys() == labels.keys() == packets.keys(), "Different case inventory")
    for name, r in entries.items():
        _require(
            r["input"] == fingerprint(packets[name].as_dict()), f"{name}: challenge input changed"
        )
        d = r["decision"]
        expectation = labels[name]
        outcome = d if isinstance(expectation, dict) else "+".join(d["affected"]) or d["status"]
        _require(encode(outcome) == encode(expectation), f"{name}: decision changed")
        _require(r["complete"], f"{name}: incomplete evidence {r['gaps']}")
        ev = r["evidence"]
        _require(
            ev["http"]["version"] == "0.23.1" and "1.46.0" in ev["diff"]["version"],
            f"{name}: unexpected OpenAPI or diff tool version",
        )
        sdk = ev["sdk"]
        for k, v in {
            "@hey-api/openapi-ts": "0.99.0",
            "typescript": "5.9.3",
            "zod": "4.6.7",
        }.items():
            _require(sdk["versions"].get(k) == v, f"{name}: expected {k} {v}")
        _require(
            len(sdk["observations"]) == 6 and set(sdk.get("typeChecks", {})) == set(SIDES),
            f"{name}: did not collect both SDK versions",
        )
        for s in SIDES:
            _require(
                _observed(r, s, "validated").get("direct", {}).get("outcome")
                in ("accepted", "rejected"),
                f"{name}: missing direct parser observation",
            )
        _require(
            set(d["affected"]) == {f["direction"] for f in r["wire"]}, f"{name}: missing witness"
        )
        for f in r["wire"] + r["runtime"] + r["rollback"]:
            _require(f.get("migration"), f"{name}: missing migration")
        _require(
            len(r["reproductions"]) == len(r["runtime"])
            and all(
                proof["status"] == "single_deletions_exhausted" for proof in r["reproductions"]
            ),
            f"{name}: unproved runtime reduction",
        )
    comparison = compare_clients(entries)
    _require(
        not (comparison["missing"] or comparison["false_confirmed"]),
        f"SDK attribution changed: {comparison}",
    )
    return {
        "packets": len(entries),
        "http_checks": 4 * len(entries),
        "sdk_replays": 6 * len(entries),
        "type_checks": 2 * len(entries),
        "clients": comparison,
        "runtime_reductions": {
            "exhausted": sum(len(r["reproductions"]) for r in entries.values()),
            "with_controls": sum(
                bool(p["controls"]) for r in entries.values() for p in r["reproductions"]
            ),
        },
        "structural": structural(entries),
    }


def qualify(examples, holdout, boundaries):
    rows = assess_holdout()
    _require(
        len(rows) == 24 and all(r["matched"] for r in rows), "Frozen contract challenge failed"
    )
    cases = {p.stem: loads(p.read_bytes()) for p in (ROOT / "expected").glob("*.json")}
    held = {r["case"]: r["expected"] for r in rows if r["expected"] != "invalid_schema"}
    control = {
        k: (
            "client_response"
            if k in ("preview-one-pack-paused", "held-string-on-v1")
            else "unknown"
            if k == "preview-policy-positive"
            else "compatible_example"
        )
        for k in boundary_packets()
    }
    supplied = {name: read_packet(ROOT / "examples" / name) for name in cases}
    report = {
        "format": "api-acceptance/1",
        "examples": _qualify_group(examples, cases, supplied),
        "holdout": _qualify_group(holdout, held, valid_packets()),
        "boundaries": _qualify_group(boundaries, control, boundary_packets()),
        "contract_challenge": rows,
    }
    required = examples["01-new-required-field"]
    types = required["evidence"]["sdk"]["typeChecks"]
    _require(
        types["previous"]["outcome"] == "compiled"
        and types["proposed"]["outcome"] == "diagnostic"
        and any("bin" in d["message"] for d in types["proposed"]["diagnostics"]),
        "Expected a missing-bin diagnostic on the regenerated call",
    )
    for s in SIDES:
        obs = _observed(required, s, "strict")
        _require(
            obs["request"]["outcome"] == ("sent" if s == "previous" else "rejected")
            and obs["response"]["isolated"] == (s == "proposed"),
            "Incorrect preflight isolation",
        )
    strict = examples["05-strict-old-client"]
    prior = _observed(strict, "previous", "validated")
    _require(
        "zone" in loads(prior["response"]["body"]) and "zone" not in loads(prior["direct"]["body"]),
        "The generated validator and the returned response no longer differ as expected",
    )
    _require(
        holdout["H04-1-reverse"]["decision"]["affected"] == ["client_response"]
        and all(
            o["response"]["outcome"] == "accepted"
            for o in holdout["H04-1-reverse"]["evidence"]["sdk"]["observations"]
        ),
        "OneOf overlap contrast changed",
    )
    _require(
        examples["14-client-first-lot"]["rollback"][0]["path"] == "/lot", "Lost rollback warning"
    )
    _require(examples["15-deprecated-operation"]["policy"], "Lost deprecation review")
    _require(
        "disjoint" in holdout["H04-1-reverse"]["rollout"]["forward"],
        "Overlapping alternatives need a contract repair",
    )
    before = examples["14-client-first-lot"]
    after = boundaries["lookup-lot-disabled"]
    _require(
        before["versions"] == after["versions"] and not after["rollback"],
        "Rollback control must keep both contracts fixed",
    )
    for profile in ("plain", "validated", "strict"):
        a, b = (_observed(r, "proposed", profile) for r in (before, after))
        _require(
            a["sourceHash"] == b["sourceHash"]
            and loads(a["request"]["body"]) == {"part": "0007", "lot": "B"}
            and loads(b["request"]["body"]) == {"part": "0007"},
            "A same-build rollback did not disable lot emission",
        )
        for side in SIDES:
            o = _observed(boundaries["held-string-v2"], side, profile)
            _require(
                o["request"]["path"] == "/v2/lookup"
                and loads(o["response"]["body"])["held"] == "9007199254740993",
                "Versioned client did not preserve the exact integer string",
            )
    for value in (0, 1):
        fixed = boundaries[f"disjoint-held-{value}"]
        _require(
            all(fixed["decision"]["checks"].values())
            and loads(fixed["sample"]["response"])["held"] == value,
            "Disjoint repair must preserve both values",
        )
    report["migration_checks"] = {
        "lot_disabled_same_build_profiles": 3,
        "legacy_type_change": "client_response",
        "exact_versioned_profiles": 6,
        "overlap_repaired_values": [0, 1],
    }
    for i in (9007199254740991, 9007199254740992, 9007199254740993):
        entry = boundaries[f"held-{i}"]
        for side in SIDES:
            body = _observed(entry, side, "plain")["response"]["body"]
            _require(
                loads(body)["held"] == min(i, 9007199254740992), "Unexpected JS integer boundary"
            )
    return report


def verify_qualification(root):
    return qualify(
        *(verified_entries(Path(root) / key) for key in ("review", "holdout", "boundaries"))
    )
