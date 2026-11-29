# -*- coding: utf-8 -*-
"""ITEM 87 — three failures since item 86, and two of the three are item 86's own.

That is the thing worth leading with, because it is the pattern rather than the incident:

  * **the theme crawl's shards now succeed and the ASSEMBLE fails**, because item 86 renamed the
    universe label (`broker_top_1500` -> `live_universe_top_1500`) and the workflow's Form 4 step
    still passed the old name as a TYPED `--snapshot`. Fixed by making the producer print the
    path and the consumer read it, so neither side can be renamed alone;
  * **the LIVE CHECK's one FAIL is item 86's age rule written as two equality tests.** "No older
    than the previous session" is an ORDERING question, and the 2026-11-09 feed was stamped
    `2026-11-07` -- a SATURDAY, from Friday's cron delivered past midnight UTC -- which equals
    neither today nor the previous session while being NEWER than it. A false alarm, fixed in the
    check;
  * **the intraday scan dies on `round(NaN)`**, which is nobody's regression -- `if not price or
    price <= 0` does not refuse NaN, because both halves are False for it. And it is NOT the
    one-off the brief suggests: measured, FOUR runs (11-12, 11-17, 11-24, 11-25) fail with the
    identical `ValueError` at `contracts.py:30` against 26 successes.

The shape in the first two: **one fact, written down twice.** A filename the builder derives and
the workflow types; a comparison the sentence states as ordering and the code tests as equality.
"""
from __future__ import annotations

import datetime as _dt
import io
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import state_isolation  # noqa: F401  (must precede the valuation imports)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts import live_check as LC
from scripts import theme_cache_build as TCB
from valuation.intraday import contracts as C

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class _Rep(LC.Report):
    """The real Report, silenced."""

    def _emit(self, verdict, name, detail):
        self.lines.append("%-4s  %-44s %s" % (verdict, name, detail))


def _signals(run_time, now):
    rep = _Rep()
    keep = LC.fetch
    LC.fetch = lambda base, path, **kw: (
        200, json.dumps({"run_time": run_time, "rows": [{"t": 1}]}).encode("utf-8"), "")
    try:
        LC.check_signals("https://x", rep, now)
    finally:
        LC.fetch = keep
    return rep


# =============================================================================================
class TheContractIdeaRefusesANonNumber(unittest.TestCase):
    """#2. `ValueError: cannot convert float NaN to integer`, four times over two weeks."""

    def test_a_NaN_price_is_refused_rather_than_raising(self):
        self.assertIsNone(C.contract_idea(float("nan"), 0.30, "swing", "bull"))
        self.assertIsNone(C.contract_idea(float("nan"), 0.30, "swing", "bear"))

    def test_the_OLD_guard_really_does_let_NaN_through(self):
        """The premise, asserted -- or the fix above is a fix to nothing.

        `not float('nan')` is False and `nan <= 0` is False, so `if not price or price <= 0`
        refuses neither. This is why the repair is a positive finite test rather than a third
        clause bolted onto that condition.
        """
        nan = float("nan")
        self.assertFalse(not nan)
        self.assertFalse(nan <= 0)
        with self.assertRaises(ValueError):
            round(nan * 0.05)

    def test_every_unusable_price_is_refused(self):
        for bad in (None, 0, 0.0, -1.0, float("nan"), float("inf"), float("-inf"), "", "abc"):
            self.assertIsNone(C.contract_idea(bad, 0.30), repr(bad))

    def test_a_NaN_iv_falls_back_instead_of_poisoning_the_row(self):
        """A thin chain is the documented reason the IV fallback exists; NaN is the same case."""
        got = C.contract_idea(100.0, float("nan"), "swing", "bull")
        self.assertIsNotNone(got)
        self.assertEqual(got, C.contract_idea(100.0, None, "swing", "bull"))

    def test_a_good_row_is_UNCHANGED(self):
        """The fix must be inert where the inputs were always valid. Measured separately over
        288 price/iv/horizon/direction combinations at zero differences; this pins one cell."""
        got = C.contract_idea(100.0, 0.30, "swing", "bull")
        self.assertEqual(got["expected_move_pct"], 0.1216)
        self.assertIn("Put credit spread: sell ~$87.84 put / buy ~$82.84", got["defined_risk"])

    def test_usable_is_the_one_definition(self):
        self.assertTrue(C._usable(1.0))
        self.assertTrue(C._usable("2.5"))
        self.assertFalse(C._usable(float("nan")))
        self.assertFalse(C._usable(None))
        self.assertFalse(C._usable(0))


# =============================================================================================
class TheSignalsAgeRuleIsAnOrdering(unittest.TestCase):
    """#3. The 2026-11-09 FAIL, and it is item 86's own defect."""

    #: The real case: a Monday check at 23:08Z against a feed stamped the previous Saturday.
    MONDAY = _dt.datetime(2026, 11, 9, 23, 8)

    def test_the_1109_case_passes(self):
        rep = _signals("2026-11-07 00:11", self.MONDAY)
        self.assertEqual(rep.failed, 0, rep.lines)
        self.assertTrue(any("no older than" in l for l in rep.lines), rep.lines)

    def test_the_stamp_really_does_fall_on_a_NON_session_day(self):
        """The premise. Friday's 13:23Z cron delivered 7-9 hours late lands on Saturday UTC,
        so a correct feed can carry a date that is not in the session list at all."""
        from valuation.screener import market_session as MS
        self.assertFalse(MS.is_trading_day(_dt.date(2026, 11, 7)))
        self.assertTrue(MS.is_trading_day(_dt.date(2026, 11, 9)))

    def test_equality_against_the_previous_session_is_the_wrong_test(self):
        """Why the rule had to change shape rather than gain a special case: 11-07 equals
        neither 11-09 nor 11-06, and is LATER than both of the dates it is compared with."""
        self.assertNotEqual("2026-11-07", "2026-11-09")
        self.assertNotEqual("2026-11-07", "2026-11-06")
        self.assertGreater("2026-11-07", "2026-11-06")

    def test_a_genuinely_old_feed_still_FAILS(self):
        rep = _signals("2026-10-28 14:00", self.MONDAY)
        self.assertEqual(rep.failed, 1, rep.lines)

    def test_todays_feed_passes_outright(self):
        rep = _signals("2026-11-09 19:00", self.MONDAY)
        self.assertEqual(rep.failed, 0, rep.lines)

    def test_an_UNREADABLE_stamp_fails_rather_than_sorting_above_a_date(self):
        """**THE ONE DIRECTION A STALENESS CHECK MUST NOT FAIL IN.** Lexicographic comparison is
        exact for ISO dates and nonsense for anything else: `"never" > "2026-11-06"` is True, so
        without the date sniffer a junk `run_time` would read as a current feed."""
        self.assertGreater("never", "2026-11-06")
        for junk in ("never", "n/a", "", "unknown"):
            rep = _signals(junk, self.MONDAY)
            self.assertEqual(rep.failed, 1, "%r passed: %s" % (junk, rep.lines))

    def test_the_date_sniffer_accepts_only_a_date(self):
        self.assertTrue(LC._looks_like_a_date("2026-11-07"))
        for bad in ("2026-11-07 00:11", "never", "", "2026-13-45", None):
            self.assertFalse(LC._looks_like_a_date(bad), repr(bad))

    def test_it_never_SKIPS_on_a_trading_day(self):
        for rt in ("2026-11-09 19:00", "2026-11-07 00:11", "2026-10-01 14:00", "never"):
            rep = _signals(rt, self.MONDAY)
            self.assertEqual(rep.skipped, 0, "%s skipped: %s" % (rt, rep.lines))


# =============================================================================================
class TheServedSnapshotPathIsAskedForNotTyped(unittest.TestCase):
    """#1. All three shards succeeded and the assemble died 24 seconds in."""

    def test_the_marker_and_the_write_use_one_rule(self):
        su = TCB.served_from_universe("broker", limit=1500)
        self.assertTrue(su.get("scan_date"), su.get("reason"))
        self.assertEqual(TCB.served_path_for(su),
                         "data/live_cache/served_%s.json" % su["scan_date"])

    def test_the_resolve_mode_prints_exactly_one_marker_line(self):
        import contextlib

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = TCB.main(["--universe", "broker", "--print-served-path"])
        self.assertEqual(rc, 0)
        lines = [l for l in buf.getvalue().splitlines()
                 if l.startswith(TCB.SERVED_PATH_MARKER)]
        self.assertEqual(len(lines), 1, buf.getvalue()[-300:])

    def test_item_86s_rename_is_what_broke_it(self):
        """The two labels, and the fact that they produce two different filenames. This is the
        whole defect in one assertion, and it is why the name may not be typed on either side."""
        old = TCB.served_path_for({"scan_date": "broker_top_1500"})
        new = TCB.served_path_for({"scan_date": "live_universe_top_1500"})
        self.assertNotEqual(old, new)
        self.assertTrue(old.endswith("served_broker_top_1500.json"))
        self.assertTrue(new.endswith("served_live_universe_top_1500.json"))

    def test_the_workflow_asks_and_refuses(self):
        src = io.open(os.path.join(REPO, "pending_workflows", "auto-scan.yml"),
                      encoding="utf-8").read()
        i = src.index("Crawl Form 4 for the served universe")
        step = src[i:i + 2000]
        code = "\n".join(l for l in step.splitlines() if not l.lstrip().startswith("#"))
        self.assertIn("--print-served-path", code)
        self.assertNotIn("served_broker_top_1500.json", code)
        self.assertIn("::error::could not resolve the served snapshot path", step)


# =============================================================================================
class TheTwoLeftoversAreReportedHonestly(unittest.TestCase):
    """#5, as assertions rather than prose, so the report cannot drift from the tree."""

    def test_the_pending_recorder_still_carries_the_fetch_depth(self):
        src = io.open(os.path.join(REPO, "pending_workflows", "valreads-record.yml"),
                      encoding="utf-8").read()
        self.assertIn("fetch-depth: 0", src)

    def test_the_recorders_guard_reports_unverifiable_in_a_shallow_clone(self):
        """Why the install is an UPGRADE rather than a blocker: item 86's test-side fix is what
        unblocked the weekly commit, and it is working -- the 2026-11-22 run reads
        `OK (skipped=1)` with "Commit the week -> success". `fetch-depth: 0` turns that skip
        into a real check; it does not rescue anything."""
        src = io.open(os.path.join(REPO, "tests", "test_valreads.py"), encoding="utf-8").read()
        self.assertIn("is-shallow-repository", src)
        self.assertIn("land gate", src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
