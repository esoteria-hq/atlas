# What changed

This package is Atlas's own pipeline-analysis skill (adapted from the pinned sources in
SOURCE.json), with pipeline-health-and-forecast's `pipeline-pulse` merged in
(`.scratch/template-skills/spec.md`, Merges): its hygiene checks, per-opportunity output, next-step
drafts, book scan and edge cases, as `references/pipeline-pulse.md`, copied as captured except
for the lines listed here. SOURCE.json's entry marked `merged` names the template, its creator and
the files it fed.

## Deleted

Nothing was deleted.

## Added

- "Read references/pipeline-pulse.md to check one opportunity or a book of deals for hygiene against real signals and draft their next-step notes." — SKILL.md's pointer to the merged reference.
- "Book hygiene scan across the owners, segments or views the user names" — "across named folders": the template's Leaders/Army book folders, which Atlas doesn't have.
- "On-demand signal digest, or a weekday morning digest the user sets up as a routine" — "Weekday morning signal digest routine": in Atlas the user sets up the routine.
- "CRM opportunity fields and history (paste/CSV if not connected)" — "(Salesforce primary; ...)": Atlas reads whichever CRM the user connected.
- "Email threads tied to contacts/domain (connected or paste)" — "(Gmail or paste)": Gmail or Outlook.
- "Meeting notes and write-ups (connected or paste)" — "Granola or other meeting notes": Atlas also writes up the user's meetings itself.
- "Call notes the user pastes or exports" — "Optional: Gong or other call notes the user pastes/exports (adapter only, not a built-in plugin)": Atlas has no Gong plugin either.
- "Separate signal recency from CRM activity recency. Email and Slack are evidence only: extract signals, never draft a reply from here." — from the template's "Required extension" and "Write boundary".
- "Write a note to the CRM with `EditCrmRecord` only when the user asked for the update; otherwise show the draft and apply only the fields they approve." — "Default drafts-only. Confirm before any write; apply only approved fields.": a requested CRM update is ordinary work in Atlas (docs/adr/2026-10-15-requests-authorize-ordinary-work.md).
- "Draft only next-step, close-date, stage, forecast, ownership and hygiene updates; leave qualification-framework fields alone." — the template's write boundary.
- "Run the `humanizer` skill on user-facing drafts." — names the imported humanizer.
- "Confirm the book: the owners, segments, regions or saved views the user names" — "Confirm book folders (user-named Leaders/Army-style or custom)".
- "Offer a pulse drill-down on the opps the user picks" — "via widget": Atlas asks in chat.
- "Report exact scope, source coverage, changed records, stale records, conflicts, proposals, and exclusions." — from the template's "Required extension".
- "The same signal must not inflate more than one deal." — from the template's synthesis gate.

## Not taken

- "# Scope ownership" — the template's split of jobs between its Grok sibling bots (Deal Inspector, GTM Loop Closer, GTM Daily Digest, Account Research).
- "## Mid-job widgets (exact labels when finite)" — Grok's question widgets; Atlas asks in chat.
- "## Delegation contract" — Grok's pinned agent and its workers; Atlas has no delegation contract.
- "## Template-specific orchestration" — pinning, the army map and the Strategy/Research/Execution/Operations folders.

## Replaced

- "Review pipeline coverage, forecasts and slippage scenarios." → "When the user asks about their whole pipeline: the forecast, coverage against target, deals slipping, stale close dates or next steps ('will I hit my number?', 'what is slipping?'), read this before you pull the CRM. One deal is deal-management; a weekly lead pipeline report routine is pipeline-health-report." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).
