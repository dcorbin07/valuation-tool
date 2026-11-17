# PROMPT — app fixer — 2026-11-12 — item 87: three new failures since item 86, and has the paper rebalance closed?

Read `C:\Users\donni\Downloads\valuation-tool\DECISIONS.md` (this exact path) first. **Do not edit
`DECISIONS.md`.** Read each run's own log before deciding anything. Item 86 is the context.

## 1. The weekly theme refresh got further and still failed (Sunday 2026-11-08)

`Auto scans` run `42488973542`: item 86's fix worked — all three crawl shards succeeded. Then
`themes-assemble` failed at **"Crawl Form 4 for the served universe"** after 24 seconds, so the
cache was neither assembled nor published.

- Find and fix the cause. Check whether it is another Tradier-era dependency, as the shards were.
- Report what the live score reads now: the cache's age against its 120-day limit, and the
  `theme contributes` figures.

## 2. The intraday signals scan failed in 3 seconds (2026-11-12 01:56Z)

`Auto scans` run `43137927570`, job `intraday`, step "Scan intraday signals and push the feed".

- A late-delivered cron running after the close? A data source? A code error? Read the log, then
  check whether the other intraday runs since 11-05 pass.
- If it is a cron delivered after hours, the right answer is a quiet no-op, not a failure alert.

## 3. LIVE CHECK failed again (2026-11-09 23:08Z, run `42717994168`)

This is after item 86's due-time fixes. List every FAIL line from the report. Fix real faults in
the product and false alarms in the check, and say which each was.

## 4. Did the paper account finish the 2026-10-22 rebalance?

Item 86 left it six orders short (VLO the only real gap), because cycles were landing after the
15:45 orders window. From the newest cycle bodies, report whether the event is closed, plus cash,
the gap to targets, and any rejected orders. If cycles keep missing the window, say what would fix
it.

## 5. Two leftovers to confirm

- Item 86 queued `fetch-depth: 0` for `valreads-record.yml` in `pending_workflows/`. Say whether
  it still needs installing; Don will run `update_main.bat` then `install_workflows.bat`.
- `rebalance_build_2026-10-22.py` is in the repo by accident. Say whether removing it needs
  anything beyond deleting the file.

## Done

On origin/main, with a plain-words summary for Don, one line per item. No key printed, no live
order, no percentage changed, nothing appended to the record by hand, no direct `.github` change.
