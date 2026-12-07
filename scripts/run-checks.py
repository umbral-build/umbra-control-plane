#!/usr/bin/env python3
"""Run labelled checks on a private checkout and log only their verdicts.

Usage: run-checks.py [--cwd DIR] (--need LABEL CMD | --check LABEL CMD)...

Each CMD runs with bash in DIR; its output goes to a file under RUNNER_TEMP
that this public log never shows (it is discarded with the runner). A
failing --need stops the run (installs and other prerequisites); a failing
--check is recorded and the next one runs. The log carries only:

    PASS <label> <seconds>s [tests passed=<n> failed=<n>]
    elapsed_seconds=<n> pass_checks=<n> fail_checks=<n> skipped_checks=<n>

Test counts are numbers read from the known summary lines of unittest,
cargo test, nextest, vitest, node --test and bun test; nothing else of the
output is shown.

Labels come from the builder's workflow, never from the private source.

When a check fails, the tail of its output is printed only encrypted to
diag.pub.pem (RSA-OAEP-wrapped AES key), as one `DIAG <label> <key> <data>`
line in hex; the private key stays on the owner's Mac, where
scripts/public-ci.py in the control plane decrypts it.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys
import time

LABEL = re.compile(r"^[a-z0-9][a-z0-9 ._-]{0,47}$")
ANSI = re.compile(rb"\x1b\[[0-9;]*m")
# (passed, failed) summary lines; every match in a log is summed.
COUNTS = [
    re.compile(rb"^test result: \w+\. (?P<passed>\d+) passed; (?P<failed>\d+) failed", re.M),  # cargo test
    re.compile(rb"^\s*Summary \[.*?\] +\d+ tests? run: (?P<passed>\d+) passed(?:.*?(?P<failed>\d+) failed)?", re.M),  # nextest
    re.compile(rb"^\s*Tests\s+(?:(?P<failed>\d+) failed \| )?(?P<passed>\d+) passed", re.M),  # vitest
    re.compile(rb"^\S* ?pass (?P<passed>\d+)\s*\n\S* ?fail (?P<failed>\d+)", re.M),  # node --test
    re.compile(rb"^ *(?P<passed>\d+) pass\s*\n *(?P<failed>\d+) fail", re.M),  # bun test
]
DIAG_PUBLIC_KEY = Path(__file__).with_name("diag.pub.pem")
DIAG_BYTES = 16000
UNITTEST = re.compile(rb"^Ran (\d+) tests?", re.M)
UNITTEST_FAIL = re.compile(rb"^FAILED \((.*)\)$", re.M)


def counts(log: bytes) -> str:
    text = ANSI.sub(b"", log)
    passed = failed = 0
    found = False
    for pattern in COUNTS:
        for match in pattern.finditer(text):
            found = True
            passed += int(match["passed"] or 0)
            failed += int(match["failed"] or 0)
    for match in UNITTEST.finditer(text):
        found = True
        bad = sum(int(n) for n in re.findall(rb"(?:failures|errors)=(\d+)", b" ".join(UNITTEST_FAIL.findall(text))))
        passed += int(match[1]) - bad
        failed += bad
    return f" tests passed={passed} failed={failed}" if found else ""


def diagnostics(label: str, log: bytes) -> None:
    """Print the failing output's tail, encrypted for the owner only."""
    if not DIAG_PUBLIC_KEY.is_file():
        return
    key = os.urandom(32).hex()
    wrapped = subprocess.run(["openssl", "pkeyutl", "-encrypt", "-pubin", "-inkey", str(DIAG_PUBLIC_KEY),
                              "-pkeyopt", "rsa_padding_mode:oaep", "-pkeyopt", "rsa_oaep_md:sha256"],
                             input=bytes.fromhex(key), capture_output=True)
    body = subprocess.run(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-iter", "100000", "-salt",
                           "-pass", "env:DIAG_KEY"], input=log[-DIAG_BYTES:], capture_output=True,
                          env={**os.environ, "DIAG_KEY": key})
    if wrapped.returncode == 0 and body.returncode == 0:
        print(f"DIAG {label.replace(' ', '_')} {wrapped.stdout.hex()} {body.stdout.hex()}", flush=True)


def main(argv: list[str]) -> int:
    cwd = Path.cwd()
    steps: list[tuple[bool, str, str]] = []
    index = 0
    while index < len(argv):
        flag = argv[index]
        if flag == "--cwd":
            cwd = Path(argv[index + 1])
            index += 2
        elif flag in ("--need", "--check") and index + 2 < len(argv):
            label, command = argv[index + 1], argv[index + 2]
            if not LABEL.match(label):
                print("::error::bad check label")
                return 2
            steps.append((flag == "--need", label, command))
            index += 3
        else:
            print("::error::usage: run-checks.py [--cwd DIR] (--need|--check LABEL CMD)...")
            return 2
    logs = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / "check-logs"
    logs.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    passed = failed = 0
    for number, (need, label, command) in enumerate(steps, 1):
        began = time.monotonic()
        with open(logs / f"{number:02d}.log", "wb") as log:
            code = subprocess.run(["bash", "-o", "pipefail", "-c", command], cwd=cwd,
                                  stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT).returncode
        verdict = "PASS" if code == 0 else "FAIL"
        summary = counts((logs / f"{number:02d}.log").read_bytes())
        print(f"{verdict} {label} {time.monotonic() - began:.0f}s{summary}", flush=True)
        if code == 0:
            passed += 1
            continue
        failed += 1
        diagnostics(label, (logs / f"{number:02d}.log").read_bytes())
        if need:
            break
    elapsed = int(time.monotonic() - started)
    print(f"elapsed_seconds={elapsed} pass_checks={passed} fail_checks={failed}"
          f" skipped_checks={len(steps) - passed - failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
