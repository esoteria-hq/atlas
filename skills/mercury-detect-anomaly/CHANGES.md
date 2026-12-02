# What changed from the captured text

The text is Mercury's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "getAccounts", "getAccount", "listTransactions", "getTransactionById", "listCategories" and "getAccountStatements" became "accounts_list", "account_get", "transactions_list", "transaction_get", "categories_list" and "statements_list" (each time). Mercury's MCP tool names are the RunFinanceRead actions Atlas's Mercury catalogue runs them as (ListFinanceActions app=mercury, then RunFinanceRead; the using-mercury skill).
- "Call getCurrentDate to get today's date." became "Read today's date from the [Now: …] line.". Atlas has no date tool; each message carries the current date and time.

## Can't-do lines added

- Atlas can't do this step yet: Mercury posted-date filters, pages and cashflow summaries

## Frontmatter

- `name` stays mercury-detect-anomaly: the plugin's name for the skill already starts with the app's.
- `metadata` is dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`.
