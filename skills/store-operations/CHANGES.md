# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- Each link to a Muse connector doc, `[<App>](/opt/hatch/connectors/<app>/CONNECTOR.md)`, became "<App> (the using-<app> skill)", naming Atlas's connector guide for that app (mapping table: CONNECTOR.md links → the using-<app> guide), or that guide marked (missing) where Atlas has no connector for the app.
- Each link to another Muse skill, `[<Title>](/opt/muse/skills/<name>/SKILL.md)`, became "the <name> skill" (spec, Copying rules); Customer Outreach is named by its Atlas name, `lifecycle-email`.

## Can't-do lines added

- Atlas can't do this step yet: Shopify admin

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured skill.yaml description, renamed by the table; Muse's `include_in_prompt` and other skill.yaml fields are dropped. It was rewritten later; Replaced gives it as it is now.
- "- A Stripe refund goes on its Finance card through `ProposeFinanceChange`. On a store's site a refund moves money, so the computerUse Subagent proposes its Refund button with `ProposeElementClick`, and its card waits in the chat: tell the merchant it's there." — A Stripe refund is a ProposeFinanceChange Finance card (atlas/integrations/stripe_actions.py, refund); a refund on a site moves money, which always gets a card (docs/adr/2026-10-29-approvals-follow-grok-bot-above-a-code-floor.md).
- "- A fulfillment or freight order that charges the merchant is a payment: its submit click waits on its Pay card in the chat, the floor for money: tell the merchant it's there." — An order that charges the merchant is money, which always gets a card; the website send gate parks a submit or pay button for it (cloud_computer/cloud_computer/parking.py).

## Replaced

- "- [Shopify Admin](https://admin.shopify.com/) for themes, checkout, payments and domains, which the Shopify connector cannot change." → "- [Shopify Admin](https://admin.shopify.com/) for a Shopify store; the merchant signs in with Take over (`RequestTakeOver`)." — Atlas has no Shopify connector (the can't-do line above the Shopify connector line), so the admin site is the route for everything, and its sign-in is the merchant's through Take over.
- "- Wix (the `using-hosted-mcp-productivity` skill) for a store" → "- Wix, when switched on for this profile and connected (the `using-hosted-mcp-productivity` skill), for a store" — Hosted MCP presets start switched off per profile (atlas/hosted_mcp_catalog.py); an admin turns one on with hosted_mcp.enabled.
- "- Flexport (the `using-hosted-mcp-productivity` skill) for freight" → "- Flexport, when switched on for this profile and connected (the `using-hosted-mcp-productivity` skill), for freight" — Hosted MCP presets start switched off per profile (atlas/hosted_mcp_catalog.py).
- "- Use `GetDynamicTools` to find other connectors and `Skill` to find related skills." → "- Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills." — GetDynamicTools finds tools in this run; SearchAppActions finds connected apps' operations and AskToConnect the apps the user could connect.
- "- If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "- If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — Atlas can't set up or build a connector from the chat; the user connects an app through its Connect card or adds a hosted MCP server on the Connectors page (skills/using-custom-mcp).
- "- These connectors depend on the user's channel or devices. `GetDynamicTools` shows which ones this session has." → "- These work once the user connects them; `AskToConnect` with words shows which are connected and which can be." — Atlas's connectors depend on the user connecting them, not on a channel or device; AskToConnect's search says which are connected.

## Replaced

- "Run an online store's catalog, inventory, orders, refunds and fulfillment, changing only what the merchant asked and verifying each change." → "When the user asks about their online store, such as adding or editing products, stock, prices, an order, a refund or getting an order shipped on Shopify, Stripe or Printify, read this before you change anything. Emails to customers about their orders are lifecycle-email." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
- Two lines Atlas added had the reader propose a click itself: "…so its Refund button goes on a `ProposeElementClick` card the merchant approves." and "…its submit click raises a Pay card the merchant approves (propose that button with `ProposeElementClick`)." Only the computerUse Subagent proposes a click, so the refund line has the Subagent propose it, and the order line says its click waits on its card in the chat.
