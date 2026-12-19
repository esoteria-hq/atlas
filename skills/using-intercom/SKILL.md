---
name: using-intercom
description: "When the user wants to read or search Intercom conversations, contacts, companies, admins, or Help Center articles, add contact notes, reply to conversations, or create Help Center articles, read this before your first Intercom step."
requires_tools: [SearchAppActions, RunAppAction]
---

# Intercom

Use `SearchAppActions` with `app="intercom"` for exact schemas and `RunAppAction` against the user's connected Intercom workspace. Never ask for an Intercom Access Token in chat; the user connects their Access Token and region on the Connectors page.

## Regional hosting

Intercom workspaces are pinned to one data hosting region chosen at connection setup:

- **US:** `api.intercom.io` (default)
- **EU:** `api.eu.intercom.io`
- **AU:** `api.au.intercom.io`

Atlas routes every request automatically to the connected region with `Intercom-Version: 2.11`. If an account returns a region mismatch or reconnect prompt, ask the user to reconnect with the workspace's actual region.

## Common workflows

1. **Conversation triage and review:**
   - Call `list_conversations` (capped at `per_page=50`, paginating via `starting_after`) or `search_conversations` with a structured `query` such as `{"field": "state", "operator": "=", "value": "open"}`.
   - Call `get_conversation` with `display_as="plaintext"` to read full thread parts cleanly before drafting any reply.
2. **Contact and company lookup:**
   - Call `search_contacts` with a `query` on `email`, `name`, or `external_id`, then `get_contact` for the full profile.
   - Call `list_companies` (capped at `per_page=50`, paginating via `page`) for company records.
   - Call `create_note` to record internal context on a contact.
3. **Replying to a conversation:**
   - Call `get_me` or `list_admins` first to confirm the `admin_id` authoring the reply.
   - Call `reply_conversation` with `type="admin"` and `message_type="note"` for an internal teammate note, or `message_type="comment"` for a customer-visible reply.
4. **Help Center articles:**
   - Call `list_articles` (capped at `per_page=50`) and `get_article` to inspect existing documentation.
   - Call `create_article` with an integer `author_id` from `get_me` or `list_admins`. Default to `state="draft"` unless the user explicitly asks to publish.

## Boundaries and approval gates

- Read operations (`get_me`, `list_conversations`, `get_conversation`, `search_conversations`, `search_contacts`, `get_contact`, `list_companies`, `list_articles`, `get_article`, `list_admins`) run immediately.
- Write operations (`reply_conversation`, `create_note`, `create_article`) require review. Customer-facing replies (`reply_conversation`) and Help Center articles (`create_article`) are visible to others and always wait for the user's explicit approval card click before sending or publishing.
- Destructive operations (deleting contacts, conversations, or articles) and workspace administration are never offered.
