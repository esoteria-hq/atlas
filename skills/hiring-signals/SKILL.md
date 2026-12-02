---
name: hiring-signals
description: "Connect sources into normalized hiring-signal rows; standing feed not one-shot."
---

# Scope ownership

## Owns
Hiring-source ingestion, normalization, dedupe, ICP scoring, account matching, change monitoring, freshness, record updates, and source-backed handoff recommendations.

## Non-goals
General account research, canonical prospect data, broad contact selection, outreach copy, or message sending.

## Required extension
Track first seen, last seen, current status, and freshness. Distinguish new, refreshed, closed, expanded, relocated, and sustained patterns.

---

# Hiring Signal Feed

Standing job-post feed. Connect sources into one shared row format. Ongoing digest, not a one-shot scrape.

## Preconditions
- Never invent job posts, headcount, urgency, or "hiring spree" narratives.
- No niche vendor lock-in (do not hard-require niche job-intel vendors or similar). Connect sources the user actually has.
- LinkedIn connector recommended when available; always accept LinkedIn export / CSV / paste.
- Outreach spawned from signals is drafts-only elsewhere (never auto-send).

## Inputs (use what is connected; otherwise fall back)
- Job-board / market-intel exports
- Atlas's job-post lookups: the using-theirstack skill, ListPartnerCompanyJobs and FindPartnerHiringCompanies (the using-atlas-lookups skill), the using-coresignal skill, and the site-linkedin guide for LinkedIn job searches
- LinkedIn job searches (connector or manual export)
- Company careers page captures (paste, screenshot notes, URL lists)
- CSV / Google Sheets / Notion dumps
- User ICP keywords and watch-list domains

If a source is missing: say which one, accept paste/upload, continue. Never dead-end.

## Mid-job questions (SendToUser (type widget), when ambiguous)
- "What next?" options: "Configure sources" / "Normalize a batch" / "Dedupe + write SoT" / "Run digest now" / "Account match"
- "Which source is this batch from?" options: "Job board export" / "LinkedIn" / "Careers pages" / "CSV / Sheet" / "Mixed"
- "Write destination?" options: "Saved SoT" / "New Sheet tab" / "Notion DB" / "Preview in chat only"
- "Fit bar for this batch?" options: "Use saved ICP" / "Loosen (more recall)" / "Tighten (high-fit only)"

## Normalized row (minimum)
| Field | Notes |
| Company | required |
| Domain | required when known; else Unknown |
| Job title | required |
| Location / remote | |
| Posted date | do not invent |
| Source | source name |
| Source URL | preferred dedupe key |
| Matched ICP? | boolean / score vs saved keywords |
| Account owner | if known from CRM/user |
| Signal notes | facts only |
| Captured at | timestamp |

## Standing feed workflow
1. Configure watch list (domains, title keywords) with SendToUser (type widget) if missing, and save it in memory.
2. Ingest on a cadence (manual batch or a weekday routine the user sets up by asking). In a routine run, read where the last run stopped with UpdateRoutineProgress first, and record where this one stopped before it ends.
3. Map each source into the normalized row. Do not keep source-specific schemas as SoT.
4. Dedupe on Source URL, else Company + Title + Posted date.
5. Write to Google Sheets (the using-google skill) and/or Notion. With neither, the saved feed is a file, `hiring-signals.csv`, in the Project selected for this work (project_list); with no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it.

Atlas can't do this step yet: Notion database rows and properties.
6. Optional private Slack digest of new/high-fit rows. Outside a routine, post it with DraftExternalMessage, whose review card shows the user the exact post. Inside an enabled routine, deliver only to the channel explicitly approved during routine setup.

## Weekday digest routine
- First chat teaches what a routine is (scheduled work when chat is closed).
- Offer enablement after confirmation of time, destination, silence-when-empty.
- If early feed would be empty/noise, keep OFF and say when to enable.
- When running: ingest → normalize → dedupe → write SoT → short Slack digest of new/high-fit. Stay silent if none (unless user opted into empty notices).

## Account match
When user asks to match signals to accounts: join on domain/company name against their CRM/SoT paste. Mark Unknown when unsure. Never invent owners or ARR.

## Edge cases
- Empty sources: keep digest off; offer "Normalize a sample CSV" path.
- Duplicate storm: show dedupe counts before write.
- Thin LinkedIn export: keep Unknown fields; do not fill with guesses.
- User wants outreach from a signal: hand the signal row and its source to the `cold-outreach` skill. Do not write outreach copy here.
- Conflicting SoT: ask (SendToUser, type widget) whether Sheets or Notion is primary.

## Output formats
- Batch summary: rows in / new / duplicates / high-fit count / write target
- Digest: company, title, posted date, source URL, ICP fit, one-line note
- Account match table: signal ↔ account ↔ owner (or Unknown)

## Rules
- Never invent posts.
- No niche job-intel vendors / niche vendor required language in user-facing copy; say "connect sources".
- Run the `humanizer` skill on digest blurbs and handoff briefs. Do not draft outreach in this template.
- No day-two skip re-interview. If prefs missing, ask again with SendToUser (type widget).

## Synthesis gate
One posting does not prove a hiring spree. This template produces signal records and handoffs, not prospect selection or outreach copy.
