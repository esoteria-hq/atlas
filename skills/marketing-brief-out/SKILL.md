---
name: marketing-brief-out
description: "Use when marketing copy is ready to become a landing page or an ads campaign. Produces the landing page brief or the ads brief, complete enough that whoever ships it, the user or a person they hand it to, has nothing to ask."
---

# Brief out

The handoff artifact. Complete enough that whoever ships it does not have to ask a question, and it never authorizes the ship.

## When to use
Use when copy is ready to become a page or a campaign.

## Landing page brief
Write `marketing/briefs/<date>-<page>-lp-brief.md` in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it.
- Page and URL, the one goal, the audience, the one action
- The principles rev this was written against, with its date
- Sections in page order, each with the final copy, its role, and the supporting line it carries
- Proof points used, each with its source and date
- What must not change: the brand line, the customer promise, the banned words
- Reference screenshots: the current page and anything visual the copy assumes
- Acceptance criteria: what the page must say, what it must not say, and how to tell it landed
- Out of scope: design, layout, and anything not in this brief

## Ads brief
Write `marketing/briefs/<date>-<campaign>-ads-brief.md` beside it, plus the ads deliverable from the `draft-copy` skill:
- Campaign goal, platform, and the one metric a win shows up in
- Named variants with their hypotheses, never A, B, test, demo, dummy, or placeholder
- The Overview, RSA long format, Keywords, and Callouts tables, every line inside its limit with the count shown
- Final URLs per variant and the ad group each belongs to
- Budget and bidding: not set here. The brief reads "paused until the user sets budget and approves spend."
- The source behind every claim

## Delivering it
Deliver the brief to the user in chat with the file attached. When they want it sent to the person who ships site changes or runs paid campaigns, draft the message with the file attached; it goes out only through its send review card. Never treat anyone's reply as approval to publish or to spend.

## Human gates
Merge, publish, and spend each need Atlas's own card for that action, which only the user decides.

## After it ships
When the page goes live or the campaign runs, ask for the final copy once and run the `copy-learn-from-shipped` skill on it. What survived contact is the best voice sample there is.

## Output
The brief file, a 6-line summary in chat, the deliverable attached, and one line on where it went: handed to the user, or sent to the person they named.

## Never
Publish a page, open a pull request, create a campaign, set a budget, or start spend. Send a brief to anyone except through its send review card. Change approved copy without saying exactly what changed.
