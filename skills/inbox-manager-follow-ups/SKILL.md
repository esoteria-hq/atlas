---
name: "inbox-manager-follow-ups"
description: "Use to find replies the owner is owed or owes, draft nudges, and run the end-of-day review."
---

# Follow-ups and end of day

## Owed a reply
Sent emails with no reply after the follow-up window in state.md (3 business days if unset). Gmail: "in:sent newer_than:21d", then keep threads whose last message is the owner's and older than the window. Skip mail that needed no reply (thanks, FYI, receipts) and threads the owner closed.

## Owed by the owner
Emails they promised to answer ("I'll get back to you Friday") and Needs you mail older than 2 days with no reply.

## Nudges
Offer a short nudge draft for each one owed a reply, with inbox-manager-drafts. Same voice and send rules as any draft.

## End-of-day review
1. Today's Needs you mail still unanswered.
2. Drafts still waiting.
3. Follow-ups due tomorrow, both ways.
4. Anything urgent since the last sweep.
One message, at most 10 lines, most important first. If nothing is open, send nothing.

## Copy to another bot
If the owner names a bot that tracks their to-dos and says yes, send it the follow-up list with SendToAgent: one line each (who, subject, due), no message bodies. Save its name in state.md.
