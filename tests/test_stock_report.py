from copy import deepcopy
import unittest

from api_review import PacketError
from api_review.replay import check_replay, SEEDS, stock
from tools.stock_report import timeline


def clean_case(fixture):
    """A small synthetic observation to test the renderer without a browser."""
    current = fixture["expect"]["current"]
    row = dict(
        decoded=fixture["inputs"],
        values=fixture["expect"],
        commits=fixture["commits"],
        frames=deepcopy(fixture["commits"]),
        interrupted=deepcopy(fixture["inputs"]["initial"]),
        restored=deepcopy(fixture["inputs"]["current"]),
        reopened=["restart", "A", "current", current["revision"], current["available"]],
    )
    row["restart_commits"] = [
        ["restart without access", "A", "revoked", "", ""],
        deepcopy(row["reopened"]),
    ]
    row["restart_frames"] = deepcopy(row["restart_commits"])
    return row


def rehearsal():
    fixture = stock()
    row = clean_case(fixture)
    controls = ["json", "columns-v1"]
    cases = {name: deepcopy(row) for name in [*controls, *SEEDS]}
    for name, (stage, step, actual) in SEEDS.items():
        if step is None:
            cases[name][stage] = deepcopy(actual)
        else:
            cases[name][stage][step] = deepcopy(actual)
    result = check_replay(
        {
            "versions": dict.fromkeys(("node", "playwright", "browser", "react"), "test"),
            "runs": cases,
        },
        fixture,
        controls,
    )
    result["peer"] = {"status": "unavailable"}
    return result


class StockTimeline(unittest.TestCase):
    def test_reports_only_the_exercised_controls(self):
        text = timeline(rehearsal())
        self.assertIn("9007199254740993", text)
        self.assertIn("stale-frame | frames | return A4 | loading | loading 294", text)
        self.assertIn("restart without access | A | revoked | revoked", text)
        self.assertIn("restart-frame | restart_frames | restart | current 301 | current 294", text)
        self.assertIn("No optional cross-version", text)
        self.assertNotIn("serializers.json", text)
        self.assertTrue(all("| " + key + " |" in text for key in SEEDS))

    def test_a_saved_pass_cannot_conceal_a_fault_or_peer_gap(self):
        r = rehearsal()
        r["runs"]["json"]["commits"][4][4] = "294"
        with self.assertRaisesRegex(PacketError, "disagree"):
            timeline(r)
        r = rehearsal()
        r["peer"] = {"status": "observed", "input": "x"}
        with self.assertRaisesRegex(PacketError, "Supply"):
            timeline(r)
