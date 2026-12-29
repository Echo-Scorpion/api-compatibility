"""Human views. All payloads are encoded before handing them to a JavaScript reader."""

from copy import deepcopy
from html import escape
from pathlib import Path
import re

from .codec import encode
from .packet import CHECKS

ASSETS = Path(__file__).parent / "assets"


def _text(value):
    return (
        escape(str(value), quote=False).replace("|", "&#124;").replace("\n", " ").replace("\r", " ")
    )


def _code(value):
    fence = "`" * (1 + max((len(m.group()) for m in re.finditer(r"`+", str(value))), default=0))
    return (
        fence
        + " "
        + str(value).replace("\n", " ").replace("\r", " ").replace("|", "\\|")
        + " "
        + fence
    )


def markdown(entries, *, single=False):
    lines = [
        "# API compatibility review",
        "",
        "A passing example covers one exchange. Recorded client behavior is specific to the named build and profile. The release decision stays with the owner.",
        "",
    ]
    if not single:
        lines.extend(
            [
                "Forward and reverse are contract checks for the same packet. See each client profile below for execution results.",
                "",
                "| Packet | Operation | Action | Forward | Reverse | Tool coverage |",
                "| --- | --- | --- | --- | --- | --- |",
            ]
        )
        for i, (name, r) in enumerate(entries.items(), 1):
            d = r["decision"]
            reverse = r["deployments"][2]
            lines.append(
                f"| [{_text(name)}](cases/{i:03d}/report.json) | {_code(d['operation'])} | {r['action']} | {', '.join(d['affected']) or d['status']} | {', '.join(reverse['affected']) or reverse['status']} | {'complete' if r['complete'] else 'gaps'} |"
            )
        lines.extend(
            [
                "",
                "To reproduce the whole report, including linked controls, run `api-review verify .` in the handoff directory. Add `--require-evidence` to fail on incomplete observations.",
            ]
        )
    for i, (name, r) in enumerate(entries.items(), 1):
        d = r["decision"]
        v = r["versions"]
        lines.extend(
            [
                "",
                f"## {_text(name)} · {r['action']}",
                "",
                f"{_code(d['operation'])} · {_text(v['previous']['version'])} → {_text(v['proposed']['version'])} · **{d['status']}**",
                "",
                " | ".join(k + (" ✓" if d["checks"][k] else " ×") for k in CHECKS),
                "",
                "Request " + _code(r["sample"]["request"]),
                "",
                "Reply " + _code(r["sample"]["response"]),
                "",
            ]
        )
        for issue in r["invalid"]:
            lines.append(
                f"- Invalid {issue['origin']} at {_code(issue['path'] or '/')} · {_text(issue['reason'])}"
            )
        for key, label in (("wire", "Forward"), ("rollback", "Rollback")):
            for w in r[key]:
                control = (
                    _code(encode(w["control"]))
                    if w["control_found"]
                    else "none found in bounded search"
                )
                lines.extend(
                    [
                        f"### {label} · {w['direction']} · {_code(w['path'] or '/')}",
                        "",
                        _text(w["reason"]),
                        "",
                        "Witness " + _code(encode(w["witness"])) + " · " + w["reduction"],
                        "",
                        "Passing control " + control,
                        "",
                        _text(w["migration"]),
                        "",
                    ]
                )
        if r["runtime"]:
            lines.extend(["### Observed client failures", ""])
            for f, proof in zip(r["runtime"], r["reproductions"], strict=True):
                scope = " · isolated reply" if f["isolated"] else ""
                lines.append(
                    f"- {f['side']} {_text(f['version'])} {f['profile']} {f['boundary']}{scope} · {f['problem']} {_code(f['path'] or '/')} · {_text(f['reason'])} {_text(f['migration'])}"
                )
                lines.append(
                    "  - Witness "
                    + _code(f["witness"])
                    + (" → " + _code(f["received"]) if f["received"] is not None else "")
                )
                lines.append(
                    "  - " + proof["explanation"] + f" Checked {proof['checked']} deletions."
                )
                for key, title in (("controls", "Passing control"), ("smaller", "Smaller failure")):
                    for case in proof[key]:
                        lines.append(f"  - {title} · {_text(case)}")
        lines.extend(["", "### Evidence", ""])
        tools = [(k, r["evidence"][k]) for k in ("http", "diff", "sdk")]
        tools.extend(r["evidence"].get("clients", {}).items())
        for k, e in tools:
            lines.append(
                "- "
                + _text(e.get("tool", k))
                + " · "
                + _text(e["status"])
                + " "
                + _text(
                    e.get("version", encode(e.get("versions", {})) if e.get("versions") else "")
                )
            )
        sdk = r["evidence"]["sdk"]
        for side, check in sorted(sdk.get("typeChecks", {}).items()):
            details = " ".join(_text(d["message"]) for d in check["diagnostics"])
            lines.append(f"- {side} TypeScript request · {check['outcome']} {details}")
        for o in (row for _, t in tools for row in t.get("observations", [])):
            if o.get("unavailable"):
                continue
            a, b = o["request"], o["response"]
            body = " " + _code(b["body"]) if "body" in b else ""
            lines.append(
                f"- {o['side']} {o['profile']} · {a['outcome']} → {b['outcome']}{body}"
                + (" · isolated reply" if b.get("isolated") else "")
            )
            if o.get("direct") and o["direct"].get("body") != b.get("body"):
                lines.append(
                    "  - Direct generated parser · "
                    + _code(o["direct"].get("body", o["direct"]["outcome"]))
                )
        for x in r["warnings"]:
            related = ", ".join(_text(n) for n in x.get("related", []))
            where = x["location"].get("path")
            route = " · " + _code(where) if where else ""
            lines.append(
                f"- Structural level {x['level']}{route} · {_code(x['id'])} · {_text(x['text'])} "
                + ("Related witness in " + related if related else x["next"])
            )
        for key, label in [("policy", "Owner review"), ("gaps", "Missing evidence")]:
            lines.extend(f"- {label} · {_text(x)}" for x in r[key])
        lines.extend(
            [
                "",
                "### Deployment · Contract checks",
                "",
                "Each row checks this packet against the two contracts. Confirm SDK behavior separately.",
                "",
                "| Client | Server | Result | Affected |",
                "| --- | --- | --- | --- |",
            ]
        )
        for row in r["deployments"]:
            lines.append(
                f"| {row['client']} | {row['server']} | {row['status']} | {', '.join(row['affected']) or '—'} |"
            )
        lines.extend(
            [
                "",
                "**Rollout** · " + _text(r["rollout"]["forward"]),
                "",
                "**Rollback** · " + _text(r["rollout"]["rollback"]),
                "",
                "Packet SHA-256 " + _code(r["input"]),
            ]
        )
        if not single:
            lines.extend(
                [
                    "",
                    "From the handoff directory, replay this single packet with the installed CLI. Use `api-review verify .` for linked controls.",
                    "",
                    f"`api-review review cases/{i:03d} --evidence cases/{i:03d}/evidence.json`",
                    "",
                ]
            )
    return "\n".join(lines).strip() + "\n"


def display_data(r):
    """Never pass numbers inside raw witness bodies through JSON.parse in the UI."""
    r = deepcopy(r)
    for w in r["wire"] + r["rollback"]:
        w["witness"] = encode(w["witness"])
        if w["control_found"]:
            w["control"] = encode(w["control"])
    return r


def script_data(value):
    return encode(value).replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")


def html(entries):
    template = (ASSETS / "review.html").read_text(encoding="utf-8")
    rows = [
        {"id": f"{i:03d}", "name": name, **display_data(r)}
        for i, (name, r) in enumerate(entries.items(), 1)
    ]
    script = (ASSETS.parent / "js/review.js").read_text(encoding="utf-8")
    return template.replace("/*VIEW*/", script).replace("/*DATA*/", script_data(rows))
