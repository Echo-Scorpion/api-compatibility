"""Run outside the project with a freshly installed wheel and the fictional handoff."""

import argparse
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import subprocess

from api_review import assess, observe_client, read_packet, review
from api_review.codec import encode, loads

READER = Path(__file__).with_name("decimal.mjs")


def display_observer(evidence):
    def display(side, packet):
        plain = next(
            o
            for o in evidence["sdk"]["observations"]
            if o["side"] == side and o["profile"] == "plain"
        )
        if plain["request"]["outcome"] != "sent" or plain["response"]["outcome"] != "accepted":
            raise ValueError("The generated client did not deliver a reply")
        run = subprocess.run(
            ["node", str(READER)],
            input=encode({"side": side, "body": plain["response"]["body"]}).encode("utf-8"),
            capture_output=True,
            check=True,
            timeout=30,
        )
        return dict(
            request=plain["request"],
            response=loads(run.stdout),
            sourceHash=sha256(READER.read_bytes()).hexdigest(),
        )

    return display


def preview_policy(packet):
    """A fictional proposal. The owner still decides whether to adopt it."""
    if packet.sample["operation"] != "previewOrder":
        return None
    packs = packet.sample["request"].get("packs")
    if type(packs) is int and packs == 0:
        return (
            "Order owner review. The previous policy permits zero-pack previews. "
            "The proposed positive-pack policy would reject this request. "
            "Support both during migration and test the first nonzero quantity."
        )
    return None


def _read(folder, index):
    d = folder / "cases" / f"{index:03d}"
    return read_packet(d), loads((d / "evidence.json").read_bytes())


def run(folder):
    findings = {}
    for i in [2, 4]:
        packet, ev = _read(folder, i)
        attached = observe_client(
            packet,
            display_observer(ev),
            evidence=ev,
            name="balance-display",
            versions={"previous": "1.0", "proposed": "2.0"},
        )
        result = review(packet, evidence=attached)
        display = [f for f in result["runtime"] if f["profile"] == "balance-display"]
        if (
            not result["complete"]
            or (i == 2 and display)
            or (
                i == 4
                and [(f["side"], f["path"], f["code"]) for f in display]
                != [("previous", "/on_hand", "TypeError")]
            )
        ):
            raise RuntimeError("Unexpected display behavior")
        findings[str(i)] = display
    packet, evidence = _read(folder, 10)
    canonical = assess(**packet.as_dict())
    result = review(packet, evidence=evidence, policies=[preview_policy])
    revised = deepcopy(packet)
    revised.sample["request"]["packs"] = 1
    if (
        result["decision"] != canonical
        or canonical["status"] != "unknown"
        or preview_policy(packet) not in result["policy"]
        or preview_policy(revised) is not None
    ):
        raise RuntimeError("Policy extension changed the packet decision")
    return {
        "display": findings,
        "policy": result["policy"],
        "wire": canonical,
        "policy_control": "One pack is permitted by the fictional rule.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review_folder", type=Path)
    print(encode(run(parser.parse_args().review_folder)))
