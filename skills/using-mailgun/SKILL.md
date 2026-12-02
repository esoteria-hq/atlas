---
name: using-mailgun
description: "When the user wants Mailgun work beyond one quick lookup: sending an email from their domain (needs approval), why an email went missing or bounced, a domain's DNS and sending health, delivery stats, suppressions, or a new template version, read this before your first Mailgun step."
---

# Mailgun

Discover exact schemas with `SearchAppActions` (`app: mailgun`), then use `RunAppAction`.
Select the intended connection. Atlas verifies its sending domain with the regional API
before storing the key. Region and domain are bound to that connection; another domain needs
another connection. Never paste keys into tool arguments, shell commands or message bodies.

Before sending, inspect the domain's DNS/state, requested recipients and relevant suppressions.
Use `send_message` for the exact final from/to/cc/bcc, subject and text/html or template.
This is an outbound message and retains Atlas's exact action review. A message ID and
"Queued" response mean accepted for processing, not delivered. Investigate its events before
claiming delivery, a bounce or an open. Never retry a send merely because no event appeared yet.

Use domain events/statistics to diagnose delivery, not account-wide reports. Query a narrow
time range and event/message/recipient filters; follow pages through the same catalog action's
begin/end/ascending controls, never authenticate an arbitrary returned paging URL. Keep track
of event IDs and explain retention or pagination limits.

Read bounces, complaints and unsubscribes before suggesting a resend. Do not remove a
suppression or bypass an opt-out. Template updates here create a new template/version; inspect
its variables and selected version, then read it back. DNS reads do not configure DNS.
No local Mailgun MCP/CLI, account administration, route changes or file uploads are offered.
See `references/workflows.md` for task-specific procedures and remaining source workflows.
