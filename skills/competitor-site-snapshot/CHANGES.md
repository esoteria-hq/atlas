# What changed from the captured text

The text is the 'snapshot-site' skill of Grok Bot's marketplace template stalk-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "All dossier paths in this bot are under /workspace/dossiers/." → "All dossier paths here are under the Project's `dossiers/` folder." — The bot's folder becomes the Project's `dossiers/` folder.
- "watched pages from memory (default:" → "watched pages from the competitor's index.md (default:" — Grok's bot kept the watched pages in memory; in Atlas they live in the competitor's dossier.
- "1. Fetch each page. Strip" → "1. Fetch each page (WebFetch, or the browser when a page needs one). Strip" — Names Atlas's page reads.
- "2. Screenshot each page." → "2. Screenshot each page (open it in the browser, then Screenshot)." — Names Atlas's screenshot tool.
- "3. Store text and screenshot under /workspace/dossiers/<competitor>/snapshots/<date>/<page" → "3. Store text and screenshot under dossiers/<competitor>/snapshots/<date>/<page" — The bot's folder becomes the Project's `dossiers/` folder (the dossiers line above).
- "changelog: parse entries into /workspace/dossiers/<competitor>/changelog.md with" → "changelog: parse entries into dossiers/<competitor>/changelog.md with" — The bot's folder becomes the Project's `dossiers/` folder (the dossiers line above).
- "subhead to /workspace/dossiers/<competitor" → "subhead to dossiers/<competitor" — The bot's folder becomes the Project's `dossiers/` folder (the dossiers line above).
- "two responsibilities. Append new roles to /workspace/dossiers/<competitor>/hiring.md with date, and mark" → "two responsibilities. Append new roles to dossiers/<competitor>/hiring.md with date, and mark" — The bot's folder becomes the Project's `dossiers/` folder (the dossiers line above).
- "4 lines in /workspace/dossiers/<competitor" → "4 lines in dossiers/<competitor" — The bot's folder becomes the Project's `dossiers/` folder (the dossiers line above).
- "or refresh `/workspace/dossiers/<competitor>" → "or refresh `dossiers/<competitor>" — The bot's folder becomes the Project's `dossiers/` folder (the dossiers line above).
- "/workspace/dossiers/" → "dossiers/" — The bot's folder becomes the Project's `dossiers/` folder (the dossiers line above).

## Added

- "The dossiers are a folder, `dossiers/`, in the Project selected for this work (project_list): one folder per competitor, `_us/` for the user's own company. With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for it." — Grok's bot kept its dossiers in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so dossiers that last live in a Project.

## Frontmatter

- `name` is competitor-site-snapshot, Atlas's name for the template's 'snapshot-site': a name that says what it does: snapshotting and diffing a competitor's site.
- `description` is the template's own description of the skill.

## Description

- `description` rewritten in Grok Bot's built-in pattern (the moment, what it comes before, the neighbouring skill by name): "Default-on modules" was the template's setup word, not a moment to load it, and competitor-page-diff's job folded in here, the developer's decision (2026-11-04, .scratch/verification-2026-11-03/phase-d/decisions.md; issue 64).

## Merged: competitor-watching's `Competitor page diff`

Atlas first imported it on its own as `competitor-page-diff`, a duplicate of this skill (the same diff of watched pages, from another template). It folded in here by the developer's decision (2026-11-04, .scratch/verification-2026-11-03/phase-d/decisions.md; issue 64): its material bar, its snapshot order, its dating, its fallbacks and its hand-off come in as "What counts as a change".

## Added

- "Material, unless the user gave their own bar: a price, plan, or limit change, a new tier, a new product or feature, a shift in the headline pitch or category, funding, a new customer logo, and job posts that point somewhere new." — Its default material bar.
- "Noise to ignore: testimonial rotation, image swaps, nav and footer edits, blog ordering, and word churn that does not change meaning." — Its noise list.
- "Save this run's text for each page as the new snapshot before you analyze. That is what the next run compares against." — Its step 3.
- "Date every material find. Use the source's own date when it has one and say the date is approximate when it does not." — Its step 6.
- "An export from a page watcher or an intel tool the user already pays for counts as one more source when they paste it." — Its fallbacks.
- "When the user wants the changes written up, hand the material ones to the `weekly-competitor-brief` skill." — Its hand-off, when the user wants one.

## Not taken

- "Post a running list of pages checked so the user sees movement inside a minute." — It carried a can't-do line (messages during a turn).
- "Save the new snapshot, dated, in a `competitors/` folder in the Project selected for this work (project_list)." — This skill's own `dossiers/` folder holds the snapshots.
