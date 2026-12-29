"""Separate the fixed packet output from diagnostic reporting."""

import argparse
import sys
from pathlib import Path

from .codec import encode, loads
from .packet import PacketError, assess, read_packet


def packet_main(argv=None):
    parser = argparse.ArgumentParser(description="Check one OpenAPI packet")
    parser.add_argument("directory")
    args = parser.parse_args(argv)
    try:
        result = assess(**read_packet(args.directory).as_dict())
        sys.stdout.buffer.write((encode(result) + "\n").encode("utf-8"))
        return 0
    except (PacketError, OSError, RecursionError) as exc:
        print(f"Packet error: {exc}", file=sys.stderr)
        return 2


def _options():
    p = argparse.ArgumentParser(
        prog="api-review",
        description="Review fictional local contracts and captured consumer observations.",
    )
    cmds = p.add_subparsers(dest="command", required=True)
    single = cmds.add_parser("review", help="Explain one packet with optional tool evidence")
    batch = cmds.add_parser("audit", help="Write a self-contained review of a directory of packets")
    check = cmds.add_parser(
        "verify", help="Verify files and reproduce decisions from saved observations"
    )
    stock = cmds.add_parser("replay", help="Run the fictional stock and browser recovery checks")
    for sub in (single, batch, check):
        sub.add_argument("directory", type=Path)
        sub.add_argument(
            "--require-evidence",
            action="store_true",
            help="Return 3 on missing or inconsistent observations",
        )
    for sub in (single, batch, stock):
        sub.add_argument(
            "--tools-dir",
            default=Path("."),
            type=Path,
            help="Local root with node_modules and work/bin",
        )
    optional = single.add_mutually_exclusive_group()
    optional.add_argument("--evidence", type=Path, help="Use a saved evidence.json")
    for sub in (optional, batch):
        sub.add_argument(
            "--with-tools",
            action="store_true",
            help="Run local oasdiff, openapi-core and generated SDKs",
        )
    single.add_argument("--format", choices=("markdown", "json"), default="markdown")
    batch.add_argument("--out", type=Path, required=True, help="New destination directory")
    stock.add_argument("--out", type=Path, help="New JSON file for the full trace")
    stock.add_argument("--peer", type=Path, help="Optional stock-serializers/1 observations")
    return p


def main(argv=None):
    from .evidence import collect
    from .reports import review
    from .replay import replay
    from .views import markdown
    from .workflow import audit, verify_review

    args = _options().parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        if args.command == "review":
            p = read_packet(args.directory)
            ev = loads(args.evidence.read_bytes()) if args.evidence else None
            if args.evidence and not isinstance(ev, dict):
                raise PacketError("Expected an evidence object")
            if args.with_tools:
                ev = collect([p], tools_dir=args.tools_dir)[0]
            r = review(p, evidence=ev)
            print(
                encode(r)
                if args.format == "json"
                else markdown({args.directory.name: r}, single=True).rstrip()
            )
            complete = r["complete"]
        elif args.command == "replay":
            peer = loads(args.peer.read_bytes()) if args.peer else None
            if args.peer and not isinstance(peer, dict):
                raise PacketError("Expected a serializer capture")
            observation = replay(tools_dir=args.tools_dir, peer=peer)
            if args.out:
                args.out.parent.mkdir(exist_ok=True, parents=True)
                with args.out.open("x", encoding="utf8") as f:
                    f.write(encode(observation) + "\n")
                print(encode({k: v for k, v in observation.items() if k != "runs"}))
            else:
                print(encode(observation))
            return {"passed": 0, "failed": 1}.get(observation["status"], 3)
        else:
            if args.command == "audit":
                info = audit(
                    args.directory, args.out, with_tools=args.with_tools, tools_dir=args.tools_dir
                )
            else:
                info = verify_review(args.directory)
            print(encode(info))
            complete = info["packets"] == info["complete"]
        return 3 if args.require_evidence and not complete else 0
    except (OSError, ValueError, RecursionError, KeyError, TypeError, AttributeError) as exc:
        print(f"Review error: {exc}", file=sys.stderr)
        return 2
