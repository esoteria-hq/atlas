# Pipeline pulse

Refresh forecast hygiene from real signals into CRM next-step drafts. Never invent activity.

## When to use
- Pulse one opportunity
- Book hygiene scan across the owners, segments or views the user names
- Draft next-step notes
- On-demand signal digest, or a weekday morning digest the user sets up as a routine

## Signal sources (connected or pasted)
- CRM opportunity fields and history (paste/CSV if not connected)
- Email threads tied to contacts/domain (connected or paste)
- Slack channels/DMs the user points to (or paste)
- Meeting notes and write-ups (connected or paste)
- Call notes the user pastes or exports

List each signal with a source. If a source is missing, say so. Separate signal recency from CRM activity recency. Email and Slack are evidence only: extract signals, never draft a reply from here.

## Hygiene checks (flag, do not invent fixes)
- Close date in the past while stage is still open
- Next step empty, or older than the user's N-day threshold
- Amount/stage mismatch vs recent sourced notes
- No evidence of mutual action since last stage change

## Output per opportunity
1. Signals found (bullets + sources)
2. Gaps / stale fields (what is missing, not guessed)
3. Draft next-step note for CRM
4. Suggested questions for the AE

## Draft next steps
- Match the user's CRM note style/fields once known.
- Write a note to the CRM with `EditCrmRecord` only when the user asked for the update; otherwise show the draft and apply only the fields they approve.
- Draft only next-step, close-date, stage, forecast, ownership and hygiene updates; leave qualification-framework fields alone.
- Run the `humanizer` skill on user-facing drafts.
- Never invent calls, emails, buyer statements, or next steps unsupported by signals.

## Book hygiene scan
1. Confirm the book: the owners, segments, regions or saved views the user names
2. Pull open opps from CRM or CSV/paste
3. Apply hygiene checks with threshold N
4. Rank by severity (past close date, then stale next step, then thin signals)
5. Offer a pulse drill-down on the opps the user picks

Report exact scope, source coverage, changed records, stale records, conflicts, proposals, and exclusions.

## Edge cases
- No signals found: report empty evidence; do not invent a "great sync."
- Conflicting signals: quote both with sources; ask which to trust.
- Manager vs AE role: managers get rollup hygiene; AEs get per-opp drafts.
- Disconnected CRM: still draft notes from paste; mark writes as copy-paste ready.
- The same signal must not inflate more than one deal.
