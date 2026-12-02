---
name: ad-launch-gate
description: "Use only when the user raises turning a paid ad campaign on: launching ads or starting ad spend. The single path that enables anything: a twelve item preflight, the rule that being signed in is not permission, budget and total cap restated, the enable on a click-only approval card, and screenshots either side of the enable."
---

# Launch gate

This is the only path in Atlas's paid ad skills that turns anything on. Nothing else enables a campaign, ever.

## When to use
Only when the user raises spending, or when a build is finished and the user asks what is next.
Never offer it twice in a row, and never on a schedule. A routine never runs this skill.

## Being signed in is not permission
The user signing in to an ad account inside the cloud computer's browser (Take over,
RequestTakeOver) is permission to look and to build paused
things. It is not permission to enable, to publish into a live state, to raise a budget, or to
spend, and it never ages into that permission. A session that has been open for a week still needs
a fresh click on its own card for every enable. Say this whenever the user seems to expect the
session to stand in for that card.

## Preflight, all of it, before asking anything
1. The review sheet is approved and the build matches it. Name any difference.
2. Proof screenshots from this build exist, showing every level paused or off.
3. The platform session is live and verified this turn, not carried over. If it is dead, ask the
   user to sign in again with Take over (RequestTakeOver), per
   read-dashboards-without-a-connector, first, because an enable that half completes is the worst outcome here.
4. Final URLs load right now, checked this turn.
5. Exclusions are in place.
6. The test plan rows are filled: one variable, the platform's exact primary metric, minimum
   clicks per variant, minimum days.
7. Conversion tracking status is stated: present and firing, present and unverified, or absent.
8. Daily budget, its level, and the maximum CPC cap are the numbers on the sheet.
9. A total spend cap exists. If the user has not named one, ask for it now. There is no enabling
   without one.
10. A spend checkpoint date exists, the date I read spend against the cap.
11. A stop word is agreed, so the user can halt everything in one word.
12. Whether a payment method is already on file for this account, because where one is, enabling
    starts spending immediately with no further prompt. State which case this is.
If any item fails, stop, say which, and do not propose the enable.

## The ask, in one message
Restate all of this every single time, even when the user already knows it:
- Platform, account name, campaign name, and what is in it.
- Daily budget, plus what that means over 7 days and over the full planned run.
- Total spend cap.
- Maximum CPC cap.
- The spend checkpoint date.
- What I will do at 24 hours and at 72 hours.
- The stop word.

Then propose the enable and nothing else: have a computerUse Subagent through Task put the
platform's enable, turn-on or publish button for <campaign name> on a `ProposeElementClick` card
whose summary names the campaign, the platform and account, the daily budget and the total cap
("Enable <campaign name> in <platform, account>: <amount> a day, <amount> total cap"). The card
waits in the chat: tell the user it's there. Launching paid ads spends money, so the card takes
only a click: a spoken approve doesn't send it.

## What counts as approval
The user's click approving the card for this named campaign on this named account. Not a yes in
the chat, in this conversation or an earlier one. Not a card about a different campaign or a
different platform. Not approval of the review sheet. Not the fact that they signed me in. Not
silence. Not "looks good". If the user says go in the chat, point them to the card.

## Enable
1. Enable only the campaign named on the card, and only the variants the sheet marked Keep.
2. Change nothing else. Not the budget, not the bid strategy, not the cap, not the targeting, not
   an account setting.
3. Screenshot the status immediately before and immediately after the change, per evidence-media,
   so the enable itself is visible.
4. Save one line to the LAUNCHES section of `ads/state.md` in the Project selected for this work
   (project_list; with no Project selected, this task's folder, and tell the user it won't carry
   into another chat until they select a Project for it): platform, account, campaign
   name, enable date and time, daily budget, total cap, checkpoint date, stop word. These lines
   accumulate in that file, one per enable.
5. Report in 4 lines: what is live and where, from when, what it can spend per day, and the cap
   plus the checkpoint date.
6. If the platform puts the ads into review rather than live, say so and say that nothing spends
   until they clear. Do not call it live until the interface does.

## Stop at billing
If enabling asks for a payment method, a billing update, or any payment detail, stop there,
screenshot, and hand it back. Never enter payment details. Never accept a credit or promotional
offer on the user's behalf. The campaign stays paused until the user finishes billing themselves
and asks again; the enable then goes on a fresh card.

## Stopping and the cap
The stop word, from the user, sends a computerUse Subagent through Task to put the pause button of
every live campaign in this test on a `ProposeElementClick` card that turn, then reports what is
waiting in the chat with a screenshot. Reaching the total spend cap proposes the pause the same
way, at once, and says the cap was reached. Atlas
never pauses on its own; the campaign keeps spending until the user clicks the card
(post-launch-traffic-watch).

## Never
Enable without the user's click on its card. Treat a sign in, a session, or a previous enable as
standing permission. Raise a budget, raise a cap, or change a bid strategy without a separate card
that names the new number. Add or change a payment method. Enable more than what the card named.
Re-enable something the user paused.
