"""The packet-only entry point kept compatible with verify.py."""

from api_review.cli import packet_main

if __name__ == "__main__":
    raise SystemExit(packet_main())
