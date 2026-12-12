# Gusto task procedures

## Read company, people, and payroll data

1. Call `SearchAppActions` with `app="gusto"` to inspect live tool names and parameter schemas on Gusto's MCP server.
2. Resolve the company ID and target employee, contractor, or pay-period IDs using read-only calls first.
3. Summarize exact amounts, recipients, and pay dates before proposing any write or payroll action.
4. Wait for the user's explicit approval card before running any mutating Gusto tool.
