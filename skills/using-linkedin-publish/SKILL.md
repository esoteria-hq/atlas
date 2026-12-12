---
name: using-linkedin-publish
description: "When the user wants to draft or publish a LinkedIn post or PDF document carousel through their connected LinkedIn account, read this before your first LinkedIn publishing step."
requires_tools: [SearchAppActions, RunAppAction]
---

# LinkedIn publishing

Use `SearchAppActions` with `app="linkedin_publish"` for exact schemas and `RunAppAction` to execute against the user's connected LinkedIn account. Never ask for LinkedIn passwords or cookies in chat.

## Workflow

1. **Resolve author URN first (free):**
   - For a personal profile post, call `get_me` and build `author: "urn:li:person:<sub>"`.
   - For a company page post, call `list_organizations` to confirm an approved `urn:li:organization:<id>` role. If LinkedIn returns `403` on organization posting, let the user know Company Page publishing needs `w_organization_social` approval (or they can publish via Buffer/postiz).
2. **PDF carousels:** Call `initialize_document_upload` with `{"initializeUploadRequest": {"owner": "<author URN>"}}` to obtain the document URN and upload URL before attaching it under `content.media.id` in `create_post`.
3. **Approval before publishing:** `create_post` is public and always waits for the user's explicit approval card with the full commentary, visibility (`PUBLIC` or `CONNECTIONS`), and attached document or link.
