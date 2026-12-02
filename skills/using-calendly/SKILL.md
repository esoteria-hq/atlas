---
name: using-calendly
description: "When the user wants Calendly work beyond one quick lookup: finding open times for an event type, sharing a booking link, checking who booked, or rescheduling or cancelling a booking, read this before your first Calendly step."
---

# Using Calendly

Load using-connected-apps for account selection, permission, pagination and outcome rules.
Atlas reaches Calendly through Hosted vendor MCP. The existing connection supplies authentication;
do not install another client or collect credentials to follow a source skill.

## Supported work

Resolve the event type, organizer, invitee, timezone and scheduling window through discovered reads. Distinguish availability from a confirmed booking. Scheduling links, booking changes and cancellations use only discovered operations and their current review rules.

Read references/workflows.md for the task procedure. Discover the exact operation schema before
calling it and select the requested account. Describe missing capabilities honestly; guidance
cannot add a tool, grant or plan feature. Only tools offered in this run may execute.

## Results and repair

Keep native IDs, source/account identity, timestamps and any next-page or job handles. Separate
complete, partial and empty results. Read back a changed target or retain an authoritative
receipt before claiming completion. An uncertain write requires reconciliation before retry.

Use the returned distinction between reconnect, missing permissions, unavailable feature,
rate limit and temporary failure. Reconnecting does not repair a missing vendor app scope or
resource share by itself. Existing review, Compose and routine-source rules remain authoritative.
