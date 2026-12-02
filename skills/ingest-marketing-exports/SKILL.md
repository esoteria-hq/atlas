---
name: ingest-marketing-exports
description: "Use before every marketing report, reporting ask and spend check, and whenever new ad platform data lands. Reads every signed-in ad platform live first, then the export files (a CSV, a sheet, a Drive file), maps and validates columns against the column map, dedupes, normalizes dates and currency, and keeps a ledger with each number's source in the Project's analytics folder."
---

# Ingest exports

Every number Atlas reports on paid media comes from here. Nothing is typed from memory.

The `analytics/` folder this skill and the report skills use (the accounts list, column map,
ledger, metrics history, checks and fixes) lives in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it. When `analytics/accounts.md` isn't
there yet, ask the user which ad platforms and accounts they run and where their exports land,
and write it.

## When to use
On every report, every reporting ask, every spend check, and whenever the user says new data has
landed.

## Source order, every run
1. **Every signed-in platform, read live in the cloud computer's browser.** For each platform in
   `analytics/accounts.md`: open its reporting view, set the date range the job needs, set the breakdown to
   campaign and day, read the table, and screenshot the view with the date range visible. Write
   the rows to the ledger tagged source live, with the platform, the view, and the read date. A
   login wall means the session expired, so handle it per read-dashboards-without-a-connector (the user signs in again with Take over,
   RequestTakeOver) rather than guessing.
2. **Exports**, for every platform that is not signed in, and for history older than the platform
   view offers. Steps 1 through 10 below.
3. **Nothing for a period.** Say which platform and which date range is missing and stop. Do not
   estimate, do not carry a previous period forward, and do not fill a gap from the ledger.

Live and export rows for the same platform, date, and campaign are the same key, so the dedupe
rule below applies across sources. The live read wins, because it is the platform's own current
number, and the drop is recorded in the check file.

## Where exports come from
In this order, stopping at the first that has a file newer than the last ingest:
1. The Google Drive folder the user named (`analytics/accounts.md`), read with
   SearchConnectedFiles and ReadConnectedFile.
2. The Google Sheet and tab the user named there.
3. A file the user sent in chat, read with ReadMessageFile.
4. Nothing. Then the rule in source order 3 applies.

A spreadsheet that won't parse gets one ask for a CSV. A sheet link you can't open gets one ask
for a paste.

## Steps (export path)
1. List candidate files with their modified dates. Take the newest per platform that is not
   already recorded in `analytics/exports/index.md`.
2. Copy the file unchanged to `analytics/exports/<platform>/`<YYYY-MM-DD>-<name> and add
   a line to exports/index.md: file, platform, date range covered, row count, ingest date.
3. Validate the header row against `analytics/column-map.md` for that platform. Required:
   a date column, a campaign column, impressions, clicks, cost. Recommended: ad set, conversions,
   conversion value, the named conversion column, device, and country when present.
   Expect the same field under different names: Cost, Amount spent and Amount spent (USD) are
   all spend; Impr. is impressions; Results, Conversions and Website purchases are all
   conversions, with the exact conversion name kept. Meta gives both Link clicks and Clicks
   (all): ask once which one the user reports on and record the answer in the column map.
4. On a mismatch, stop for that file and report it: the expected column, the header actually
   found, and the two or three closest candidates. Ask the user to confirm the mapping once, then
   update column-map.md. Never guess a mapping that changes what a number means, and never map a
   second conversion column onto the first. Never guess a currency, a timezone or an attribution window either. For a
   platform mapped the first time, show the map as a table (their header, the field it becomes,
   one sample value) and take one round of edits before saving it.
5. Normalize dates to YYYY-MM-DD. Platform exports use several formats, so read the column as text
   and parse it explicitly rather than letting a tool infer it. Reject a row whose date does not
   parse and count it under rows dropped.
6. Normalize currency: read the currency from the export or the column map, keep the code with the
   number everywhere, and never convert between currencies. Strip thousands separators and
   currency symbols. Micros columns (cost in micros) are divided by 1,000,000 and the conversion
   is noted in exports/index.md.
7. Dedupe on the key date plus platform plus campaign plus ad set. When two rows share a key,
   the row from the newer export wins and the older is dropped. Count and report duplicates
   dropped. A re-export of an overlapping range is normal and must not double count spend.
8. Append to `analytics/ledger.csv`, one row per date per campaign, with the raw columns
   as ingested plus the source. The source column reads `live <platform> <view> <read date>` or
   `export <file name> <ingest date>`, and it travels with the number into every report.
9. Rebuild `analytics/metrics-history.csv`, one row per period per platform per campaign,
   for the periods the ledger now covers, with the derived metrics computed per the formulas
   below. Rebuild rather than patch so a late re-export corrects history.
10. Write a dated check to `analytics/checks/<date>.md`: platforms read live and the
    views used, files read, rows kept, rows dropped and why, duplicates dropped, date range now
    covered per platform and per source, columns that failed validation, expired sessions, and
    any period that is still missing. Anything that needs the user goes to
    `analytics/fixes/<date>.md` as a short numbered list.

## Column map shape
One row per platform header in `analytics/column-map.md`:

`<platform> | <export header> | <canonical field> | <unit or format> | <notes>`

Canonical fields: date, campaign, ad_set, impressions, clicks, cost, conversions,
conversion_value, plus any extra the user reports on. Keep the platform's own conversion column
name in the notes so a report can name it.

## Metric formulas (the only ones used anywhere)
- CTR is clicks divided by impressions.
- CPC is spend divided by clicks.
- CPM is spend divided by impressions, times 1,000.
- Conversions come from the platform's own conversion column, with its name kept.
- CPA is spend divided by conversions.
- ROAS is conversion value divided by spend.
- A metric whose denominator is zero or whose input is absent is written "not available", never
  zero and never estimated.
- Never add one platform's attributed conversions to another platform's unless the user confirmed
  the attribution windows match. When they have not, report per platform and say why there is no
  total.

## Output
The counts line in chat: platforms read live, files read, rows kept, rows dropped, duplicates
dropped, date range per platform, and anything that needs the user. Then the check file path.
Nothing else.

## Never
Edit an export in place. Write a number into the ledger that came from neither a live view nor an
export. Convert currency. Carry a previous period's figure forward as new. Report a period the
data does not cover. Change anything inside a platform while reading it.
