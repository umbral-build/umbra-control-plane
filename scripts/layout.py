#!/usr/bin/env python3
"""Build the company layout for control-plane estate and Python checks.

Usage: layout.py <control-plane checkout> <company dir> <tree file>

Uses the checked-out commit's own company_layout.build_company (the same
code as the merge gate and lab gate) with no native mirror, so every
declared source is cloned from GitHub through the opened App tokens. The
control-plane checkout then moves to its place in the layout, and the
tree's path is written to <tree file>. Output goes to a log file the public
log never shows; only the number of placed sources is printed.
"""
import os
from pathlib import Path
import shutil
import sys
import time


def main() -> int:
    control, company, tree_file = (Path(arg).resolve() for arg in sys.argv[1:4])
    log = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / "layout.log"
    started = time.monotonic()
    # Redirect the file descriptors, so child processes are silenced too.
    saved = os.dup(1), os.dup(2)
    with open(log, "w") as handle:
        sys.stdout.flush()
        os.dup2(handle.fileno(), 1)
        os.dup2(handle.fileno(), 2)
        try:
            sys.path.insert(0, str(control / "scripts"))
            from company_layout import build_company
            from source_layout import control_checkout
            count = build_company(company, company.parent / "no-native-root")
            tree = control_checkout(company)
            tree.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(control, tree)
            tree_file.write_text(str(tree))
        except Exception as error:  # noqa: BLE001 - the detail stays in the private log
            print(repr(error))
            count = None
        finally:
            sys.stdout.flush()
            sys.stderr.flush()
            os.dup2(saved[0], 1)
            os.dup2(saved[1], 2)
    if count is None:
        print("::error::the company layout could not be built")
        return 1
    print(f"company layout: {count} sources placed in {time.monotonic() - started:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
