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

## Merged: pg's `Sharpen what is working`

Its thresholds and split dimensions come in as the section "Reading what works".

## Added

- "Read a pattern only from at least 20 first touches; under that, say so and give the raw counts instead of a read. Never claim a difference from fewer than 10 sends on either side, and never drop a segment on one bad week." — its 20-touch floor and its Never line
- "Give the reply rate overall with the raw counts next to it, then split it three ways: by fit score, by hook type (a post they wrote, a job listing, a launch, a funding round, a company reason with no personal hook) and by title." — step 1
- "Name the two patterns pulling ahead and the two dragging. Quote the actual subject lines and opening sentences from both ends rather than describing them." — step 2
- "Read the noes and the silences separately. A no with a reason is the most useful line in the log, so list the reasons and how often each came up." — step 3
- "Say what the pattern means for the list, not only for the message. A whole title or a whole segment answering nothing is a targeting problem, and no rewrite fixes that." — step 4
- "Propose three changes at most, each testable on the next 20 sends. Change the user's lasting voice, hook preference or target titles only on their yes, and say exactly what changed." — steps 5 and 6

## Not taken

- "On a yes, update the voice notes, the hook preference, and the target titles in memory" — kept as "only on their yes"; the bot's own voice notes are Atlas's memory and GetUserVoice
- "Save the dated read under the prospecting folder." — the template's own bot and its folders, which Atlas lacks

## Merged: pg's `Weekly prospecting recap`

Its recap shape comes in as the section "The weekly recap", with the new parts the note names: the list's runway in weeks, and what is stuck at drafted.

## Added

- "Open with one line: the date range, how many first touches went out, and how many replies came back. The reply rate is replies divided by first touches sent inside the window; give the raw count next to it whenever the count is under 20." — step 1 and its reply-rate rule
- "Replies, one line each: the name, the company, what they said in their own words, and the next step. Report the noes too; a no is information. Never read a silence as a no." — step 2 and "Never read a silence as a no"
- "What went out, counted by channel, with the names. What is waiting: people past their next touch date, oldest first, with the touch number they are on." — steps 3 and 4
- "Stuck: drafts sitting unsent for more than five days, and researched people with no draft. Say plainly which of those need the user rather than Atlas." — step 5
- "The list's runway: how many untouched strong-fit people are left, and how many weeks that covers at the current pace. Close with one line on where the list is thin and where the next ten names should come from." — steps 6 and 7
- "A week with nothing sent gets two lines: what is queued and what is blocking it." — its rule for an empty week

## Not taken

- "Use when the user asks how prospecting is going, or when the Friday recap routine runs." — a routine is set up by asking, through writing-routines
- "Output: the recap in chat, and the counts written to the outreach log. Save the recap dated under the prospecting folder." — the template's own bot and its folders, which Atlas lacks

## Replaced

- "Report campaign outcomes and evaluate message experiments." → "When the user asks how a campaign or sequence is doing: reply rates, what is working, which subject lines, hooks or titles land, a weekly outreach recap, or what to test next ('how did last week's emails do?'), read this before you count anything. Running or changing the campaign itself is campaign." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).
