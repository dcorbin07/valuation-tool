# PROMPT — app fixer — 2026-11-02 — item 86: three jobs failed since 10-29; and confirm the paper rebalance finished

Read `C:\Users\donni\Downloads\valuation-tool\DECISIONS.md` (this exact path) first. **Do not edit
`DECISIONS.md`.** Each failure posted to #valquo-alerts. Read each run's own log or artifact before
deciding anything.

## 1. The weekly theme crawl failed on all three shards (Sunday 2026-11-01)

`Auto scans` run `41315260166`: the jobs `themes (0)`, `themes (1)` and `themes (2)` each failed at
"Crawl shard N" within **2–3 seconds**, so `themes-assemble` was skipped.

- A failure that fast is a setup or code error, not a slow source. Find it and fix it.
- Say what the live score is reading meanwhile: last week's cache, a partial one, or none. Say
  whether `institutional` and `insider` still contribute — the LIVE CHECK's own
  `theme contributes` lines.
- Say whether a manual `kind: themes` run is safe and needed before next Sunday. Give Don the
  exact click path if so; do not trigger it yourself.

## 2. `valreads-record` recorded the week and then did not commit it (Sunday 2026-11-01)

Run `41315216056`: "Run the recorder" succeeded after 27 minutes, then **"Suite" failed**, so
"Commit the week" was skipped.

- Find which test failed and why.
- Say whether this week's record is lost or recoverable, and how. A late re-run must stay
  append-only and must not backfill anything the contract forbids.
- Fix the cause.

## 3. LIVE CHECK failed on 2026-10-30 (run `41110274417`) and 2026-11-02 (run `41537432163`)

Both were scheduled runs, and the runs in between passed.

- Read both reports and list every FAIL line.
- A likely suspect, **to verify, not assume**: the 11-02 run started at 22:27Z — before that
  evening's hot-list scan published (cron 22:23Z, a scan takes ~17 minutes) — while GitHub delivers
  this repo's morning cron hours late. The check would then demand Monday's hot list before it was
  due. That is `PT-GAPDUE`'s shape, and the fix is a due-time rule like the track-row check's, not
  a looser check.
- Fix whatever the reports show. A real failure is fixed in the product; a false alarm is fixed in
  the check. Say which each one was.

## 4. Did the paper account finish the 2026-10-22 rebalance?

The restored `live-cycle.yml` uploads each cycle's body again. From the newest bodies, report:

- whether the 10-22 event is closed;
- cash (it should be zero or above, never negative), equity, and how far holdings are from the
  Index targets;
- any rejected or never-filled orders.

## Done

On origin/main, with a plain-words summary for Don covering all four. No key printed, no live
order, no percentage changed, nothing appended to the record by hand, no direct `.github` change
(use `pending_workflows/` if a workflow must change, and tell Don to run the installer).
