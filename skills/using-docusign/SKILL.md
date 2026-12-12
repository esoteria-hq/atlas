---
name: using-docusign
description: "When the user wants to search DocuSign agreements, check envelope signature status, inspect contract templates, download signed PDFs, or draft and send an envelope, read this before your first DocuSign step."
requires_tools: [SearchAppActions, RunAppAction]
---

# DocuSign

Use `SearchAppActions` with `app="docusign"` to inspect live tools on DocuSign's official MCP server and `RunAppAction` to execute them on the user's connected DocuSign account. Never ask for DocuSign credentials in chat.

## Workflow

1. **Contract and renewal checks:** Search agreements or list envelopes first to verify status (`sent`, `delivered`, `completed`, `voided`), renewal terms, and signers before drafting any vendor counter-proposal or renewal email.
2. **Sending or modifying envelopes:** Any action that creates, sends, modifies, or voids an envelope reaches external recipients and must wait for the user's explicit approval card showing recipients, subject, and documents.
3. If DocuSign reports a missing consent or expired session, ask the user to reconnect DocuSign on the Connectors page.
