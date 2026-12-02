# What changed from the captured text

The text is Link's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "`get_spend_request` returns the status of a single request by id. **Do not pass the `include` parameter here.** `include: ["card"]` and `include: ["shared_payment_token"]` return live payment credentials, and they belong only in the moment of paying, which is the other skill's job." — Breaks an Atlas rule: Atlas never reads a spend request or its card: once the user allows the purchase in Link, the engine types the one-time card into the checkout and pays, and the model never sees a card number (RequestCardPurchase, using-link).

## Renamed beyond single names

- "through the Link MCP server." became "through Atlas's Link finance operations.". Atlas reaches Link through its REST API as finance operations (ListFinanceActions app=link, RunFinanceRead, RequestCardPurchase), not Link's MCP server (using-link).
- "| Which account is connected? | `get_userinfo` |" became "| Which account is connected? | `RunFinanceRead` `me` |". Link's get_userinfo is Atlas's Link read `me` through RunFinanceRead (using-link).
- "| What cards and bank accounts are saved? | `list_payment_methods` |" became "Atlas can't do this step yet: Link's other tools | What cards and bank accounts are saved? | `RunFinanceRead` `payment_methods_list` |". Link's list_payment_methods is Atlas's Link read `payment_methods_list` through RunFinanceRead (using-link); the can't-do line above covers the rows Atlas has no tool for.
- "| What is the status of one purchase? | `get_spend_request` |" became "| What is the status of one purchase? | the purchase card `RequestCardPurchase` made |". Atlas tracks a Link purchase on the purchase card RequestCardPurchase proposes (using-link).
- "raised with `request_virtual_card`" became "raised with `RequestCardPurchase`". Link's request_virtual_card is RequestCardPurchase (mapping table: RequestVirtualCard).

## Can't-do lines added

- Atlas can't do this step yet: Link's other tools

## Frontmatter

- `name` is link-check-link-wallet, Atlas's name for the plugin's check-link-wallet: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
