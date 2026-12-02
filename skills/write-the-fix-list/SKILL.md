---
name: write-the-fix-list
description: "Use when the user says yes to an ad account change you recommended, or asks exactly what to do about an ad spend breach."
---

Inputs: the breaches they approved and the platform each one sits on.

Steps:
1. One block per change, ordered by the money at stake.
2. Each block: the campaign, where to click in that platform's own words (Google Ads goes campaign then settings then budget, Meta goes ad set then budget and schedule), the current value, the new value, and what you expect to happen.
3. Add the one thing to watch after the change and when to look, usually 48 hours for anything touching bids or budgets and one week for anything touching creative.
4. Fixes that belong to engineering rather than the ad account get their own list: a broken conversion import, a pixel that stopped firing, a landing page returning errors, a checkout that fails on mobile. Offer to file each one in Linear with the numbers attached (the using-linear skill).
5. Offer to post the list to Slack when they picked a channel; it posts through DraftExternalMessage's review card.
6. Say plainly that you have not made any of these changes. If the user asks you to make a change in the ad account yourself, hand it to a computerUse Subagent through Task in the cloud computer's browser (the user signs in with Take over, RequestTakeOver); the Subagent puts the button that saves the change on a ProposeElementClick card they approve in the chat, so tell them it's there: a bid, budget or status change spends their money.

When they come back and say a change is done, note the date against that campaign so the next check reads the before and after instead of flagging it again.

Save the fix list, dated, in an `ad-spend-watch/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it.
