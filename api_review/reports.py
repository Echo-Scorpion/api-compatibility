"""Join evidence without using runtime or policy observations to rewrite a wire verdict."""

from copy import deepcopy
from importlib.metadata import version
from itertools import product
import platform

from .codec import loads, encode, PacketError
from .evidence import CHANNELS, fingerprint
from .captures import validated, SIDES, PROFILES
from .packet import Packet, evaluate, deployment_matrix
from .reductions import reductions, link_reductions
from .witness import diagnose, pointer


def difference(source, received, trail=()):
    """Locate a first changed value. In particular, never round expected JS numbers."""
    if isinstance(source, dict) and isinstance(received, dict):
        for k in sorted(source.keys() | received.keys()):
            if k not in source or k not in received:
                return pointer(trail + (k,))
            path = difference(source[k], received[k], trail + (k,))
            if path is not None:
                return path
    elif isinstance(source, list) and isinstance(received, list):
        if len(source) != len(received):
            return pointer(trail)
        for i, (a, b) in enumerate(zip(source, received, strict=True)):
            path = difference(a, b, trail + (i,))
            if path is not None:
                return path
    elif isinstance(source, bool) != isinstance(received, bool) or source != received:
        return pointer(trail)
    return None


def _runtime(packet, versions, sdk, decision, profiles=PROFILES):
    seen = set()
    findings = []
    gaps = []
    if sdk["status"] != "observed":
        return findings, gaps
    for obs in sdk.get("observations", []):
        side, profile = obs.get("side"), obs.get("profile")
        seen.add((side, profile))
        if obs.get("unavailable"):
            gaps.append(f"{side} {profile}: {obs['unavailable']}")
            continue
        for kind in ("request", "response"):
            evidence = obs.get(kind, {})
            outcome = evidence.get("outcome")
            expected = packet.sample[kind]
            # A broken origin is invalid evidence. A regenerated client refusing
            # an obsolete body is a migration observation, not a deployed failure.
            eligible = decision["status"] != "invalid_example" and (
                kind == "response" or side == "previous" or decision["checks"]["new_request"]
            )
            finding = {
                "side": side,
                "profile": profile,
                "sourceHash": obs["sourceHash"],
                "version": sdk.get("versions", {}).get(
                    side, getattr(packet, side)["info"]["version"]
                ),
                "boundary": kind,
                "witness": encode(expected),
                "received": evidence.get("body"),
                "isolated": bool(evidence.get("isolated")),
            }
            if outcome == "rejected" and evidence.get("issues"):
                issue = evidence["issues"][0]
                path = issue.get("path", [])
                if issue.get("keys"):
                    path = [*path, issue["keys"][0]]
                finding.update(
                    problem="rejected",
                    code=issue["code"],
                    path=pointer(path),
                    reason=issue["message"],
                    migration="Keep the supported payload until the target SDK accepts a tested replacement.",
                )
                if issue["code"] == "too_big":
                    finding["migration"] = (
                        "Bound integers to the supported range or introduce a versioned, exact string representation."
                    )
            elif outcome == ("sent" if kind == "request" else "accepted") and "body" in evidence:
                try:
                    got = loads(evidence["body"])
                except (TypeError, PacketError):
                    gaps.append(f"{side} {profile}: unreadable {kind} capture")
                    continue
                path = difference(expected, got)
                if kind == "request" and (
                    evidence.get("method") != "POST"
                    or evidence.get("path") != versions[SIDES.index(side)].path
                ):
                    path = "/request-target"
                if path is None:
                    continue
                finding.update(
                    problem="altered",
                    path=path,
                    reason="The value or destination changed during serialization or parsing.",
                    migration="Preserve exact values and field presence. Use versioned decimal strings for unsafe integers.",
                )
            else:
                gaps.append(f"{side} {profile}: missing {kind} observation")
                continue
            if eligible:
                findings.append(finding)
    missing = sorted(set(product(SIDES, profiles)) - seen)
    gaps.extend(f"{s} {p}: SDK coverage missing" for s, p in missing)
    return findings, gaps


def _changes(packet, diff, versions):
    if diff["status"] != "observed":
        return []
    name = packet.sample["operation"]
    paths = {op.path for op in versions}
    notes = []
    for row in diff.get("changes", []):
        if row.get("level", 0) < 2:
            continue
        if row.get("operationId") and row["operationId"] != name:
            continue
        if row.get("path") and row["path"] not in paths:
            continue
        notes.append(
            {
                "id": row["id"],
                "fingerprint": row.get("fingerprint", row["text"]),
                "text": row["text"],
                "level": row["level"],
                "location": {
                    k: row[k]
                    for k in ("operationId", "path", "baseSource", "revisionSource")
                    if k in row
                },
                "next": "Review the matching wire witness or add a packet exercising this change. Check both rollout orders.",
            }
        )
    return notes


def connect(entries):
    """Link related warnings only across identical documents and operations."""
    link_reductions(entries)
    index = {}

    def pair(r):
        return (r["decision"]["operation"], *(r["versions"][s]["sha256"] for s in SIDES))

    def signal(r, row):
        return (*pair(r), row["id"], row["fingerprint"])

    for name, report in entries.items():
        for row in report["warnings"]:
            direction = {"request": "server_request", "response": "client_response"}.get(
                row["id"].split("-", 1)[0]
            )
            findings = [w for w in report["wire"] if w["direction"] == direction]
            if not findings:
                continue
            # Avoid attributing a different field's failure when several rules have the same ID.
            if sum(w["id"] == row["id"] for w in report["warnings"]) > 1:
                leaves = [
                    w["path"].split("/")[-1].replace("~1", "/").replace("~0", "~") for w in findings
                ]
                if not any(leaf and f"`{leaf}`" in row["text"] for leaf in leaves):
                    continue
            index.setdefault(signal(report, row), []).append(name)
    for name, report in entries.items():
        for row in report["warnings"]:
            row["related"] = sorted(set(index.get(signal(report, row), [])) - {name})
    return entries


def rollout_notes(wire, rollback, invalid, runtime):
    forward = "Rehearse the old client against the candidate, then a small cohort of new clients. Check both directions before expanding."
    if invalid:
        forward = "Repair the invalid origin and replay the previous client with the proposed server before drawing a conclusion."
    elif wire:
        steps = list(dict.fromkeys(row["migration"] for row in wire))
        forward = " ".join(steps)
        if len({row["direction"] for row in wire}) > 1:
            forward = "Keep both versions available until both directions work. " + forward
    elif runtime:
        forward = "Hold the affected profiles. " + runtime[0]["migration"]
    reverse = " ".join(dict.fromkeys(row["migration"] for row in rollback))
    if not reverse:
        reverse = "Recheck a valid new-client request and an old-server reply. Retain the previous reader and payload until both pass."
    return {"forward": forward, "rollback": reverse}


def review(packet: Packet, *, evidence=None, policies=()):
    """Pure review of one packet and optional evidence from collect()."""
    versions, decision = evaluate(packet)
    wire, invalid = diagnose(packet, versions, decision)
    ev = validated(packet, evidence)
    identity = fingerprint(packet.as_dict())
    gaps = [
        f"{k}: {ev[k].get('reason', 'unverified')}"
        for k in CHANNELS
        if ev[k].get("status") != "observed"
    ]
    if ev["http"].get("status") == "observed" and ev["http"].get("checks") != decision["checks"]:
        gaps.append("OpenAPI and body checks disagree. Inspect the HTTP evidence.")
    if ev["diff"].get("status") == "observed" and not ev["diff"].get("pair"):
        gaps.append("diff: missing contract pair identity")
    for k in CHANNELS:
        channel = ev[k]
        if channel.get("status") == "observed" and (
            not channel.get("tool") or not channel.get("versions" if k == "sdk" else "version")
        ):
            gaps.append(f"{k}: missing tool identity or version")
    runtime, missing = _runtime(packet, versions, ev["sdk"], decision)
    gaps.extend(f"sdk: {problem}" for problem in missing)
    for name, client in ev.get("clients", {}).items():
        if client.get("status") != "observed":
            gaps.append(f"{name}: {client.get('reason', 'missing execution')}")
            continue
        extra, missing = _runtime(packet, versions, client, decision, (name,))
        runtime.extend(extra)
        gaps.extend(missing)
    for f in runtime:
        matching = next(
            (
                w
                for w in wire
                if w["path"] == f["path"]
                and w["direction"]
                == ("client_response" if f["boundary"] == "response" else "server_request")
            ),
            None,
        )
        if matching:
            f["migration"] = matching["migration"]
    warnings = _changes(packet, ev["diff"], versions)
    policy = []
    if versions[1].manual:
        policy.append(
            "The proposed operation requires a business-policy decision. Record the owner and the approved rule."
        )
    if versions[0].path != versions[1].path:
        policy.append("The route changed. Keep the previous route until old clients have migrated.")
    if versions[1].deprecated:
        policy.append(
            "Deprecated operation. Name a replacement and owner, notify each supported consumer, and retire only after migration and rollback evidence."
        )
    elif versions[0].deprecated:
        policy.append(
            "Deprecation was removed. Confirm the continued support window with the owner."
        )
    for rule in policies:
        note = rule(deepcopy(packet))
        if note:
            policy.append(str(note))
    deployments, reverse_result = deployment_matrix(decision, versions)
    reverse = Packet(packet.proposed, packet.previous, packet.sample)
    rollback, _ = diagnose(reverse, versions[::-1], reverse_result)
    if invalid:
        action = "repair"
    elif wire or runtime:
        action = "hold"
    elif policy or gaps or warnings or any(d["status"] == "breaking_example" for d in deployments):
        action = "review"
    else:
        action = "pass_example"
    return {
        "format": "api-review/1",
        "input": identity,
        "environment": {"python": platform.python_version(), "jsonschema": version("jsonschema")},
        "versions": {
            s: {
                "version": getattr(packet, s)["info"]["version"],
                "sha256": fingerprint(getattr(packet, s)),
                "path": v.path,
                "deprecated": v.deprecated,
            }
            for s, v in zip(SIDES, versions, strict=True)
        },
        "decision": decision,
        "action": action,
        "complete": not gaps,
        "gaps": gaps,
        "invalid": invalid,
        "wire": wire,
        "policy": policy,
        "warnings": warnings,
        "runtime": runtime,
        "reproductions": reductions(packet, versions, runtime),
        "evidence": ev,
        "deployments": deployments,
        "rollback": rollback,
        "rollout": rollout_notes(wire, rollback, invalid, runtime),
        "sample": {k: encode(v) for k, v in packet.sample.items() if k != "operation"},
    }
