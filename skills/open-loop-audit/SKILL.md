---
name: open-loop-audit
description: "Audit open loops: find explicit asks, commitments and promised follow-ups across mail, Slack, calendar, CRM and notes that lack a completed destination or owner."
---

# Open-Loop Audit

A loop needs sourced evidence of an ask, commitment, decision, question, promised follow-up, or information that should be recorded, plus evidence that the required action or destination is still missing. Unread or old alone does not prove an open loop.

1. Pull changed artifacts inside approved CRM, mailbox, calendar, Slack/Teams, notes, and task scopes.
2. Extract explicit asks, commitments, decisions, dates, owners, and destinations.
3. Reconcile against CRM activity, tasks, sent mail, calendar, and workspace records, the user's Open items (open_items) and the owes lines on their people's Rolodex pages (ReadRolodexFile).
4. Deduplicate the same loop across sources.
5. Classify Open, Drafted, Waiting, Blocked, Closed, or Unknown.
6. Return evidence, missing destination, proposed owner, due state, closure action, and source.
7. Keep each Open, Waiting or Blocked loop as an Open item (open_items), updating the one already there rather than adding another, so it stays tracked until it closes.

Never infer promises, owners, deadlines, or completion.

## Synthesis gate
Unread, old, or missing fields alone do not prove an open loop. Only sourced commitments or required destinations qualify.
