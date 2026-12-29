"""Frozen, independently labelled compatibility mutations. Never imported by the product."""

from copy import deepcopy
from pathlib import Path

from api_review import Packet, PacketError, assess
from api_review.codec import loads


def mutations():
    data = loads((Path(__file__).parents[1] / "tests/fixtures/heldout.json").read_bytes())
    for change in data["mutations"]:
        control = data["control"]
        candidate = deepcopy(control)
        op = candidate["paths"]["/lookup"]["post"]
        body = op["requestBody"] if change["target"] == "request" else op["responses"]["200"]
        node = body["content"]["application/json"]["schema"]
        for part in change["path"][:-1]:
            node = node[part]
        node[change["path"][-1]] = change["value"]
        for i, test in enumerate(change["cases"], 1):
            sample = {k: test.get(k, v) for k, v in data["sample"].items()}
            for label, old, new in [
                ("forward", control, candidate),
                ("reverse", candidate, control),
            ]:
                yield f"{change['id']}-{i}-{label}", Packet(old, new, sample), test[label]


def assess_holdout():
    outcomes = []
    for name, packet, expected in mutations():
        try:
            r = assess(**packet.as_dict())
            result = "+".join(r["affected"]) or r["status"]
        except PacketError as e:
            if "invalid schema" not in str(e):
                raise
            result = "invalid_schema"
        outcomes.append(
            dict(case=name, expected=expected, result=result, matched=result == expected)
        )
    return outcomes


def valid_packets():
    return {k: p for k, p, want in mutations() if want != "invalid_schema"}
