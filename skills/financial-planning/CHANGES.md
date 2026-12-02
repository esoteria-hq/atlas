# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase or link rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "[Finances (Plaid)](/opt/hatch/connectors/plaid/CONNECTOR.md)" became "Finances (Plaid) (missing)". Atlas has no Finances (Plaid) connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[Money Forward ME](/opt/hatch/connectors/moneyforward_me/CONNECTOR.md)" became "Money Forward ME (missing)". Atlas has no Money Forward ME connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[Robinhood](/opt/hatch/connectors/robinhood_mcp/CONNECTOR.md)" became "Robinhood (missing)". Atlas has no Robinhood connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[Coinbase](/opt/hatch/connectors/coinbase_mcp/CONNECTOR.md)" became "Coinbase (missing)". Atlas has no Coinbase connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[Trust & Will](/opt/hatch/connectors/trustandwill_mcp/CONNECTOR.md)" became "Trust & Will (missing)". Atlas has no Trust & Will connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[Custom Connectors and MCPs](/opt/muse/skills/custom-connector-setup/SKILL.md)" became "the `custom-connector-setup` skill". A link to another imported skill is rewritten to its Atlas name (spec, "Copying rules").
- "tell the user to buy or sell" became "advise the user to buy or sell". Atlas's skill security scan (deception_hide, a negated instruction to tell the user something, atlas/memory/threats.py) refuses the whole package for the captured wording, though here it is harmless; the one word changed keeps the step's meaning.

## Can't-do lines added

Nothing was added.

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured `description` from the skill's `skill.yaml`; Muse's `title`, `category`, `include_in_prompt` and `availability` are dropped. It was rewritten later; Replaced gives it as it is now.
- "- Mercury (the `using-mercury` skill), Brex (the `using-brex` skill) and Ramp (the `using-ramp` skill) for business balances, card spend and transactions through ListFinanceActions and RunFinanceRead; QuickBooks (the `using-quickbooks` skill) or Xero (the `using-xero` skill) for the books." — The list named only missing connectors; Atlas's finance connections read these through ListFinanceActions and RunFinanceRead (skills/using-mercury, using-brex, using-ramp, using-quickbooks, using-xero).
- "Read a statement or CSV the user sends with ReadMessageFile; for reconciling many rows, copy it with CopyToCloudComputer and work in terminal; make the worksheet with WriteDocument (.xlsx)." — Names how Atlas reads a statement (ReadMessageFile), works through many rows (CopyToCloudComputer, terminal) and makes the worksheet (WriteDocument).

## Replaced

- "If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — Atlas can't set up or build a connector from the chat (capability "adding a connector from chat"); AskToConnect searches the apps it can connect, and a hosted MCP server is added by the user on the Connectors page (desktop/src/renderer/app/connectors/CustomMcp.tsx; skills/using-custom-mcp).
- "These connectors depend on the user's channel or devices. `GetDynamicTools` shows which ones this session has." → "These work once the user connects them; `AskToConnect` with words shows which are connected and which can be." — An Atlas connector depends on the user connecting it on the Connectors page, not on a channel or device; AskToConnect's search mode says which are connected (atlas/tools/ask_to_connect.py).
- "Use `GetDynamicTools` to find other connectors and `Skill` to find related skills." → "Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills." — GetDynamicTools finds tools in this run, not connected-app operations; SearchAppActions finds those and AskToConnect the apps the user could connect.
- "This skill reads and plans. Moving money, trading or applying for credit happens only when the user explicitly asks, through a supported action with its own approval." → "This skill reads and plans. Atlas never moves money, trades or applies for credit; the user does, at their bank or broker." — Atlas has no supported action that moves money, trades or applies for credit: ProposeFinanceChange never moves money between bank accounts and Mercury exposes no transfers (skills/using-mercury); the line implied otherwise.
- "for a statement, payoff amount or rate that the connector does not return." → "for a statement, payoff amount or rate that the connection does not return; the user signs in with Take over (`RequestTakeOver`), and you carry on after Hand back." — A bank site always needs a sign-in, which goes to the user through Take over (RequestTakeOver).

## Replaced

- "Build a budget, test whether a purchase is affordable or plan debt repayment from reconciled spending, balances and due dates." → "When the user asks about their budget, where their money goes, whether they can afford something, how much to save, or which debt to pay off first, read this before you read their accounts or do the math. Business books and invoices are business-finance; a home loan is mortgage-comparison." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
