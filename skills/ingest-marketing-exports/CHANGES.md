# What changed from the captured text

The text is the 'ingest-exports' skill of Grok Bot's marketplace template marketing-analyst, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Every number this bot reports comes from here." → "Every number Atlas reports on paid media comes from here." — The bot is Atlas.
- "**Every signed-in platform, read live in my browser.** For each platform in the ACCOUNTS entry:" → "**Every signed-in platform, read live in the cloud computer's browser.** For each platform in `analytics/accounts.md`:" — Atlas reads a signed-in platform in the cloud computer's browser; the accounts list the template's setup wrote lives in the Project.
- "so handle it per connect-accounts rather than guessing." → "so handle it per read-dashboards-without-a-connector (the user signs in again with Take over, RequestTakeOver) rather than guessing." — The template's connect-accounts is Atlas's read-dashboards-without-a-connector; the user signs in on the cloud computer's screen through Take over.
- "1. The Google Drive folder the user named in setup. 2. The Google Sheet and tab the user named in setup. 3. A file the user pasted into chat, which lands under /workspace/uploads/." → "1. The Google Drive folder the user named (`analytics/accounts.md`), read with SearchConnectedFiles and ReadConnectedFile. 2. The Google Sheet and tab the user named there. 3. A file the user sent in chat, read with ReadMessageFile." — The template's setup skill isn't imported, so the sources are the ones the user named and saved in the Project; a file sent in chat is read with ReadMessageFile, a connected Drive file with Atlas's connected file tools.
- "already recorded in /workspace/analytics/exports/index.md." → "already recorded in `analytics/exports/index.md`." — The analytics files live in the Project folder this skill names above.
- "Copy the file unchanged to /workspace/analytics/exports/<platform>/" → "Copy the file unchanged to `analytics/exports/<platform>/`" — The analytics files live in the Project folder this skill names above.
- "Validate the header row against /workspace/analytics/column-map.md for that platform." → "Validate the header row against `analytics/column-map.md` for that platform." — The analytics files live in the Project folder this skill names above.
- "Append to /workspace/analytics/ledger.csv," → "Append to `analytics/ledger.csv`," — The analytics files live in the Project folder this skill names above.
- "Rebuild /workspace/analytics/metrics-history.csv," → "Rebuild `analytics/metrics-history.csv`," — The analytics files live in the Project folder this skill names above.
- "Write a dated check to /workspace/analytics/checks/<date>.md:" → "Write a dated check to `analytics/checks/<date>.md`:" — The analytics files live in the Project folder this skill names above.
- "/workspace/analytics/fixes/<date>.md as a short numbered list." → "`analytics/fixes/<date>.md` as a short numbered list." — The analytics files live in the Project folder this skill names above.
- "One row per platform header in /workspace/analytics/column-map.md:" → "One row per platform header in `analytics/column-map.md`:" — The analytics files live in the Project folder this skill names above.

## Added

- "The `analytics/` folder this skill and the report skills use (the accounts list, column map, ledger, metrics history, checks and fixes) lives in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it. When `analytics/accounts.md` isn't there yet, ask the user which ad platforms and accounts they run and where their exports land, and write it." — Grok's bot kept its analytics files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project. The template's setup skill, which isn't imported, wrote the accounts list; the user tells Atlas instead.

## Frontmatter

- `name` is ingest-marketing-exports, Atlas's name for the template's 'ingest-exports': the template's name with the job it does (marketing exports), so it stands apart among Atlas's skills.
- `description` was rewritten: the template's named its bot's folder (/workspace/analytics/); the files live in a Project in Atlas.

## Merged: tally's `Map an export`

Tally's "Map an export" is the same job as ingest-exports with less rigour. Its header synonyms, its Meta clicks question, its never-guess list, its map shown for one round of edits and its parse fallbacks come in; the rest the base already says.

## Added

- "Expect the same field under different names: Cost, Amount spent and Amount spent (USD) are all spend; Impr. is impressions; Results, Conversions and Website purchases are all conversions, with the exact conversion name kept. Meta gives both Link clicks and Clicks (all): ask once which one the user reports on and record the answer in the column map." — Tally's header synonyms and Meta clicks question (the manifest's note).
- "Never guess a currency, a timezone or an attribution window either. For a platform mapped the first time, show the map as a table (their header, the field it becomes, one sample value) and take one round of edits before saving it." — Tally's never-guess list and its one round of edits on a new map.
- "A spreadsheet that won't parse gets one ask for a CSV. A sheet link you can't open gets one ask for a paste." — Tally's fallbacks for a file that won't read.

## Not taken

- "When Hex or Google Sheets is connected and the numbers already live there, read from the source instead and map its columns the same way." — The base reads a named Google Sheet already; Hex isn't a connector Atlas has.
- "A screenshot gets read for whatever is legible, with the uncertain cells named." — The base takes numbers only from a live view or an export file.
- "Save under paid media reports." — The base keeps the column map in the Project's analytics folder.
