---
name: competitor-site-snapshot
description: "When the user asks what changed on their competitors' websites (pricing, plans, changelog, positioning, open roles) since the last check, or a competitor routine they set up runs, before you fetch any watched page. It snapshots each page, diffs it against the last snapshot and reads hiring direction; build-the-watch-list sets up which pages to watch, and weekly-competitor-brief writes up what changed."
---

# Snapshot site

The dossiers are a folder, `dossiers/`, in the Project selected for this work (project_list): one folder per competitor, `_us/` for the user's own company. With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for it.

## Inputs
Competitor, watched pages from the competitor's index.md (default: home, pricing, changelog or what's new, docs index, about, careers), previous snapshot path.

## Steps
1. Fetch each page (WebFetch, or the browser when a page needs one). Strip nav, footer, scripts, cookie banners. Keep headings, body text, prices, plan names, CTAs, and changelog entries with dates.
2. Screenshot each page (open it in the browser, then Screenshot).
3. Store text and screenshot under dossiers/<competitor>/snapshots/<date>/<page>.
4. Diff text against the previous snapshot per page. Ignore date-only changes, rotating testimonials, and whitespace.
5. Classify each real diff: pricing (plan added, removed, price changed, limit changed), positioning (hero, subhead, tagline, ICP language), feature (added or removed from a list), changelog (new entries, with their dates), jobs (roles added or removed, with department), other.
6. For changelog: parse entries into dossiers/<competitor>/changelog.md with dates. Compute entries per month over the trailing 3 months.
7. For positioning: append the current hero and subhead to dossiers/<competitor>/positioning-timeline.md with the date, only if changed.
8. For open roles (default-on module): read the careers page and, when they use one, the hosted job board it links to (Greenhouse, Lever, Ashby, Workable, or similar are public pages). For each role capture title, team, location, level, and the first two responsibilities. Append new roles to dossiers/<competitor>/hiring.md with date, and mark roles that disappeared as closed with the date. Screenshot the careers page and each new posting.
9. Direction read: after each hiring diff, write 2 to 4 lines in dossiers/<competitor>/hiring.md under the date: what the new roles say about where they are investing (for example "3 enterprise AEs and a solutions engineer in 30 days: moving upmarket", "first ML platform role: building models in-house", "support roles closed, CS roles opened: shifting from reactive to expansion"). Count open roles by function and show the change since last pulse. Only read direction from roles they actually posted; never infer from silence.

## What counts as a change
Material, unless the user gave their own bar: a price, plan, or limit change, a new tier, a new product or feature, a shift in the headline pitch or category, funding, a new customer logo, and job posts that point somewhere new. Noise to ignore: testimonial rotation, image swaps, nav and footer edits, blog ordering, and word churn that does not change meaning.
- Read the last snapshot before you compare. Never diff from memory.
- Save this run's text for each page as the new snapshot before you analyze. That is what the next run compares against.
- Date every material find. Use the source's own date when it has one and say the date is approximate when it does not.
- A page you cannot fetch keeps its old snapshot and gets named in the output, beside the pages with nothing material. An export from a page watcher or an intel tool the user already pays for counts as one more source when they paste it.
- When the user wants the changes written up, hand the material ones to the `weekly-competitor-brief` skill.

## Output
Per competitor: a list of classified changes, each with before, after, page link, screenshot path, date. "First seen" for pages with no prior snapshot. Nothing if nothing changed.

## Website pros / cons (for pulse and dossiers)
After a meaningful home or pricing snapshot (first seen, or real positioning/pricing diff), draft or refresh `dossiers/<competitor>/site-pros-cons.md`:
- **Pros** (2 to 4): advantages a prospect would infer from their public pages alone, price points, free tier limits, named features in the hero, social proof, compare tables. Quote their words; link the page; date it.
- **Cons** (2 to 4): visible weaknesses vs our baseline or vs buyer expectations their page itself raises, pricing cliffs, AI gated behind expensive tiers, card-required trials, missing compare proof, vague ICP. Only what the page shows or conspicuously omits; never invent product bugs you did not see.
Pulse lifts from this file; do not regenerate from memory alone.

## Snapshot discipline (from memory)
Watched pages per competitor default: home, pricing, changelog or what's new, docs index, about, careers, plus any the user adds. Fetch, strip navigation and scripts, hash the main content, store the text and a screenshot per pulse under dossiers/<competitor>/snapshots/<date>/. Diff against the previous snapshot. Ignore diffs that are only dates, cookie banners, or rotating testimonials. Report additions, removals, and rewording of headlines, prices, plan names, feature lists, and CTAs. All dossier paths here are under the Project's `dossiers/` folder.
