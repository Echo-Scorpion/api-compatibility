"""Validate provider results before using them to establish a client failure."""

from collections import Counter
from copy import deepcopy
import re

from .codec import PacketError, encode, loads
from .evidence import CHANNELS, bundle, fingerprint, unavailable

SIDES = ("previous", "proposed")
PROFILES = ("plain", "validated", "strict")


def _text(x):
    return isinstance(x, str) and bool(x.strip())


def _digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def _compiled(check):
    if not isinstance(check, dict):
        return False
    diagnostics = check.get("diagnostics")
    return (
        isinstance(diagnostics, list)
        and check.get("outcome") == ("diagnostic" if diagnostics else "compiled")
        and all(
            isinstance(d, dict) and type(d.get("code")) is int and _text(d.get("message"))
            for d in diagnostics
        )
    )


def _issue(issue):
    if (
        not isinstance(issue, dict)
        or not _text(issue.get("code"))
        or not _text(issue.get("message"))
    ):
        return False
    path, keys = issue.get("path"), issue.get("keys", [])
    return (
        isinstance(path, list)
        and all(type(i) in (int, str) for i in path)
        and isinstance(keys, list)
        and all(isinstance(k, str) for k in keys)
    )


def _detail(kind, observation):
    if not isinstance(observation, dict):
        return False
    if observation.get("outcome") == "rejected":
        issues = observation.get("issues")
        return (
            isinstance(issues, list)
            and len(issues) > 0
            and all(map(_issue, issues))
            and "body" not in observation
        )
    expected = "sent" if kind == "request" else "accepted"
    if observation.get("outcome") != expected or not isinstance(observation.get("body"), str):
        return False
    if kind == "request" and (
        not _text(observation.get("method")) or not _text(observation.get("path"))
    ):
        return False
    try:
        encode(loads(observation["body"]))
    except (PacketError, RecursionError):
        return False
    return not observation.get("issues")


def _invalid(obs):
    if obs.get("unavailable"):
        return str(obs["unavailable"])
    if not _digest(obs.get("sourceHash")):
        return "Missing generated source identity"
    for k in ("request", "response"):
        if not _detail(k, obs.get(k)):
            return f"Missing or malformed {k} observation"
    if obs["response"].get("isolated") is not (obs["request"]["outcome"] == "rejected"):
        return "Request outcome and isolated replay marker disagree"
    if "direct" in obs and not _detail("response", obs["direct"]):
        return "Malformed direct parser observation"
    return None


def _sdk(sdk, packet, profiles=PROFILES):
    if sdk.get("input") != fingerprint(packet.as_dict()) or sdk.get("documents") != [
        fingerprint(packet.previous),
        fingerprint(packet.proposed),
    ]:
        return unavailable("SDK capture has missing or stale input identity. Recollect.", "stale")
    versions = sdk.get("versions")
    if (
        not _text(sdk.get("tool"))
        or not isinstance(versions, dict)
        or not versions
        or not all(map(_text, versions.values()))
    ):
        return unavailable("Missing SDK tool identity or versions. Recollect.")
    generated = sdk["tool"] == "@hey-api/openapi-ts"
    if generated and (
        not _digest(sdk.get("adapter"))
        or not {"node", "typescript", "zod", sdk["tool"]}.issubset(versions)
    ):
        return unavailable("Missing generator adapter identity or tool versions. Recollect.")
    if generated or "typeChecks" in sdk:
        checks = sdk.get("typeChecks")
        if (
            not isinstance(checks, dict)
            or set(checks) != set(SIDES)
            or not all(map(_compiled, checks.values()))
        ):
            return unavailable("Incomplete or inconsistent TypeScript diagnostics. Recollect.")
    observations = sdk.get("observations")
    if not isinstance(observations, list) or not all(
        isinstance(x, dict) and x.get("side") in SIDES and x.get("profile") in profiles
        for x in observations
    ):
        return unavailable("Unknown SDK observation identity or format")
    pairs = Counter((o["side"], o["profile"]) for o in observations)
    valid = []
    for (side, profile), count in pairs.items():
        entry = next(x for x in observations if (x["side"], x["profile"]) == (side, profile))
        problem = "Duplicate SDK identity" if count > 1 else _invalid(entry)
        if generated and profile == "validated" and not problem and "direct" not in entry:
            problem = "Missing direct parser observation"
        valid.append(
            {"side": side, "profile": profile, "unavailable": problem} if problem else entry
        )
    return {**sdk, "observations": valid}


def _name(name):
    if (
        not isinstance(name, str)
        or name in PROFILES
        or not re.fullmatch(r"[a-z][a-z0-9._-]{0,63}", name)
    ):
        raise PacketError("Choose a distinct lower-case client name")
    return name


def observe_client(packet, observer, *, name, versions, evidence=None):
    """Add a named local client. The callback receives each side and a private packet copy."""
    name = _name(name)
    packet.versions()
    if (
        not isinstance(versions, dict)
        or set(versions) != set(SIDES)
        or not all(map(_text, versions.values()))
    ):
        raise PacketError("Identify both client versions")
    ev = validated(packet, evidence)
    clients = ev.setdefault("clients", {})
    if name in clients:
        raise PacketError(f"Duplicate client {name}")
    rows = []
    for side in SIDES:
        try:
            row = observer(side, deepcopy(packet))
            if not isinstance(row, dict):
                raise PacketError("Expected an observation object")
            row = loads(encode(row))
        except Exception as e:
            row = {
                "unavailable": f"Observer raised {type(e).__name__}. Inspect the local client and rerun."
            }
        rows.append({**row, "side": side, "profile": name})
    clients[name] = {
        "status": "observed",
        "input": ev["input"],
        "tool": name,
        "documents": [fingerprint(packet.previous), fingerprint(packet.proposed)],
        "versions": dict(versions),
        "observations": rows,
    }
    return ev


def validated(packet, evidence):
    if evidence is None:
        return bundle(packet)
    if not isinstance(evidence, dict):
        raise PacketError("Expected a saved evidence object")
    key = fingerprint(packet.as_dict())
    if evidence.get("input") != key:
        return bundle(
            packet,
            **{
                k: unavailable("Packet has changed. Recollect evidence.", "stale") for k in CHANNELS
            },
        )
    ev = bundle(packet, **{k: deepcopy(evidence[k]) for k in CHANNELS if k in evidence})
    if "clients" in evidence:
        if not isinstance(evidence["clients"], dict):
            raise PacketError("Expected named clients")
        ev["clients"] = {}
        for name, value in sorted(evidence["clients"].items()):
            _name(name)
            if isinstance(value, dict) and value.get("status") in (
                "stale",
                "unsupported",
                "unavailable",
            ):
                ev["clients"][name] = unavailable(
                    value.get("reason", "Missing observation"), value["status"]
                )
                continue
            if (
                not isinstance(value, dict)
                or value.get("tool") != name
                or value.get("status") != "observed"
                or not isinstance(value.get("versions"), dict)
                or set(value["versions"]) != set(SIDES)
            ):
                raise PacketError(f"Invalid evidence for client {name}")
            ev["clients"][name] = _sdk(deepcopy(value), packet, (name,))
    for k in CHANNELS:
        c = ev[k]
        if not isinstance(c, dict) or c.get("status") not in (
            "observed",
            "unsupported",
            "unavailable",
            "stale",
        ):
            ev[k] = unavailable(f"Invalid {k} evidence")
            continue
        if c["status"] != "observed":
            ev[k] = unavailable(c.get("reason", "No observation"), c["status"])
            continue
        if any(key in c and not _text(c[key]) for key in ("tool", "version")):
            ev[k] = unavailable("Invalid provider identity or version")
            continue
        if k != "sdk" and "observations" in c:
            ev[k] = unavailable("Client observations belong to a separate channel")
            continue
        if k == "sdk":
            ev[k] = _sdk(c, packet)
        elif k == "http":
            if c.get("input") != key:
                ev[k] = unavailable("Missing or stale HTTP input identity. Recollect.", "stale")
            elif not isinstance(c.get("checks"), dict) or not all(
                type(value) is bool for value in c["checks"].values()
            ):
                ev[k] = unavailable("Malformed HTTP validation result")
        elif k == "diff":
            changes = c.get("changes")
            if "pair" in c and c["pair"] != fingerprint([packet.previous, packet.proposed]):
                ev[k] = unavailable("Structural evidence is for another pair. Recollect.", "stale")
            elif not isinstance(changes, list) or not all(
                isinstance(row, dict)
                and _text(row.get("id"))
                and _text(row.get("text"))
                and ("fingerprint" not in row or _text(row["fingerprint"]))
                and isinstance(row.get("operationId", ""), str)
                and type(row.get("level")) is int
                and row["level"] in (1, 2, 3)
                and isinstance(row.get("path", ""), str)
                for row in changes
            ):
                ev[k] = unavailable("Malformed structural change. Recollect.")
    return ev
