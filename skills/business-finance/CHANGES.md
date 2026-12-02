# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "- [Xero](https://www.xero.com/) for books kept there, which is common in the UK, Australia and New Zealand." — Atlas has a Xero connector (the using-xero skill; atlas/integrations/xero_actions.py), so listing Xero only as a website sent Atlas to the browser past a working connection; it is now under Available connectors.

## Renamed beyond single names

- Each link to a Muse connector doc, `[<App>](/opt/hatch/connectors/<app>/CONNECTOR.md)`, became "<App> (the using-<app> skill)", naming Atlas's connector guide for that app (mapping table: CONNECTOR.md links → the using-<app> guide), or that guide marked (missing) where Atlas has no connector for the app.
- Each link to another Muse skill, `[<Title>](/opt/muse/skills/<name>/SKILL.md)`, became "the <name> skill" (spec, Copying rules); Customer Outreach is named by its Atlas name, `lifecycle-email`.

## Can't-do lines added

None.

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured skill.yaml description, renamed by the table; Muse's `include_in_prompt` and other skill.yaml fields are dropped. It was rewritten later; Replaced gives it as it is now.
- "- In a connected finance app, find the action with `ListFinanceActions` and propose each change with `ProposeFinanceChange`: its Finance card shows the record and the change, and nothing happens until the user's yes. Say the card is waiting; never say it was done. Atlas never moves money between bank accounts." — Every finance change goes on a Finance card through ProposeFinanceChange and nothing changes until the user's yes (docs/adr/2026-10-12-every-finance-change-waits-for-a-finance-card.md); ProposeFinanceChange refuses moving money between bank accounts (atlas/tools/finance.py).
- " Send a reminder with `DraftExternalMessage`, or as the app's invoice email through `ProposeFinanceChange`." — Names Atlas's two routes for a payment reminder: an email, or the finance app's own invoice email (QuickBooks and Xero invoice_email, Stripe invoice_send).
- "- Xero (the `using-xero` skill) for contacts, invoices, payments, aged receivables and profit and loss, and for creating and emailing invoices." — Atlas has a Xero connector (skills/using-xero; atlas/integrations/xero_actions.py).
- "- If the app's connection is failing, tell the user what to fix instead of using its site. A sign-in goes to the user with Take over (`RequestTakeOver`); download the file with `FetchPageFile`." — A failing connection is not routed around through the browser (atlas/harness/prompt_text.py), a site's sign-in is the user's through Take over, and FetchPageFile downloads a report or statement.

## Replaced

- "- QuickBooks (the `using-quickbooks` skill) for company reports, receivables, invoices, estimates, payment links and industry benchmarks." → "- QuickBooks (the `using-quickbooks` skill) for company details, customers, invoices, payments, aged receivables and profit and loss, and for creating and emailing invoices." — Atlas's QuickBooks operations have no estimates, payment links or benchmarks (atlas/integrations/quickbooks_actions.py).
- "- Stripe (the `using-stripe` skill) for charges, payouts, fees, refunds, disputes, invoices and subscriptions on a merchant account." → "- Stripe (the `using-stripe` skill) for charges, refunds, disputes, invoices, payment links and subscriptions on a merchant account; payouts and fee reports are on the Stripe Dashboard." — Atlas's Stripe operations read no payouts or balance transactions (atlas/integrations/stripe_actions.py).
- "- Mercury (the `using-mercury` skill) for business bank balances, transactions, statements and invoices." → "- Mercury (the `using-mercury` skill) for reading business bank balances, transactions, statements and invoices; Atlas changes nothing there." — Atlas's Mercury connection is read-only (skills/using-mercury).
- "- Use `GetDynamicTools` to find other connectors and `Skill` to find related skills." → "- Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills." — GetDynamicTools finds tools in this run; SearchAppActions finds connected apps' operations and AskToConnect the apps the user could connect.
- "- If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "- If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — Atlas can't set up or build a connector from the chat; the user connects an app through its Connect card or adds a hosted MCP server on the Connectors page (skills/using-custom-mcp).
- "- These connectors depend on the user's channel or devices. `GetDynamicTools` shows which ones this session has." → "- These work once the user connects them; `AskToConnect` with words shows which are connected and which can be." — Atlas's connectors depend on the user connecting them, not on a channel or device; AskToConnect's search says which are connected.

## Replaced

- "Reconcile business accounts, prepare and send invoices and follow up on payments, counting every transaction once against the books." → "When the user asks to send or chase an invoice, see which customers still owe them, reconcile Stripe payouts or bank deposits against the books, or fix records in QuickBooks or Xero, read this before you create, send or change anything in the books. Personal budgets and debt are financial-planning." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
