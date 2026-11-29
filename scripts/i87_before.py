"""Item 87's pre-fix control: run today's suites against the tree as it was.

Sources are restored BYTE-FOR-BYTE from a pinned commit, never from `HEAD` -- `HEAD` moves, and a
control measured against a moving baseline is measuring the clock. Binary I/O throughout, because
a text round-trip rewrites CRLF and would leave the tree altered in exactly the files the control
was aimed at.

Two of the three fixes are repairs to ITEM 86's own work, so the baseline is item 86's tip:

  * the Form 4 step typed `--snapshot data/live_cache/served_broker_top_1500.json` while the
    builder derived `served_live_universe_top_1500.json`;
  * the signals age rule tested two EQUALITIES where the sentence says ordering;
  * and `contract_idea`'s `if not price or price <= 0`, which is nobody's regression and has been
    letting NaN through since it was written.

    python -m scripts.i87_before
"""

from __future__ import annotations

import os
import re
import subprocess
import sys

#: The branch tip before item 87 touched anything. Pinned, not `HEAD`.
BASELINE = "4287657"

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: Everything this item changed. A file absent at the baseline is removed for the run.
TOUCHED = (
    "scripts/live_check.py",
    "scripts/theme_cache_build.py",
    "valuation/intraday/contracts.py",
    "pending_workflows/auto-scan.yml",
    "tests/test_theme_cache_fresh_runner.py",
)

SUITES = (
    ("tests/test_item87.py", "this item's own tests"),
    ("tests/test_theme_cache_fresh_runner.py", "the filename agreement"),
    ("tests/test_live_check.py", "the signals age rule"),
    ("tests/test_item86.py", "item 86 must stay green"),
)


def _git(*args):
    out = subprocess.run(["git", "-C", REPO] + list(args), capture_output=True)
    return out.stdout if out.returncode == 0 else None


def _score(path):
    r = subprocess.run([sys.executable, path], cwd=REPO, capture_output=True)
    text = (r.stdout + r.stderr).decode("utf-8", "replace")
    m = re.search(r"Ran (\d+) tests?", text)
    ran = int(m.group(1)) if m else 0
    fails = len(re.findall(r"^(?:FAIL|ERROR):", text, re.M))
    if ran == 0:
        tail = [ln for ln in text.strip().split("\n") if ln.strip()][-1:]
        return "could not run (%s)" % (tail[0][:80] if tail else "no output")
    return "ran %d, failed %d" % (ran, fails)


def main():
    saved = {}
    for rel in TOUCHED:
        p = os.path.join(REPO, rel)
        saved[rel] = open(p, "rb").read() if os.path.exists(p) else None

    print("=" * 94)
    print("AFTER  (the tree as it stands now)")
    print("=" * 94)
    for path, why in SUITES:
        print("  %-44s %-22s %s" % (path, _score(path), why))

    try:
        for rel in TOUCHED:
            p = os.path.join(REPO, rel)
            was = _git("show", "%s:%s" % (BASELINE, rel))
            if was is None:
                if os.path.exists(p):
                    os.remove(p)
            else:
                with open(p, "wb") as fh:
                    fh.write(was)
        print()
        print("=" * 94)
        print("BEFORE (every source restored from %s)" % BASELINE)
        print("=" * 94)
        for path, why in SUITES:
            print("  %-44s %-22s %s" % (path, _score(path), why))
    finally:
        for rel, was in saved.items():
            p = os.path.join(REPO, rel)
            if was is None:
                if os.path.exists(p):
                    os.remove(p)
            else:
                with open(p, "wb") as fh:
                    fh.write(was)
        bad = [rel for rel, was in saved.items()
               if (open(os.path.join(REPO, rel), "rb").read()
                   if os.path.exists(os.path.join(REPO, rel)) else None) != was]
        print()
        print("  sources restored byte-for-byte: %s" % ("yes" if not bad else "NO -- %s" % bad))
        if bad:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
