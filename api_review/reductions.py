"""Support a runtime reduction claim only with the same consumer and a real control."""

from collections import defaultdict
from copy import deepcopy

from .captures import PROFILES
from .codec import encode, loads
from .evidence import fingerprint
from .packet import Validator
from .witness import _without_field


def _candidates(packet, versions, boundary, limit=256):
    source = versions[0].request if boundary == "request" else versions[1].response
    valid = Validator(source).is_valid
    inputs = set()
    checked = 0
    for value in _without_field(packet.sample[boundary]):
        if checked == limit:
            break
        checked += 1
        if valid(value):
            sample = {**packet.sample, boundary: value}
            inputs.add(fingerprint({**packet.as_dict(), "sample": sample}))
    else:
        return {"checked": checked, "bounded": False, "candidate_inputs": sorted(inputs)}
    return {"checked": checked, "bounded": True, "candidate_inputs": sorted(inputs)}


def _resolve(proof, passed, smaller):
    proof["controls"] = sorted(passed.values())
    proof["smaller"] = sorted(smaller)
    if smaller:
        proof["status"] = "smaller_failure"
        proof["explanation"] = "A smaller example produced the same failure in this client."
    elif proof["bounded"]:
        proof["status"] = "bounded"
        proof["explanation"] = "Deletion limit reached. This is the recorded input."
    elif set(proof["candidate_inputs"]) - passed.keys():
        proof["status"] = "needs_replay"
        proof["explanation"] = (
            "Replay the smaller valid inputs with this client before claiming a minimal failure."
        )
    else:
        proof["status"] = "single_deletions_exhausted"
        proof["explanation"] = (
            "Every valid single deletion passed in this client."
            if passed
            else "No single deletion keeps the producer valid."
        )


def reductions(packet, versions, findings):
    """A proof per finding, in the same order. A solo review has no neighboring runs."""
    plans = {}
    result = []
    for item in findings:
        kind = item["boundary"]
        if kind not in plans:
            plans[kind] = _candidates(packet, versions, kind)
        proof = deepcopy(plans[kind])
        _resolve(proof, {}, [])
        result.append(proof)
    return result


def _capture(report, item):
    ev = report["evidence"]
    profile = item["profile"]
    provider = ev["sdk"] if profile in PROFILES else ev.get("clients", {}).get(profile, {})
    identity = (provider.get("tool"), provider.get("versions"), provider.get("adapter"))
    for row in provider.get("observations", []):
        if (
            row["side"] == item["side"]
            and row["profile"] == profile
            and row.get("sourceHash") == item["sourceHash"]
            and not row.get("unavailable")
        ):
            return identity, row
    return None, None


def _outcome(report, candidate, item):
    original, before = _capture(report, item)
    identity, after = _capture(candidate, item)
    if not before or not after or original != identity:
        return None
    kind = item["boundary"]
    if kind == "response" and (
        before["request"] != after["request"]
        or before["response"]["isolated"] != after["response"]["isolated"]
    ):
        return None
    fields = ("side", "profile", "boundary", "sourceHash", "problem", "path", "code")
    if any(all(f.get(k) == item.get(k) for k in fields) for f in candidate["runtime"]):
        return "smaller"
    detail = after[kind]
    if kind == "request" and (
        detail.get("method") != "POST"
        or detail.get("path") != candidate["versions"][item["side"]]["path"]
    ):
        return None
    if (
        detail["outcome"] in ("accepted", "sent")
        and encode(loads(detail["body"])) == candidate["sample"][kind]
    ):
        return "control"
    return None


def link_reductions(entries):
    lookup = defaultdict(list)
    for name, r in sorted(entries.items()):
        if not r["invalid"]:
            lookup[r["input"]].append(name)
    for r in entries.values():
        for item, proof in zip(r["runtime"], r["reproductions"], strict=True):
            passed = {}
            smaller = []
            for key in proof["candidate_inputs"]:
                for name in lookup.get(key, ()):
                    observed = _outcome(r, entries[name], item)
                    if observed == "smaller":
                        smaller.append(name)
                    elif observed == "control":
                        passed.setdefault(key, name)
            _resolve(proof, passed, smaller)
