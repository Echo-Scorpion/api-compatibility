"""A human-readable account derived from the captured stock observations."""

from api_review.codec import PacketError, encode
from api_review.evidence import fingerprint
from api_review.replay import SEEDS, check_replay, stock, _routes


def _require(condition, message):
    if not condition:
        raise PacketError(message)


def _observed_pairs(peer, fixture):
    # Package only the verified fictional input, decoded values, versions and digests.
    # Reject additional fields, even when the registered codecs accept the capture.
    rows = list(_routes(peer, fixture))
    _require(
        set(peer) == {"format", "input", "status", "packages", "frame_sets", "template", "routes"},
        "Unexpected serializer fields",
    )
    result = []
    for row in rows:
        _require(
            set(row) == {"name", "decoded", "differences", "replay_rejected"}
            and encode(row["decoded"]) == encode(fixture["inputs"]),
            "Unexpected serializer payload",
        )
        result.append("peer/" + row["name"])
    return result


def _visible(row):
    return " ".join(c for c in (row[2], row[4]) if c)


def _compare(a, b):
    if isinstance(a, list):
        return _visible(a), _visible(b)
    changes = sorted(
        k for k in a.keys() | b.keys() if k not in a or k not in b or encode(a[k]) != encode(b[k])
    )

    def describe(value):
        return ", ".join(
            key + " " + (encode(value[key]) if key in value else "omitted") for key in changes
        )

    return describe(a), describe(b)


def timeline(trace, peer=None):
    fixture = stock()
    controls = ["json", "columns-v1"]
    if peer is not None:
        controls.extend(_observed_pairs(peer, fixture))
        _require(
            trace.get("peer") == {"status": "observed", "input": fingerprint(peer)},
            "Serializer proof belongs to another run",
        )
    else:
        _require(
            trace.get("peer", {}).get("status") == "unavailable",
            "Supply the recorded serializer observations for this trace",
        )
    result = check_replay(trace, fixture, controls)
    _require(
        result["status"] == "passed"
        and all(encode(trace.get(k)) == encode(v) for k, v in result.items()),
        "Stock observations and recorded result disagree",
    )
    runs = result["runs"]
    main = runs["json"]
    lines = [
        "# Stock replay",
        "",
        f"All {len(controls)} control routes matched the fictional stock record. Each of the {len(SEEDS)} injected faults produced the expected wrong value at the expected first step.",
        "",
        "## The quantities that must survive",
        "",
        "| Record | Part | On hand | Held | Available | Exact revision | Bin |",
        "| --- | --- | ---: | ---: | ---: | --- | --- |",
    ]
    for key in ("initial", "other", "current"):
        row = main["decoded"][key]
        v = main["values"][key]
        lines.append(
            f"| {key} | {row['part']} | {row['on_hand']} | {row['held']} | {v['available']} | {row['revision']} | {encode(row['bin']) if 'bin' in row else 'omitted'} |"
        )
    lines.extend(
        [
            "",
            "## First commit and next frame",
            "",
            "The JSON control shows what the browser rendered as the user opened A, switched to B and returned to A. "
            "All clean routes matched these observations. A frame sample records browser state and cannot establish what a person saw.",
            "",
            "| Event | Selection | Commit | Frame | Revision |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for commit, frame in zip(
        main["commits"] + main["restart_commits"],
        main["frames"] + main["restart_frames"],
        strict=True,
    ):
        lines.append(
            f"| {commit[0]} | {commit[1]} | {_visible(commit)} | {_visible(frame)} | {commit[3] or '—'} |"
        )
    lines.extend(
        [
            "",
            f"After interruption, the last committed revision remained {main['interrupted']['revision']}. "
            "After retry and reload the first view hid stock while access remained revoked. "
            f"The first commit and frame after an explicit simulated grant showed {main['reopened'][4]} at revision {main['reopened'][3]}.",
            "",
            "## First observed difference for each fault",
            "",
            "| Injected fault | Boundary | Event or row | Expected | Observed |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for key in SEEDS:
        error = runs[key]["first_difference"]
        a, b = error["expected"], error["actual"]
        stage = error["stage"]
        label = a[0] if isinstance(a, list) else error["step"] or "checkpoint"
        expected, actual = _compare(a, b)
        lines.append(f"| {key} | {stage} | {label} | {expected} | {actual} |")
    lines.extend(
        [
            "",
            "## What was exercised",
            "",
            "The two built-in routes are JSON and the versioned column fixture. "
            "The injected faults exercise the common browser logic once on the JSON control. "
            "Each additional route exercises the clean flow. Only the duplicate-update rejection is checked per serializer pair.",
        ]
    )
    if peer is not None:
        names = ", ".join(sorted(peer["packages"]))
        lines.extend(
            [
                "",
                f"Python and TypeScript writers and readers from versions {names} also exercised all 16 ordered pairs. "
                "Each preserved the three records and rejected a repeated update. The [fictional observations](serializers.json) contain version and artifact identities and decoded records. "
                "Replaying these observations exercises the browser again. Fresh encoding requires the separately supplied clients.",
            ]
        )
    else:
        lines.extend(["", "No optional cross-version serializer run was supplied."])
    lines.extend(
        [
            "",
            "Read the [complete trace](stock.json) for browser and library versions, every captured value and first differences. "
            "This controlled test provides no production release decision.",
        ]
    )
    return "\n".join(lines) + "\n"
