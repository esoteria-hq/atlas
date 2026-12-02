---
name: using-zoho-desk
description: "When the user wants Zoho Desk work beyond one quick lookup: triaging tickets, reading a ticket's threads, creating or updating tickets, replying to a customer by email (needs approval), or adding an internal note, read this before your first Zoho Desk step."
---

# Zoho Desk

Discover exact operations with `SearchAppActions` (`app: zoho_desk`), then call them through
`RunAppAction`. Choose the requested connection. Atlas verifies the selected organization ID
against the OAuth token and current agent; every call carries that portal's orgId. Changing
portals or data centers requires connecting again. Never collect credentials in chat.

For ticket work, read the ticket and relevant threads/comments before editing. Inspect its
department, contact and assignee. Search customers before creating duplicates. Read permitted
departments/agents instead of guessing their IDs. Use only documented fields from discovery;
the user's account permissions and department access still apply.

`send_reply` sends an EMAIL reply, so inspect final recipients, subject/body and channel before
the existing action review. `add_comment` can affect what a customer sees; check `isPublic`
and use private visibility for internal notes. Both retain exact review. A successful ticket
edit is not a sent reply. Read the resulting ticket/thread/comment to verify the effect.

Follow `from`/`limit` pagination and report incomplete searches. A timeout on a write may have
succeeded: read recent threads/records before retrying. For an organization mismatch, reconnect
and select the same portal on Zoho's consent page. No administration, deletion, attachments or
other-channel replies are offered. See `references/workflows.md`.
