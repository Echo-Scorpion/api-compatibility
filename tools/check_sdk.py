"""Compile both SDKs and exercise three fictional replies through local fetch."""

from api_review import read_packet
from api_review.codec import loads
from api_review.evidence import sdk_checks


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    names = ["05-strict-old-client", "12-zone-absent", "13-js-integer-loss"]
    inputs = [read_packet("examples/" + name) for name in names]
    results = sdk_checks(inputs)
    for name, packet, result in zip(names, inputs, results, strict=True):
        require(result["status"] == "observed", f"{name}: unavailable SDK evidence {result}")
        for side in ("previous", "proposed"):
            require(result["typeChecks"][side]["outcome"] == "compiled", f"{name}: {side} build")
        observations = result["observations"]
        rows = {(row["side"], row["profile"]): row for row in observations}
        require(len(rows) == len(observations) == 6, f"{name}: missing or duplicate profiles")
        for side in ("previous", "proposed"):
            for profile in ("plain", "validated", "strict"):
                row = rows[side, profile]
                response = row["response"]
                require(row["request"]["outcome"] == "sent" and not response["isolated"],
                        f"{name}: {side} {profile} did not exercise fetch")
                expected = "accepted"
                if name.startswith("05") and side == "previous" and profile == "strict":
                    expected = "rejected"
                    require(response.get("issues", [{}])[0].get("keys") == ["zone"],
                            "The old strict decoder must reject zone specifically")
                if name.startswith("13") and profile != "plain":
                    expected = "rejected"
                    require(response.get("issues", [{}])[0].get("path") == ["held"],
                            "The validator must reject the held quantity")
                require(response["outcome"] == expected, f"{name}: {side} {profile} {response}")
                if expected == "accepted":
                    body = loads(response["body"])
                    original = packet.sample["response"]
                    wanted = dict(original, held=9007199254740992) if name.startswith("13") else original
                    require(body == wanted, f"{name}: {side} {profile} unexpected value {body}")
        if name.startswith("05"):
            parsed = rows["previous", "validated"]["direct"]
            require(loads(parsed["body"]) == {"held": 0, "on_hand": "0.00"},
                    "The generated direct parser should remove the unknown field")
        print(f"PASS {name} (two SDK versions, three profiles each)")


if __name__ == "__main__":
    main()
