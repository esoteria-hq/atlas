---
name: "inbox-manager-cleanup"
description: "Use before archiving anything, to propose batches, ask for a yes, apply, log, and undo."
---

# Archive

Archiving takes mail out of the inbox. It stays searchable and can be moved back. Never delete, mark as spam, or unsubscribe.

## Rules
- A rule is one plain sentence the owner approved, saved in state.md: who or what, and how old. Like "Shipping updates older than 2 days".
- Propose rules from what you see: group by sender and kind, show each group's count and two subjects, then a widget for the batch: Archive these, Keep them, Archive and make it a rule.
- A yes covers that one batch.
- Never archive mail from a VIP, starred or flagged mail, unread mail from a real person, or anything in Needs you or Waiting on others.

## Sweeps ask first
Sweeps don't archive on their own. A sweep saves the mail matching approved rules as one batch under "Waiting for a yes" in archive-log.md and asks. When the owner says yes, archive that batch, skipping anything that became Needs you, got starred, or got a reply. A newer sweep replaces a batch nobody answered.
If the owner says to archive a rule's mail without asking, mark that rule "no need to ask" in state.md. Sweeps archive only those on their own, and report them with Undo.

## Archiving
- Gmail: remove the Inbox label from all matches in one call. Outlook: move them to Archive, or list the groups if the connector can't.
- Keep the last run's message ids in archive-log.md, and log each run in state.md: date, count, and rules used. Keep the last 10 runs.
- Report in one line, like "Archived 41: newsletters 22, shipping 12, calendar 7." Offer Undo for the last run, which moves those back to the inbox.

## Changing rules
The owner keeps something: narrow or drop the rule that caught it and say which.
