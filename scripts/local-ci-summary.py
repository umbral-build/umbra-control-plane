#!/usr/bin/env python3
"""Print counts from local-ci.py's results.json: how many of its checks
passed and failed, and the failing checks' names when they are plain
identifiers. Commands, paths and output stay on the runner."""
import json
from pathlib import Path
import re
import sys

NAME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,47}$")
path = Path(sys.argv[1]) / "results.json"
try:
    report = json.loads(path.read_text())
except (OSError, ValueError):
    print("local-ci: no results")
    sys.exit(0)
results = report.get("results", [])
failed = [row for row in results if row.get("exit_code")]
print(f"local-ci: {len(results) - len(failed)} checks passed, {len(failed)} failed"
      + (", prerequisite failed" if report.get("failure") else ""))
for row in failed:
    name = str(row.get("name", ""))
    print(f"  FAIL {name if NAME.match(name) else '<unnamed>'} {float(row.get('seconds', 0)):.0f}s")
