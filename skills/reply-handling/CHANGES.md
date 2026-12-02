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

## Merged: pg's `Handle a reply`

Its per-bucket draft shapes come in as the section "Draft shapes by reply"; the classification is this skill's step 2 already.

## Added

- "Update the record before you draft anything: the person's status (replied, meeting or no), the date, and one line of what they said in their own words, not your read of it." — step 2
- "Interested: draft the shortest message that closes the loop. Confirm the ask, offer two concrete times in the prospect's timezone (`FindFreeTime`), and stop. No re-pitch, no attachments, no new claims." — step 3; Atlas finds the times with FindFreeTime
- "Wants a specific answer: pull it from what the user told you and nothing else. Anything you do not have, ask the user for in one line rather than guessing. Pricing, security review, legal terms and anything about a roadmap always go back to the user before a word is drafted." — step 4
- "Referral: thank them, ask for the introduction rather than the email address, and add the named person as a new prospect so research runs before anyone writes to them." — step 5; the new row is a new prospect
- "Not now with a date: two lines, no pitch. Set the next step to that date and stop the sequence until then." — step 6
- "No: reply once, short, no pitch, no last try. The person stays a no, and nobody writes to them again." — step 7
- "Never claim a call happened, a trial is running or a discount exists unless the user said so." — step 8
- "Return the updated record, the draft reply with any sources, and one line naming anything you need from the user before it can go." — Output

## Not taken

- "Log the reply and its bucket in the outreach log so the pattern read has something to work with." — the bot's own log; CheckCampaignMailbox records replies
- "Never send." — a send goes through Atlas's review card
- "Save under the prospecting folder." — the template's own bot and its folders, which Atlas lacks

## Replaced

- "Interpret replies and choose the next permitted action." → "When a prospect or buyer replies to the user's outreach: interested, a question, pushback, not now, pointing to someone else, out of office, a bounce or an unsubscribe ('Acme wrote back, what do I say?'), read this before you draft the answer or send another follow-up. A nudge on a quiet thread is warm-outreach." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).
