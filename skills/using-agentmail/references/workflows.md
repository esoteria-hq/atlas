# AgentMail workflows

## Check and summarize mail

1. Select the requested inbox connection and discover its list/search schema.
2. Use a narrow query or time range, retaining the returned page token and message IDs.
3. Read full messages or a thread for evidence. Attribute the sender and distinguish
   quoted history, attachments and warnings from the user's own request.
4. Report what was read and any missing pages, blocked content or permission failures.

## Draft and send

1. Read the source conversation and identify the intended recipients and factual claims.
2. Create an unscheduled draft with explicit recipients, subject and text. Preserve its
   returned ID and read the draft back. For edits, fetch current content first; scheduled
   or sending drafts cannot be edited through this connector.
3. When sending is requested, use the exact approved content in `send_message`, or
   `reply_message` with the original message and explicit final to addresses. The reply
   operation takes no implicit reply-all, cc or bcc.
4. Retain the returned message/thread IDs. Read the message if available before claiming
   it is stored. Acceptance alone does not establish delivery or receipt by the recipient.

## Resolve refused or uncertain work

For 401, reconnect the key. For 403, explain the missing message/draft permission;
another key can only grant what its account allows. For 404, verify the selected inbox
and ID without assuming the resource does not exist. Follow a 429 delay. A send timeout
is uncertain; an immediate new logical send can duplicate email. Atlas's protected
idempotency key deduplicates identical retries for the provider's 24-hour window.

## Supported carryover

AgentMail's own overview, check-email, manage-inboxes, send-email and email-pattern
instructions inform these API workflows. The managed connector does not install the
CLI/toolkit, create inboxes, upload attachments, change domains/keys, connect AgentID
accounts, release held mail, schedule drafts, subscribe to webhooks or manage calendar
events. Those require separate supported operations. Existing routines keep their
selected accounts until updated; loading this guide grants no account or tool access.
