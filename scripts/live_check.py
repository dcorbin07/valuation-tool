# -*- coding: utf-8 -*-
"""ITEM 30 — EXERCISE EVERY USER-FACING FEATURE ON THE LIVE SITE, DAILY.

**WHY THIS EXISTS, AS A MEASUREMENT RATHER THAN A WORRY.** Three features were dead on the live
service for weeks and nobody could have known from the inside:

  * the Dip Detector measured ZERO names for two months (items 19 and 23) while the page said
    "no name cleared", which is a positive assertion of absence derived from a measurement that
    did not happen;
  * `/admin/score-alerts` answered a bare HTTP 500 to its only authorised caller, and the test
    suite was 10 of 10 green because every assertion tested a REFUSAL path (item 27);
  * the weekly theme-cache job had never once started, failing three seconds in on a missing
    directory, so `institutional` and `insider` have contributed nothing to the live score for
    the life of the job (item 28).

Every one of those was found by a person using the site, not by a test. **A suite proves the code
does what the code says; only the live service can prove the product does anything at all.**

## WHAT "FAILS ON BEHAVIOUR, NOT WORDING" MEANS HERE

Each check asserts a NUMBER or a FILE TYPE, and prints it whether it passes or fails, so a
degradation is visible before it crosses a threshold. Specifically:

  * freshness is `scan_date == last_closed_session()`, from the project's own market calendar —
    which knows the holidays, so this does not fail on Thanksgiving the way a weekday test would;
  * an export is checked by its MAGIC BYTES (`PK` for xlsx, `%PDF-` for pdf), because this app
    returns `200` with a JSON error body on failure and a JSON error is "non-empty";
  * a not-found ticker is checked for its STATUS, because the defect it guards was a `200`
    carrying a score of 40 and a recommendation of "Reduce" for a company nobody identified;
  * the two alert surfaces are compared to EACH OTHER, because they disagreed by exactly the 8
    rows one of them was mis-classifying.

## THE THREE RULES THIS FILE OBEYS

**1. PUBLIC ENDPOINTS ONLY, NO TOKEN.** Nothing here can write, and nothing here needs a secret.
A checker that needs the admin token is one that cannot run from a public runner without putting
a credential somewhere, and it would also be able to mutate the thing it is checking.

**2. A SKIP IS NOT A PASS.** `/api/signals` cannot be checked against market hours on a weekend;
that prints `SKIP` with its reason, is counted separately, and is never added to the pass total.
This project has paid for the other convention more than once — a guard whose only real execution
is skipped is the defect, not a limitation of it.

**3. STDLIB ONLY.** `urllib` rather than `requests`, so the workflow needs a checkout and nothing
else — no `pip install`, no lockfile, no dependency that can fail on a runner and be mistaken for
the site being down.

    python scripts/live_check.py                  # against https://valquo.co
    python scripts/live_check.py --base http://127.0.0.1:5000
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from valuation.screener import market_session as MS   # noqa: E402  (stdlib-only module)
# RULE 3 IS ABOUT `pip install`, NOT ABOUT PROJECT MODULES -- and that was MEASURED rather
# than assumed before importing this one: `valuation.edge.valquo_index`'s module-level
# imports are `datetime`, `json`, `os` and `typing`, and importing it pulls in ZERO
# third-party modules (checked against `sys.stdlib_module_names`). Everything heavy in that
# module is imported inside the functions that need it, none of which run here.
from valuation.edge import valquo_index as VI          # noqa: E402  (stdlib-only module)

DEFAULT_BASE = "https://valquo.co"

#: Generous on purpose. US equities trade 13:30-20:00 UTC in EDT and 14:30-21:00 in EST, and this
#: band spans both plus a margin, because the point of the check is "the intraday feed ran during
#: a session today" and NOT "the clock is correct about daylight saving". A narrow band would fail
#: twice a year for a reason that has nothing to do with the product.
MARKET_OPEN_UTC = _dt.time(13, 0)
MARKET_CLOSE_UTC = _dt.time(21, 30)

#: Checked on the RENDERED Index card. `undefined` is a key that does not exist reaching the page
#: as a string; `Roth/IRA): highest` is the tail of a sentence describing an account type the
#: Index is not. Both were live defects (item 21).
BANNED_IN_CARD = ("undefined", "Roth/IRA): highest")


# =============================================================================================
# plumbing
# =============================================================================================
class Report:
    """One line per check, and the exit code."""

    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.skipped = 0
        self.lines = []

    def ok(self, name, detail):
        self.passed += 1
        self._emit("PASS", name, detail)

    def bad(self, name, detail):
        self.failed += 1
        self._emit("FAIL", name, detail)

    def skip(self, name, detail):
        # COUNTED SEPARATELY AND NEVER AS A PASS. A skip that reads as success is how a check
        # stops being a check.
        self.skipped += 1
        self._emit("SKIP", name, detail)

    def _emit(self, verdict, name, detail):
        line = "%-4s  %-44s %s" % (verdict, name, detail)
        self.lines.append(line)
        print(line, flush=True)

    def finish(self):
        print("-" * 100, flush=True)
        print("%d passed, %d failed, %d skipped" % (self.passed, self.failed, self.skipped),
              flush=True)
        if self.skipped:
            print("a SKIP is not a PASS — the reason is on its line above", flush=True)
        return 1 if self.failed else 0


def _opener():
    # The site is HTTPS with a normal certificate; this exists so a corporate proxy with its own
    # CA does not look like an outage. It is NOT a verification bypass: the default context is
    # used unless the environment explicitly asks otherwise.
    ctx = ssl.create_default_context()
    if (os.environ.get("LIVE_CHECK_INSECURE") or "").strip() == "1":
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx))


def fetch(base, path, *, method="GET", body=None, timeout=240):
    """Return (status, bytes, content_type). Never raises on an HTTP error status."""
    url = base.rstrip("/") + path
    data = None
    headers = {"User-Agent": "valquo-live-check/1.0"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with _opener().open(req, timeout=timeout) as r:
            return r.status, r.read(), (r.headers.get("Content-Type") or "")
    except urllib.error.HTTPError as e:
        return e.code, (e.read() or b""), (e.headers.get("Content-Type") or "")
    except Exception as e:                                           # noqa: BLE001
        return 0, ("%s: %s" % (type(e).__name__, e)).encode("utf-8"), ""


def get_json(base, path, **kw):
    code, raw, _ = fetch(base, path, **kw)
    try:
        return code, json.loads(raw.decode("utf-8"))
    except Exception:                                                # noqa: BLE001
        return code, None


# =============================================================================================
# the checks
# =============================================================================================
def check_hot_list(base, rep, session):
    code, d = get_json(base, "/api/hotstocks")
    if code != 200 or not d:
        rep.bad("hot list reachable", "HTTP %s" % code)
        return
    rows = d.get("rows") or []
    rep.ok("hot list reachable", "HTTP 200, %d rows" % len(rows)) if rows else \
        rep.bad("hot list reachable", "HTTP 200 but 0 rows")

    scan = str(d.get("scan_date") or "")
    want = session.isoformat() if session else "?"
    if scan == want:
        rep.ok("hot list is fresh", "scan_date %s == last session" % scan)
    else:
        # A SCAN IS NOT MISSING UNTIL IT IS DUE, and this check had no due rule at all.
        #
        # The scan runs at 22:23 and 23:41 UTC on the session day -- after the close, because the
        # ranking needs it -- and GitHub delivers these crons hours late. On 2026-11-02 this
        # check itself was the 13:45Z cron delivered at 22:27Z, 8.7 hours late, and it then
        # demanded Monday's scan: measured afterwards, the live `scan_date` IS 2026-11-02, so the
        # scan published later that same evening and the check was simply early. `PT-GAPDUE`'s
        # shape, and the second time this repo has paid for it.
        #
        # BEFORE THE DEADLINE IT ASSERTS THE PREVIOUS SESSION RATHER THAN SKIPPING -- the
        # track-row rule's own lesson, verbatim: a skip asserts nothing, and a scanner that died
        # a week ago would pass. The previous session's scan IS due by then, so there is always
        # something to assert.
        due = _due_the_morning_after(session, HOT_SCAN_DUE_UTC_HOUR, HOT_SCAN_DUE_UTC_MINUTE)
        prev = _previous_session(session)
        pw = prev.isoformat() if prev else None
        if due is not None and _utcnow() < due and pw and scan == pw:
            rep.ok("hot list is fresh",
                   "scan_date %s; %s is not due until %s UTC (the scan runs after the close and "
                   "GitHub delivers it late)"
                   % (pw, want, due.strftime("%Y-%m-%d %H:%M")))
        elif due is not None and _utcnow() < due:
            rep.bad("hot list is fresh",
                    "scan_date %s, and %s was already due; %s is not due until %s UTC"
                    % (scan or "(none)", pw or "(no previous session)", want,
                       due.strftime("%Y-%m-%d %H:%M")))
        else:
            rep.bad("hot list is fresh",
                    "scan_date %s, last session %s" % (scan or "(none)", want))

    tc = (d.get("health") or {}).get("theme_contributing") or {}
    for theme in ("institutional", "insider", "capital_discipline"):
        v = tc.get(theme)
        got = "%.2f" % v if isinstance(v, (int, float)) else repr(v)
        if isinstance(v, (int, float)) and v > 0.5:
            rep.ok("theme contributes: %s" % theme, got)
        else:
            rep.bad("theme contributes: %s" % theme, "%s (want > 0.50)" % got)


def check_dip(base, rep):
    code, d = get_json(base, "/api/dip?min_drawdown=0.10")
    if code != 200 or not d:
        rep.bad("dip detector reachable", "HTTP %s" % code)
        return
    elig = int(d.get("n_eligible") or 0)
    meas = int(d.get("n_measured") or 0)
    rows = len(d.get("rows") or [])
    capped = d.get("capped")
    rep.ok("dip detector reachable", "HTTP 200, %d eligible" % elig)

    # REPOINTED AGAIN 2026-10-07, AND THE PREVIOUS VERSION IS WHY. It asserted that the budget
    # was spent on names that QUALIFY and that the shortfall was REPORTED -- both true of the
    # broken state, so it printed "PASS dip spends its budget on qualifying names - 12 of 218
    # qualifiers valued, 206 reported as capped" while the page showed two rows. **A check that
    # passes on the state it was written to catch is worse than no check**, because it is read
    # as evidence the thing works. That is the defect this whole file exists to prevent, and I
    # wrote it into the file.
    #
    # THE REAL PROPERTY IS AN IDENTITY OVER THE QUALIFYING SET, AND IT CANNOT BE SATISFIED BY A
    # DISCLOSURE. Every name the screen values ends in exactly one of four places, so:
    #
    #     n_qualified_on_depth == rows + n_unmeasured + rejected_health + rejected_shallow
    #                              + n_health_not_scored
    #
    # with `capped` ZERO. A capped screen fails it by construction, which is the point: the
    # nightly precompute serves the whole qualifying set and nothing can be dropped quietly.
    #
    # THE FIFTH BUCKET IS DON'S (DECISIONS.md, 2026-10-07): names whose ONLY failing check is a
    # health sub-score the model withheld by regime are shown in their own group instead of
    # counted as a health failure. It is in the identity because that is the whole hazard of
    # adding a group -- a name that leaves `rejected_health` and arrives nowhere is exactly the
    # silent drop this identity exists to catch, and it would LOOK like a smaller rejection
    # count, i.e. like an improvement.
    #
    # `n_health_not_scored_shallow` IS NOT IN THE IDENTITY. It is a SUB-COUNT of
    # `rejected_shallow` -- an excused name that is too shallow is a shallow name -- so adding
    # it would double-count and fail on a correct screen, the same trap `rejected_checks`
    # already sprang on the previous version of this check.
    #
    # `rejected_checks` IS DELIBERATELY NOT IN THE IDENTITY, and the task's wording includes it.
    # That counter is the ROW-LEVEL site -- rows the SNAPSHOT refused, rejected while the
    # eligible set is being formed and before anything qualifies on depth -- so adding it would
    # make the identity wrong by exactly its value and the check would fail on a correct screen.
    # It is printed beside the identity instead.
    qual = d.get("n_qualified_on_depth")
    parts = {k: d.get(k) for k in ("n_unmeasured", "rejected_health", "rejected_shallow",
                                   "n_health_not_scored")}
    missing = [k for k, v in parts.items() if v is None]
    if qual is None or missing:
        rep.bad("dip serves every qualifying name",
                "the payload cannot be checked: n_qualified_on_depth=%s, missing %s"
                % (qual, ", ".join(missing) or "nothing"))
    elif capped:
        rep.bad("dip serves every qualifying name",
                "%s of %s qualifiers valued and %s CAPPED -- the request is still spending a "
                "budget instead of serving the nightly precompute (dip_source=%s)"
                % (meas, qual, capped, d.get("dip_source")))
    else:
        total = rows + parts["n_unmeasured"] + parts["rejected_health"] \
            + parts["rejected_shallow"] + parts["n_health_not_scored"]
        detail = ("%s qualifying = %s rows + %s unmeasured + %s health + %s shallow "
                  "+ %s health-not-scored (source %s, %s rejected earlier by row-level checks, "
                  "%s of the shallow were health-not-scored)"
                  % (qual, rows, parts["n_unmeasured"], parts["rejected_health"],
                     parts["rejected_shallow"], parts["n_health_not_scored"],
                     d.get("dip_source"), d.get("rejected_checks"),
                     d.get("n_health_not_scored_shallow")))
        if total == qual:
            rep.ok("dip serves every qualifying name", detail)
        else:
            rep.bad("dip serves every qualifying name",
                    "the counts do not add up: %s != %s -- %s" % (total, qual, detail))

    # ITEM 39 -- A DEAD PRIMARY MUST NOT BE SURVIVABLE IN SILENCE.
    #
    # On 2026-10-07 the engine's 52-week high came back EMPTY for all 218 names the screen
    # valued. Every check here passed: the identity closed, `capped` was 0, rows were served --
    # because item 36's scan-ratio fallback was carrying the whole screen. That fallback is
    # correct and is why the page kept working; what it must not do is make the thing it
    # replaced unobservable. **A rescue that hides what it rescued from is how a one-vendor
    # dependency becomes permanent.**
    #
    # THE CONDITION IS ZERO-WHILE-QUALIFYING, not a ratio, and deliberately so. Coverage varies
    # with the vendor's mood every single day -- 114 of 236 one run, 0 the next -- so any
    # fractional bar would be a bar on the weather and would be switched off inside a week
    # (`MA21`'s cry-wolf rule). ZERO while names qualify is categorical: it cannot happen while
    # the primary is alive, and it is exactly the state that went unnoticed.
    #
    # ABSENT IS NOT ZERO. A payload with no counter cannot be checked and says so, which is the
    # same rule the identity above follows -- reading a missing counter as 0 would fail every
    # deploy that predates the field, and reading it as "fine" would reinstate the blindness.
    n_high = d.get("n_high_from_engine")
    if n_high is None:
        rep.bad("dip has a live 52-week-high source",
                "the payload carries no n_high_from_engine, so a dead primary cannot be "
                "detected (deploy predates item 39?)")
    elif qual and not n_high:
        rep.bad("dip has a live 52-week-high source",
                "the engine priced NO history for any of the %s qualifying names -- the screen "
                "is running entirely on the scan's own 52-week ratio. Reasons: %s"
                % (qual, d.get("high_reasons") or "none recorded"))
    else:
        rep.ok("dip has a live 52-week-high source",
               "%s of %s qualifying names carry an engine 52-week high (by source %s, by basis "
               "%s)" % (n_high, qual, d.get("high_by_source") or {},
                        d.get("high_by_basis") or {}))

    if rows:
        rep.ok("dip returns rows at 10% depth", "%d rows" % rows)
    else:
        rep.bad("dip returns rows at 10% depth", "0 rows from %d eligible" % elig)

    # REPOINTED 2026-10-07. This demanded `n_unmeasured` be ZERO, which passed only because the
    # screen valued 12 names per request and those 12 happened to carry a 52-week high. Serving
    # the whole qualifying set makes the real figure visible: 90 of 210 on the 2026-10-06 scan
    # carry NO drawdown, 59 of them the names whose snapshot has no `high_prox` either -- the
    # same missing datum from the same upstream, showing in both places.
    #
    # DEMANDING ZERO IS DEMANDING THE FEED BE COMPLETE, so it would now fail every day for a
    # reason no change to this product can fix. What the check is FOR is the partial wiring
    # failure -- 229 names once raised the same error and each was counted "unmeasured", which
    # read as a data gap -- and that shows as unmeasured EQUALLING the qualifying set. So the
    # property is: the counter is present, and it is not the whole population.
    #
    # The identity above already proves nothing is lost; this is the separate claim that
    # something was actually measured.
    un = d.get("n_unmeasured")
    if un is None:
        rep.bad("dip reports its unmeasured names",
                "n_unmeasured is absent, so an unmeasured name cannot be told from a name that "
                "is not in a drawdown")
    elif qual and un >= qual:
        rep.bad("dip reports its unmeasured names",
                "every one of the %s qualifying names came back unmeasured -- that is a wiring "
                "failure, not a data gap" % qual)
    else:
        rep.ok("dip reports its unmeasured names",
               "n_unmeasured %s of %s qualifying (no 52-week high, so no drawdown is computable "
               "for them from either source)" % (un, qual))


def _render_card(payload):
    """The REAL renderer against a stub DOM, or None when node is absent.

    Returns the card's text. `None` means UNCHECKED, and the caller says so rather than passing.
    """
    import shutil
    import subprocess
    import tempfile
    node = shutil.which("node")
    if not node:
        return None
    js = os.path.join(ROOT, "valuation", "web", "static", "app.js")
    if not os.path.exists(js):
        return None
    harness = r"""
const fs = require('fs');
const els = {};
function el(id) {
  if (!els[id]) els[id] = {id: id, innerHTML: "", value: "",
                           set textContent(v) { this.innerHTML = String(v); },
                           get textContent() { return this.innerHTML; }};
  return els[id];
}
global.document = {getElementById: (id) => el(id), querySelectorAll: () => [],
                   querySelector: () => null, addEventListener: () => {},
                   createElement: () => el("_tmp")};
global.window = {addEventListener: () => {}, location: {search: "", href: ""},
                 matchMedia: () => ({matches: false, addEventListener: () => {}})};
global.localStorage = {getItem: () => null, setItem: () => {}, removeItem: () => {}};
global.navigator = {userAgent: "node"};
global.fetch = () => Promise.reject(new Error("no network in the harness"));
const src = fs.readFileSync(process.argv[2], 'utf8');
eval(src + "\nglobal.__render = (typeof _renderValquoIndex === 'function') ? _renderValquoIndex : null;");
if (!global.__render) { console.log("__NO_RENDERER__"); process.exit(0); }
const d = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
try { global.__render(d); } catch (e) { console.log("__THREW__ " + e.message); process.exit(0); }
let out = "";
for (const k of Object.keys(els)) out += (els[k].innerHTML || "") + "\n";
console.log(out);
"""
    with tempfile.TemporaryDirectory() as tmp:
        hp = os.path.join(tmp, "h.js")
        pp = os.path.join(tmp, "p.json")
        with open(hp, "w", encoding="utf-8") as fh:
            fh.write(harness)
        with open(pp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh)
        try:
            r = subprocess.run([node, hp, js, pp], capture_output=True, text=True,
                               errors="replace", timeout=60)
        except Exception:                                            # noqa: BLE001
            return None
        return r.stdout or ""


def check_index(base, rep):
    code, d = get_json(base, "/api/valquo-index")
    if code != 200 or not d:
        rep.bad("Index payload reachable", "HTTP %s" % code)
        return
    rep.ok("Index payload reachable", "HTTP 200")

    # THE BOOK IN FORCE, not a preview of another account type (item 21).
    card = d.get("card") or {}
    if d.get("is_preview") is False and card.get("is_tracked_construction") is True:
        rep.ok("Index shows the book in force",
               "construction %s, is_preview False" % card.get("construction"))
    else:
        rep.bad("Index shows the book in force",
                "is_preview %r, is_tracked %r, construction %r"
                % (d.get("is_preview"), card.get("is_tracked_construction"),
                   card.get("construction")))

    # ---- IS THIS THE CONTRACT-BOUND INDEX? [item 82] ----------------------------------
    #
    # THIS CHECK USED TO READ `n >= 85`, AND ON 2026-10-26 IT FAILED A CORRECT BOOK. The
    # 2026-10-22 rebalance formed 81 names and conforms; the contract floor is 50; the
    # rebalance door accepted it. So the checker was asserting the size of the PREVIOUS
    # book -- 86 names formed 2026-07-30 -- as though it were the rule, and a rebalance is
    # exactly the event that moves it. It would have failed on both weekday runs until
    # changed, which is the way an alert channel teaches its reader to ignore it (`MA21`).
    #
    # **THE RULE IS NOW THE DOOR'S OWN, CALLED RATHER THAN RESTATED.** `conformance` is the
    # same function `index_mark.append_rebalance` refuses on, and the two inputs are derived
    # here exactly as that door derives them: the position count, and the largest weight
    # NORMALISED by the weights' own sum. Neither 50 nor 8% is typed here, so the next
    # change to either moves this check with it; and 81 is not typed either, so this cannot
    # become a different assertion about today's book.
    #
    # IT IS STRICTLY STRONGER THAN THE COUNT IT REPLACES, not merely looser: a truncated
    # book still fails on the floor, AND a book with one runaway position now fails on the
    # cap, which `n >= 85` could never see.
    n = int(d.get("n_positions") or 0)
    _w = [p.get("weight") for p in (d.get("positions") or [])
          if isinstance(p.get("weight"), (int, float))]
    if not _w:
        # NOT "CONFORMS BY DEFAULT". A payload with no weights cannot be scored against the
        # cap, and reading an absent input as a passing one is how a check comes to certify
        # nothing at all.
        rep.bad("Index is the contract-bound book",
                "the payload carries %d positions and NO numeric weights, so the cap "
                "condition cannot be evaluated" % n)
    else:
        _c = VI.conformance(n, max(_w) / (sum(_w) or 1.0)) or {}
        _d = ("n_positions %d against the contract floor of %s, largest weight %.4f "
              "against the %.0f%% cap"
              % (n, _c.get("min_positions"), max(_w) / (sum(_w) or 1.0),
                 100.0 * float(_c.get("max_weight") or 0.0)))
        # BRANCHED ON `conforms`, NOT ON `why_not` BEING EMPTY -- the MIN_NAMES clause can
        # add a reason without flipping the verdict, so the two are not interchangeable.
        if _c.get("conforms"):
            rep.ok("Index is the contract-bound book", _d)
        else:
            rep.bad("Index is the contract-bound book",
                    "%s -- %s" % (_d, "; ".join(_c.get("why_not") or ["conformance refused"])))

    ws = [p.get("weight") for p in (d.get("positions") or [])
          if isinstance(p.get("weight"), (int, float))]
    total = sum(ws)
    if ws and abs(total - 1.0) <= 0.01:
        rep.ok("Index weights sum to 1", "%.6f over %d positions" % (total, len(ws)))
    else:
        rep.bad("Index weights sum to 1", "%.6f over %d positions" % (total, len(ws)))

    card_text = _render_card(d)
    if card_text is None:
        rep.skip("Index card renders clean",
                 "node is absent — the RENDERED card is UNCHECKED on this machine")
    elif "__NO_RENDERER__" in card_text:
        rep.bad("Index card renders clean", "_renderValquoIndex not found in app.js")
    elif "__THREW__" in card_text:
        rep.bad("Index card renders clean", card_text.strip()[:120])
    else:
        hits = [b for b in BANNED_IN_CARD if b in card_text]
        if hits:
            rep.bad("Index card renders clean", "renders %r" % hits)
        else:
            rep.ok("Index card renders clean",
                   "%d chars, none of %d banned strings" % (len(card_text), len(BANNED_IN_CARD)))


#: When a session's track row falls due: NOON UTC the morning after.
#:
#: `track-row.yml` schedules 03:07 and 04:37 UTC on Tue-Sat, and GitHub's free scheduler delays
#: those routinely -- measured delivery is 09:00-11:00 UTC, which is why that workflow carries a
#: backup cron at all. An earlier deadline (05:30 was the first cut here) is the cron time rather
#: than the DELIVERY time, so it still fires most mornings on a writer that is working.
#:
#: 12:00 is past the observed delivery window with room. Before it, the last session's row is
#: NOT YET DUE and the check falls back to requiring the session BEFORE it -- which keeps the
#: check asserting something rather than skipping, so a writer that stopped a week ago is still
#: caught at 02:00.
TRACK_ROW_DUE_UTC_HOUR = 12
TRACK_ROW_DUE_UTC_MINUTE = 0


def _utcnow():
    import datetime as _d
    return _d.datetime.now(_d.timezone.utc)


def _previous_session(session):
    """The trading session before `session`, from the project's own market calendar.

    `MS.last_closed_session` is the only authority on which days are sessions -- it knows the
    holidays -- so stepping back a weekday by hand here would be a second, wrong calendar, and
    wrong exactly on the mornings a false alarm is least welcome (the day after a holiday). That
    function already walks backwards past weekends and holidays, so asking it once from late on
    the day before the session is the whole answer.
    """
    import datetime as _d
    if session is None:
        return None
    # 23:00 UTC is after the ET close, so "the last session closed by then" is the day before
    # when it traded, and the trading day before that when it did not.
    return MS.last_closed_session(
        _d.datetime.combine(session - _d.timedelta(days=1), _d.time(23, 0),
                            tzinfo=_d.timezone.utc))


#: The hour, the morning AFTER a session, by which that session's hot-list scan must exist.
#:
#: **MEASURED, BECAUSE THE OBVIOUS RULE CRIED WOLF.** `auto-scan.yml` scans at 22:23 and 23:41
#: UTC on the session day -- after the close, because the ranking needs it -- and GitHub delivers
#: this repo's crons hours late. Measured on 2026-11-02 the five live-cycle crons were delivered
#: **7.3 to 9.4 hours** late, which is worse than the 3.45-7.48h band the workflows' own comments
#: record. So a session's scan can legitimately first appear in the small hours of the next
#: morning, and demanding it on the evening of the session itself is `PT-GAPDUE` exactly: the
#: 11-02 check ran at 22:27Z, demanded Monday's scan, and Monday's scan published later that
#: evening. 12:00 the next day is the same deadline the track-row rule uses, for the same reason.
HOT_SCAN_DUE_UTC_HOUR = 12
HOT_SCAN_DUE_UTC_MINUTE = 0


def _looks_like_a_date(s):
    """`YYYY-MM-DD` and nothing looser.

    The signals rule compares ISO date strings, which is exact -- but only for strings that ARE
    ISO dates. Without this, a `run_time` of `"never"` or `"n/a"` would sort ABOVE any date and
    read as a current feed, which is the one direction a staleness check must never fail in.
    """
    import datetime as _d
    try:
        _d.date.fromisoformat(str(s))
        return True
    except (TypeError, ValueError):
        return False


def _due_the_morning_after(session, hour, minute=0):
    """The UTC moment something owed for `session` stops being "not yet" and starts being late.

    ONE function for both deadlines (`B7`). Two copies of "the morning after a session" is two
    places to get the day roll wrong, and the roll is the only hard part.
    """
    import datetime as _d
    if session is None:
        return None
    nxt = session + _d.timedelta(days=1)
    return _d.datetime(nxt.year, nxt.month, nxt.day, hour, minute, tzinfo=_d.timezone.utc)


def _track_row_due_after(session):
    """The UTC moment a row for `session` stops being "not yet" and starts being missing."""
    import datetime as _d
    if session is None:
        return None
    return _due_the_morning_after(session, TRACK_ROW_DUE_UTC_HOUR, TRACK_ROW_DUE_UTC_MINUTE)


def check_index_track(base, rep, session):
    code, d = get_json(base, "/api/index-track")
    if code != 200 or not d:
        rep.bad("Index track reachable", "HTTP %s" % code)
        return
    series = d.get("series") or []
    rep.ok("Index track reachable", "HTTP 200, %d recorded rows" % len(series))
    want = session.isoformat() if session else None
    dates = [str(r.get("date") or "")[:10] for r in series]
    if want and want in dates:
        rep.ok("Index track has the last session", "row for %s" % want)
        return

    # A ROW IS NOT MISSING UNTIL IT IS DUE -- and a check that SKIPS instead asserts nothing.
    #
    # `track-row.yml` runs at 03:07 and 04:37 UTC Tue-Sat (the morning AFTER a session, since a
    # row needs that session's close) and GitHub delivers those 09:00-11:00. Demanding the last
    # session's row at 02:15 UTC is `PT-GAPDUE` exactly: `gap_report` counted the current day as
    # due from midnight, and a writer holding every row it could possibly have written still
    # read false on 11 of 11 trading-day mornings.
    #
    # BEFORE THE DEADLINE THE CHECK FALLS BACK TO THE SESSION BEFORE, RATHER THAN SKIPPING.
    # The first cut of this skipped, and a skip before noon every day is a check that asserts
    # nothing for half its runs -- a writer that died a week ago would pass. The previous
    # session's row IS due by then, so there is always something to assert.
    due = _track_row_due_after(session)
    if due is not None and _utcnow() < due:
        prev = _previous_session(session)
        pw = prev.isoformat() if prev else None
        if pw and pw in dates:
            rep.ok("Index track has the last session",
                   "row for %s; %s is not due until %s UTC (the writer runs the next morning)"
                   % (pw, want, due.strftime("%Y-%m-%d %H:%M")))
        else:
            rep.bad("Index track has the last session",
                    "no row for %s EITHER, and that one was due at %s UTC; latest is %s"
                    % (pw, due.strftime("%Y-%m-%d %H:%M"), dates[-1] if dates else "(none)"))
    else:
        rep.bad("Index track has the last session",
                "no row for %s; latest is %s" % (want, dates[-1] if dates else "(none)"))


def check_alert_surfaces(base, rep):
    c1, st = get_json(base, "/api/scream-track")
    c2, sc = get_json(base, "/api/options-scorecard")
    if c1 != 200 or st is None or c2 != 200 or sc is None:
        rep.bad("alert surfaces reachable", "scream-track %s, scorecard %s" % (c1, c2))
        return
    rep.ok("alert surfaces reachable", "HTTP 200 / 200")
    live = st.get("n_live")
    open_ = sc.get("n_open")
    # THEY DISAGREED BY EXACTLY THE 8 ROWS ONE OF THEM WAS MIS-CLASSIFYING (item 29), so the
    # check is that the two surfaces agree rather than that either matches a number typed here.
    if live is not None and live == open_:
        rep.ok("alert LIVE count agrees with n_open", "%s == %s" % (live, open_))
    else:
        rep.bad("alert LIVE count agrees with n_open",
                "scream-track n_live %r vs scorecard n_open %r" % (live, open_))


def check_valuations(base, rep):
    # ITEM 57 A2: the company-profile outage is counted ACROSS the names, not per name, and
    # the reason is what made it invisible for so long. A single name missing its industry is
    # ordinary -- plenty of filers carry no classification -- so a per-name check would have
    # to pass on it, and did. The outage's signature is that it hits EVERY name at once, and
    # that is only a fact about the set.
    _n_names, _n_degraded, _degraded = 0, 0, []
    for t in ("MSFT", "O", "NEE", "BRK.B"):
        code, d = get_json(base, "/api/value", method="POST", body={"ticker": t})
        fv = (d or {}).get("base_fair_value")
        if code == 200 and isinstance(fv, (int, float)) and fv > 0:
            regime = ((d or {}).get("classification") or {}).get("regime")
            rep.ok("value %s" % t, "fair value %.2f, regime %s" % (fv, regime))
        else:
            rep.bad("value %s" % t, "HTTP %s, base_fair_value %r" % (code, fv))
        if code == 200 and isinstance(d, dict):
            _n_names += 1
            co = d.get("company") or {}
            # THE SYMPTOM, NOT THE SENTENCE. A name equal to its own ticker is what
            # `yahoo.fetch` leaves behind when the profile does not answer, and it survives
            # any rewording of the warning text. `identity_fallback` is checked too, because
            # once the SEC fallback fills the name the ticker test stops firing -- and the
            # outage is still happening.
            idf = d.get("identity_fallback") or co.get("identity_fallback") or {}
            name_is_ticker = str(co.get("name") or "").upper() == str(t).upper()
            if name_is_ticker or idf.get("used"):
                _n_degraded += 1
                _degraded.append(t)

    # FAIL only when it is EVERY name. One or two is a data gap; all of them is an outage.
    if _n_names and _n_degraded >= _n_names:
        rep.bad("company profile source",
                "the provider's company profile did not answer for ANY of the %d names "
                "(%s) -- names/industries are on the SEC fallback; price and statements "
                "are unaffected" % (_n_names, ", ".join(_degraded)))
    elif _n_degraded:
        rep.ok("company profile source",
               "%d of %d names fell back to SEC for their profile (%s) -- a gap, not an "
               "outage" % (_n_degraded, _n_names, ", ".join(_degraded)))
    elif _n_names:
        rep.ok("company profile source", "all %d names carried a provider profile" % _n_names)

    # A COMPANY NOBODY IDENTIFIED MUST NOT GET A SCORE. This returned 200 with score 40 and
    # "Reduce" until item 25.
    code, d = get_json(base, "/api/value", method="POST", body={"ticker": "ZZZZQ"})
    score = ((d or {}).get("score") or {}).get("score")
    if code == 404 and score is None:
        rep.ok("value ZZZZQ is refused", "HTTP 404, no score")
    else:
        rep.bad("value ZZZZQ is refused", "HTTP %s, score %r" % (code, score))


def check_exports(base, rep):
    for kind, path, magic in (("xlsx", "/api/export/excel?ticker=MSFT", b"PK"),
                              ("pdf", "/api/export/pdf?ticker=MSFT", b"%PDF-")):
        code, raw, ctype = fetch(base, path)
        # MAGIC BYTES, NOT LENGTH. This app answers 200 with a JSON error body when an export
        # fails, and a JSON error is non-empty — so "non-empty" would pass on a broken export.
        if code == 200 and raw[:len(magic)] == magic and len(raw) > 2000:
            rep.ok("export %s" % kind, "%d bytes, starts %r" % (len(raw), magic))
        else:
            head = raw[:80].decode("utf-8", "replace")
            rep.bad("export %s" % kind,
                    "HTTP %s, %d bytes, starts %r" % (code, len(raw), head))


def check_signals(base, rep, now_utc):
    code, d = get_json(base, "/api/signals")
    if code != 200 or d is None:
        rep.bad("signals reachable", "HTTP %s" % code)
        return
    if d.get("empty"):
        rep.bad("signals reachable", "the feed is empty: %s" % str(d.get("message"))[:80])
        return
    rt = str(d.get("run_time") or "")
    rep.ok("signals reachable", "HTTP 200, run_time %s, %d rows"
           % (rt or "(none)", len(d.get("rows") or [])))

    today = now_utc.date()
    # THE CALENDAR DECIDES, NOT THE WEEKDAY: a market holiday is not a failure of the feed.
    if not MS.is_trading_day(today):
        rep.skip("signals ran during today's session",
                 "%s is not a trading day — nothing should have run" % today.isoformat())
        return
    # **THE OUTSIDE-THE-WINDOW SKIP IS GONE, AND REMOVING IT MAKES THIS CHECK STRONGER.**
    #
    # It existed because the old rule demanded a run TODAY inside 13:00-21:30Z, which is
    # unanswerable outside those hours. The age rule below is answerable at any hour, so the
    # skip now only costs coverage: the 2026-11-02 report shows `SKIP ... it is 22:27 UTC,
    # outside 13:00-21:30`, i.e. the evening check -- half of this job's runs -- asserted
    # nothing about the feed at all. A skip is not a pass, and a check that stands down for half
    # its runs is the shape `check_index_track`'s own docstring warns about: a feed that died a
    # week ago would have been reported only by the morning run, if that one happened to land
    # inside the band. On a non-trading day it still stands down, because nothing should have
    # run then -- that is a fact about the market, not a gap in what can be measured.
    # **THE FEED IS JUDGED ON HOW OLD IT IS, NOT ON WHAT TIME THE RUNNER HAPPENED TO START.**
    #
    # The old rule required the newest `run_time` to be TODAY and to fall inside 13:00-21:30Z,
    # and it failed the 2026-10-30 check for a reason that was not a product fault: the check ran
    # at 18:50:13Z and the intraday job ran 18:47:36 -> 18:59:54Z, so it demanded a feed that was
    # STILL BEING WRITTEN. Nine and a half minutes early.
    #
    # And the clock half of that rule was wrong about reality in general, which is why it is gone
    # rather than merely widened. GitHub decides when these jobs run, not this project: the
    # feed's own recorded times include 2026-10-29 23:27 and 2026-10-30 23:04, both well outside
    # the band, because a 13:23Z cron is routinely delivered 7-9 hours late. A feed produced at
    # 23:04 is still that day's feed, and a check that calls it a failure is measuring GitHub's
    # queue rather than the product.
    #
    # SO: no older than the PREVIOUS trading session. That asserts something on every run (no
    # vacuous skip), never fires on a late delivery, and catches a feed that has actually stopped
    # within one session. **THE LIMIT IS STATED RATHER THAN HIDDEN: one session of slack is the
    # price of GitHub's delivery, so a feed that dies today is reported tomorrow, not today.**
    # **"NO OLDER THAN" IS AN ORDERING, AND ITEM 86 WROTE IT AS TWO EQUALITY TESTS.**
    #
    # That cost the 2026-11-09 check its one FAIL: the feed was stamped `2026-11-07 00:11` -- a
    # SATURDAY, because Friday's 13:23Z cron was delivered past midnight UTC -- and the rule
    # asked only whether that string equalled today (11-09) or the previous session (11-06). It
    # equalled neither, so a feed NEWER than the previous session was reported as older than it.
    # A date is not a member of the session list just because it is recent, and a stamp that
    # falls on a weekend is the normal consequence of the delivery delay this rule exists to
    # tolerate.
    #
    # So the comparison is `>=` against the previous session, which is what the sentence above
    # always meant. Lexicographic is exact for ISO dates and needs no parsing of a vendor string
    # that might not be a date at all -- and a stamp that cannot be compared still FAILS, because
    # an unreadable `run_time` is not evidence that the feed ran.
    d10 = rt.partition(" ")[0]
    prev = _previous_session(today)
    pw = prev.isoformat() if prev else None
    if d10 == today.isoformat():
        rep.ok("signals feed is current", "run_time %s is today's" % rt)
    elif pw and _looks_like_a_date(d10) and d10 >= pw:
        rep.ok("signals feed is current",
               "run_time %s is no older than the previous session (%s); today's is not due yet "
               "(GitHub delivers the intraday crons hours late, so a stamp can land on a "
               "non-session day)" % (rt, pw))
    else:
        rep.bad("signals feed is current",
                "run_time %r is older than the previous session (%s)" % (rt, pw or "unknown"))


def check_pages(base, rep):
    """The pages a visitor actually opens. A 200 with HTML, not a redirect to an error."""
    for path, needle in (("/proof", b"RESEARCH DECILE"), ("/methodology", b"<html")):
        code, raw, _ = fetch(base, path)
        if code == 200 and needle in raw:
            rep.ok("page %s" % path, "HTTP 200, %d bytes" % len(raw))
        else:
            rep.bad("page %s" % path, "HTTP %s, %d bytes, needle %s"
                    % (code, len(raw), "present" if needle in raw else "ABSENT"))


# =============================================================================================
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Exercise the live site end to end.")
    ap.add_argument("--base", default=os.environ.get("LIVE_CHECK_BASE") or DEFAULT_BASE)
    a = ap.parse_args(argv)

    now_utc = _dt.datetime.now(_dt.timezone.utc).replace(tzinfo=None)
    session = MS.last_closed_session()
    state = MS.session_state()

    print("LIVE CHECK  %s" % a.base, flush=True)
    print("  now            %s UTC" % now_utc.strftime("%Y-%m-%d %H:%M"), flush=True)
    print("  last session   %s" % (session.isoformat() if session else "(none)"), flush=True)
    print("  session state  %s" % state.get("reason"), flush=True)
    print("-" * 100, flush=True)

    rep = Report()
    check_hot_list(a.base, rep, session)
    check_dip(a.base, rep)
    check_index(a.base, rep)
    check_index_track(a.base, rep, session)
    check_alert_surfaces(a.base, rep)
    check_valuations(a.base, rep)
    check_exports(a.base, rep)
    check_signals(a.base, rep, now_utc)
    check_pages(a.base, rep)
    return rep.finish()


if __name__ == "__main__":
    sys.exit(main())
