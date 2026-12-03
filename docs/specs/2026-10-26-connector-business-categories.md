# Connector business categories

Connectors uses one set of business categories for built-in connectors, local connectors and
hosted catalog entries. CRM and Find people are combined under Sales; campaign connectors sit
under Marketing. Hosted entries appear in the same grid instead of a separate More apps catalog.

| Category | Examples |
| --- | --- |
| Communication | Google, Microsoft 365, Slack, AgentMail, Twilio, WhatsApp Business |
| Sales | HubSpot, Salesforce, Apollo, Hunter, Gong |
| Marketing | Instantly, Mailgun, Buffer, Klaviyo, Semrush |
| Finance | Stripe, QuickBooks, Zoho Books, Daloopa |
| Productivity | Notion, Asana, Linear, Trello, meeting notes |
| Customer support | Zoho Desk, Plain, Kapa |
| Operations | Envoy, Flexport, FreightRight |
| HR and recruiting | Ashby, Greenhouse, Workable, Windmill HR, Upwork |
| Research | Exa, Firecrawl, public research sources, user research |
| Data and analytics | Amplitude, ClickHouse, PostHog, Hex |
| Design and media | Figma, Canva, Cloudinary, image and video tools |
| Engineering | GitHub, GitLab, Cloudflare, Sentry, developer documentation |
| Automation | n8n, Zapier, IFTTT, TinyFish |

Only categories containing apps to add are shown. Each count describes the tiles in that category,
including unavailable hosted entries. Counts depend on deployment availability and local capabilities;
they are not counts of connected accounts or proof of working credentials. Multiple hosted routes
for one service remain separate entries, as before.

Search crosses all Add more categories and matches the displayed business category as well as app
names and descriptions. Native legacy shelf terms remain searchable. Search results use the same
minimal tile design. Connectable apps precede unavailable entries, alphabetically within each group. The shared
right-side connection drawers and existing connected-account management are unchanged.

Catalog tiles contain only the app mark/name, one description capped at two lines, and Connect
when offered. Unavailable entries have no Connect button, availability chip, explanation or
permission disclosure. Provider permission details remain inside connection setup. Add custom MCP
is under a collapsed Advanced section after Other ways in at the bottom of the page.

The renderer's `connector-categories.ts` owns the presentation mapping, including per-app overrides
where an older shelf or a vendor's own category is too broad. Legacy links such as `crm`, `find_people`
and `outreach` resolve to Sales or Marketing. No stored account, wire contract, transport, action
policy or internal guide path is renamed. Internal hosted skill packages retain their original
execution categories and remain hidden. Categorizing a hosted entry does not enable it.

Focused UI tests cover shared native/hosted counts, category filtering, hosted-only categories,
locked tiles, category search, hosted Connect setup, legacy routine links and existing account
flows. Built-app evidence and acceptance limits are recorded in
[the verification record](../../.scratch/connector-categories/verification.md).
