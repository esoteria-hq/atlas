# What changed

This package is Atlas's own adaptation of the sources SOURCE.json lists. Template skills from Grok
Bot's marketplace were merged into it (`.scratch/template-skills/spec.md`, "Merges"; SOURCE.json
lists each, `merged`): their useful lines folded in, in this package's style, and the rest left out.
Every addition below is quoted with where it came from; every line left out of a merged skill is
named with why. Lines false about Atlas never came in: the template's own bot, its folders and
setup file, teammate bots and their delegation contract, its widgets, and approvals by a yes in the
conversation (Atlas's review card for a send instead).

## Deleted

Nothing was deleted. Atlas's own text is unchanged; the merges only add to it.

## Merged: pg's `Build the target list`

Its fit ladder, title confirmation, contact rule, dedupe and drop rules and first-25 stop come in as "Building it" in references/target-list.md.

- SKILL.md's "Output and verification" gains a sentence pointing at references/target-list.md, for the three merges into it.

## Added

- "Start from companies. With only the ideal customer, find 10 to 20 companies that match it on the public web and say where each one came from. With a paste or an export, read the columns back before you change anything." — step 1
- "Score each company strong, maybe or weak against the ideal customer, with one line of reason. Leave the weak ones out unless the user wants them." — step 2
- "Find one or two people per company who hold the job the ideal customer names. Confirm the title on the company's own site, the person's own profile or a press page. An unconfirmed title stays blank, and the row isn't ready for outreach." — step 3; the row's status column is the bot's own sheet
- "Never guess a contact. Do not build an email address from a pattern and do not assume a profile URL from a name. A contact goes in a row only when a source published it or a permitted finding operation returned it, with its evidence." — step 4; Atlas's permitted finding operations return contacts with evidence, so those count as found
- "Deduplicate on person plus company, then on company URL. Drop anyone on the do-not-contact list and anyone the user already has as an inbound lead, an open deal or a customer, and say who you dropped." — step 5
- "Show the first ten rows in chat with the fit reason, take one round of edits, then save the whole list." — step 6
- "When the user named no count, stop the first build at 25 rows so they can check the aim before you go wide, and go further the moment they ask. Edit the list in the same turn they add or drop a name." — its first-build stop; a count the user names is the request
- "An export that won't parse: ask the user to paste the rows. A company with no public team page: note it and ask the user to name the person." — Fallbacks

## Not taken

- "The list is one row per person: prospect_id, company, company_url, person, title, location, icp_fit, channel, contact, hook, hook_source_url, hook_date, enriched_on, status, last_touch_on, next_step, notes." — the bot's own sheet; Atlas keeps prospects in its prospect lists
- "Save under the prospecting folder." — the template's own bot and its folders, which Atlas lacks

## Merged: pg's `Research a prospect`

The note named account-research (person level) or prospecting's enrichment step; it researches rows of a target list, so it joins prospecting as "Researching a row" in references/target-list.md.

## Added

- "Per row, fill what you can find: what the company does, in one sentence in their own words from their own site; the visible size or stage signal (a headcount range, a funding round, a customer logo wall); why this person, in one line (what their title owns and how that meets the offer); one hook, dated, with a link; and the tooling signal when it is public (a jobs page requirement, a docs page, an engineering blog post)." — its field list
- "A hook is a specific recent thing this person or company did: a post they wrote, a talk or podcast they were on, a launch or changelog entry, a job post that points at a project, a funding round, a conference session. When the hook is a talk or podcast, read its transcript (`ReadYouTubeTranscript` for one on YouTube) and give one or two grounded takeaways." — its hook definition
- "Every field carries the URL it came from and the date on the source. No source, no field: leave it blank." — rule 1
- "Prefer the last 90 days for a hook. Anything older than a year is not a hook, so leave the hook blank instead." — rule 2
- "Never take a birthday, a home town, a family detail, or anything from a private or gated profile." — rule 3
- "A person you can't confirm holds the role goes on hold with a note. Nobody writes to an unconfirmed row." — rule 4
- "A row is ready for a draft only with a confirmed title and either a hook or a clear company reason. A company with nothing public in 90 days gets a company-level reason instead of a personal hook, and the row is marked thin so the draft stays short and honest." — rule 5 and its Fallback
- "Return the researched rows, each hook with its link and date, and the rows you couldn't research with the reason for each." — Output

## Not taken

- "Work only from the public web. Never go behind a login, never pay for anything, and never read anything the person did not publish themselves." — Atlas also researches through the user's connected tools and, where offered, its own paid lookups on a Quote card; the private-detail rule is kept
- "Set enriched_on and move status from new to enriched" — the bot's own sheet columns; the readiness rule is kept
- "Write the rows back to the target list. Save under the prospecting folder." — the template's own bot and its folders, which Atlas lacks

## Merged: prospector's `prospecting-loop`

Its guardrails (open opportunity on every row, skip anyone touched in 90 days, reconcile after a send), its title filter rules and two edge cases come in as "Guardrails before anyone writes" and lines of "Building it" and "Researching a row".

## Added

- "Select people strictly against the titles and functions confirmed for this run; never reuse the last run's filter silently. A keyword in a title doesn't override the function rule. When no buyers match, stop and ask to widen the titles; don't pad the list with the wrong functions." — Each run, steps 1 and 4, and the Edge case "No buyers match filter"
- "Show the open opportunity's stage, amount and last CRM activity on every row, so warm pipeline is never treated like a cold list. With a CRM connected, pull the accounts the user owns with no active mid-funnel opportunity; closed opportunities don't count, and early nurture is fine." — step 6's guardrail and step 3
- "Before drafting, check sent mail from the last 90 days, the list's own record of who was contacted, and CRM activity. Mark anyone already touched to skip: keep them on the list, and don't pitch them again." — step 6's guardrail
- "When the CRM and the list disagree on who owns an account, flag it for the user; don't override either." — Edge cases
- "After the user sends, reconcile the list against sent mail: who was emailed, and when." — step 9

## Not taken

- "The list-to-draft engine. Account Research goes deep on one account; GTM Tone owns reusable style; Prospect CRM owns canonical data." — Scope ownership names sibling bots; teammate bots and their delegation contract; Atlas has none
- "Before the first run, ask one round of setup questions via widgets when choices are finite:" — the bot's setup; Atlas keeps the user's targeting in seller-context and memory
- "Before drafting outreach, learn voice from real sent mail" — Atlas learns the user's voice itself (GetUserVoice); cold-outreach's voice rules cover the rest
- "For each contact not marked skip, draft an email (subject plus 3 or 4 sentences) and a shorter LinkedIn note off the same hook." — drafting is cold-outreach's
- "If research turns up a recent podcast or talk, actually watch it or pull the transcript and give one or two grounded takeaways." — kept as the transcript line in "Researching a row"; watching video is not taken
- "User-named Leaders / Army / Outbound folders for routing volume vs draft work." — the template's own bot and its folders, which Atlas lacks
- "Any delegated portion of this skill follows `agent-orchestration`." — teammate bots and their delegation contract; Atlas has none
- "Pin for ongoing list operations, skip rules, ownership, and repeatable prospecting runs." — pinning a bot; Atlas has no bots

## Description

Atlas's own frontmatter description, which no imported file holds, was rewritten to say when to
load the skill, in the words a user asks with (skill picking, 2026-11-05). It was "Find and
qualify prospects using the user's criteria, available tools and evidence."
