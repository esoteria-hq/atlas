# Intercom REST procedure

## Availability and account

Intercom connects with a workspace Access Token and regional API endpoint (`us`, `eu`, or `au`).
Use `SearchAppActions` for `intercom` to confirm exact request schemas and `RunAppAction` to call
each operation. Helpers inherit the task's accounts; routines require accepted sources; Compose
keeps its read-only boundary. Connecting an account starts no monitoring.

## Supported reads

- `get_me`
- `list_conversations`
- `get_conversation`
- `search_conversations`
- `search_contacts`
- `get_contact`
- `list_companies`
- `list_articles`
- `get_article`
- `list_admins`

## Approval-gated writes

- `reply_conversation` (customer-visible reply; requires explicit user approval)
- `create_note` (internal teammate note on a conversation; requires explicit user approval)
- `create_article` (Help Center article; requires explicit user approval)

## Workflow

1. Read the target conversation, contact, or article first to confirm native IDs and context.
   Use `get_me` or `list_admins` to resolve the acting `admin_id` before replying or adding a note.
2. Follow `starting_after` cursors for paginated listings and search results.
3. For any reply, note, or Help Center article creation, prepare the exact message and confirm
   through Atlas's action review before sending.
4. Read back the updated conversation or article when confirmation is needed, and report
   reconnect, permission, or not-found errors distinctly.
