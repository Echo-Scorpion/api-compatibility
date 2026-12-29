"""Controlled neighbors for real generated SDKs, rerun by the clean installation proof."""

from copy import deepcopy
from pathlib import Path

from api_review import read_packet
from tools.holdout import valid_packets

ROOT = Path(__file__).parents[1]


def boundary_packets():
    def original(n):
        return read_packet(next((ROOT / "examples").glob(f"{n:02}-*")))

    cases = {}
    for value in (9007199254740991, 9007199254740992, 9007199254740993):
        packet = original(13)
        packet.sample["response"]["held"] = value
        cases[f"held-{value}"] = packet
    reply = original(6)
    reply.sample["request"]["packs"] = 1
    cases["preview-one-pack-paused"] = reply
    fixed = deepcopy(reply)
    fixed.sample["response"] = {"kind": "review", "reason": "hold"}
    cases["preview-one-pack-review"] = fixed
    positive = original(10)
    positive.sample["request"]["packs"] = 1
    cases["preview-policy-positive"] = positive

    # Replay the client-first change with the same SDK and emission disabled.
    without_lot = original(14)
    del without_lot.sample["request"]["lot"]
    cases["lookup-lot-disabled"] = without_lot

    # Changing the type on the old route is a break. A separately versioned
    # pair can use exact strings without silently changing an existing reader.
    mixed = original(13)
    mixed.sample["response"]["held"] = str(mixed.sample["response"]["held"])

    def use_string(document):
        response = document["paths"]["/lookup"]["post"]["responses"]["200"]
        response["content"]["application/json"]["schema"]["properties"]["held"] = {"type": "string"}

    use_string(mixed.proposed)
    cases["held-string-on-v1"] = mixed
    exact = deepcopy(mixed)
    use_string(exact.previous)
    for doc, version in ((exact.previous, "2.0.0"), (exact.proposed, "2.1.0")):
        doc["info"]["version"] = version
        doc["paths"]["/v2/lookup"] = doc["paths"].pop("/lookup")
    cases["held-string-v2"] = exact

    # Keep the business value. Remove the overlap at zero in the receiving schema.
    overlap = valid_packets()["H04-1-reverse"]
    for value in (0, 1):
        fixed = deepcopy(overlap)
        response = fixed.previous["paths"]["/lookup"]["post"]["responses"]["200"]
        rule = response["content"]["application/json"]["schema"]["properties"]["held"]
        rule["oneOf"][0]["minimum"] = 1
        fixed.sample["response"]["held"] = value
        cases[f"disjoint-held-{value}"] = fixed
    return cases
