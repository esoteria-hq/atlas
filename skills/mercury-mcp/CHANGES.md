# What changed from the captured text

The text is Mercury's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "In Claude Code they appear with a plugin prefix, such as `mcp__plugin_mercury_mercury__listTransactions`; the part after the last `__` is the name used here." — False about Atlas: Atlas runs Mercury's reads as RunFinanceRead actions and shows no host-prefixed tool names.

## Renamed beyond single names

- "getAccounts", "getAccount", "listTransactions", "getTransactionById", "listCategories" and "getAccountStatements" became "accounts_list", "account_get", "transactions_list", "transaction_get", "categories_list" and "statements_list" (each time). Mercury's MCP tool names are the RunFinanceRead actions Atlas's Mercury catalogue runs them as (ListFinanceActions app=mercury, then RunFinanceRead; the using-mercury skill).
- "Tool names below are the bare names (`listTransactions`)." became "Tool names below are the actions RunFinanceRead runs with `app: mercury` (`listTransactions`); ListFinanceActions lists them." (listTransactions then renamed as above). Atlas reads Mercury through RunFinanceRead, not by MCP tool names.
- "If the Mercury tools are not in your tool list, stop and tell the user to enable the `mercury` plugin (or connect the Mercury connector) before continuing." became "If Mercury isn't connected, stop and offer the Connect card (AskToConnect) before continuing.". Grok's plugin install is Atlas's Connect card (mapping table: InstallPlugin, plugin connect card).
- "| `getCurrentDate` | Today's date | Always call first; see *Anchor dates* |" became "| the [Now: …] line | Today's date | Always read first; see *Anchor dates* |", and "call `getCurrentDate` and derive" became "read today's date from the [Now: …] line and derive". Atlas has no date tool; each message carries the current date and time.
- "Skills in this plugin never modify Mercury data" became "The Mercury connector's skills never modify Mercury data" (mapping table: this plugin).

## Can't-do lines added

- Atlas can't do this step yet: Mercury posted-date filters, pages and cashflow summaries

## Frontmatter

- In `description`, "date anchoring with getCurrentDate" became "date anchoring with the [Now: …] line": Atlas has no date tool; each message carries the current date and time.
- `name` stays mercury-mcp: the plugin's name for the skill already starts with the app's.
- `metadata` is dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`.
