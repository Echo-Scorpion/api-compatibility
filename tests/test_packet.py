import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PacketBoundary(unittest.TestCase):
    def test_omission_breaks_only_the_receiving_server(self):
        sample = ROOT / "examples" / "01-new-required-field"
        result = subprocess.run(
            [sys.executable, str(ROOT / "app.py"), str(sample)], capture_output=True, timeout=30
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads(result.stdout),
            {
                "operation": "lookupStock",
                "status": "breaking_example",
                "checks": {
                    "old_request": True,
                    "new_request": False,
                    "new_response": True,
                    "old_response": True,
                },
                "affected": ["server_request"],
            },
        )
