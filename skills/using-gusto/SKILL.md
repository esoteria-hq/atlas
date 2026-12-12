---
name: using-gusto
description: "When the user wants to inspect Gusto company details, employees, contractors, departments, compensation, benefits, or payroll runs, read this before your first Gusto step."
requires_tools: [SearchAppActions, RunAppAction]
---

# Gusto

Use `SearchAppActions` with `app="gusto"` to inspect live tools on Gusto's official MCP server and `RunAppAction` to execute them on the user's connected Gusto account. Never ask for Gusto passwords or tokens in chat.

## Workflow

1. Start with read-only lookups to resolve the company ID, employee/contractor IDs, or pay period before proposing any change.
2. Keep payroll runs, compensation edits, contractor payments, and employee onboarding changes behind Atlas's explicit approval card. Summarize the exact amounts, recipients, and pay dates before asking for approval.
3. If Gusto returns an authorization or admin-permission error, tell the user to reconnect Gusto with a company primary or global admin login.
