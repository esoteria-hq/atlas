# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "- [HubSpot](https://www.hubspot.com/) for contacts and marketing email already managed there." — Atlas has a HubSpot connector (skills/using-hubspot), so listing HubSpot only as a website sent Atlas to the browser past a working connection; it is now under Available connectors.

## Renamed beyond single names

- The package is named `lifecycle-email`, not Muse's `customer-outreach` (skill.yaml `name: customer_outreach`): the campaign-pinned `cold-outreach` points to lifecycle-email by name and can't change, so Muse's skill takes the name of the Atlas skill it replaces (spec, Atlas skills replaced). The title and description stay Muse's.
- Each link to a Muse connector doc, `[<App>](/opt/hatch/connectors/<app>/CONNECTOR.md)`, became "<App> (the using-<app> skill)", naming Atlas's connector guide for that app (mapping table: CONNECTOR.md links → the using-<app> guide), or that guide marked (missing) where Atlas has no connector for the app.
- Each link to another Muse skill, `[<Title>](/opt/muse/skills/<name>/SKILL.md)`, became "the <name> skill" (spec, Copying rules); Customer Outreach is named by its Atlas name, `lifecycle-email`.
- "through `browser.browse`" became "with a computerUse Subagent through Task". Mapping table: browser.browse → a computerUse Subagent through Task, with "with" so the sentence reads.

## Can't-do lines added

- Atlas can't do this step yet: connectors switched off in this build

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured skill.yaml description, renamed by the table; Muse's `include_in_prompt` and other skill.yaml fields are dropped. It was rewritten later; Replaced gives it as it is now.
- "- For a sequence Atlas runs, save it with `UpdateCampaign`, prepare each person's draft with `UpdateCampaignPerson`, and send with `SendCampaignMessage` or launch it in Instantly with `LaunchCampaign`: each prepares its card, and nothing goes before the user's click unless the user's accepted campaign quote covers it. A send reaching many people takes a click, never a spoken yes. A few personal emails go with `DraftExternalMessage`." — This package replaced Atlas's own lifecycle-email, which cold-outreach routes sequences to; a sequence Atlas runs goes through UpdateCampaign, UpdateCampaignPerson and SendCampaignMessage or LaunchCampaign, each on its card (atlas/tools/action_words.py, REACHES_PEOPLE), and a send to many people always gets a card (docs/adr/2026-10-29-approvals-sit-above-a-code-floor.md; docs/adr/2026-10-13-a-spoken-approve-sends-everyday-cards-only.md).
- "- HubSpot (the `using-hubspot` skill) for contacts, lists, marketing email, sequence enrollment and subscription preferences." — Atlas's HubSpot connector covers lists, campaigns, email, sequence enrollment and communication preferences (skills/using-hubspot).
- "- Twilio (the `using-twilio` skill) for texts from the user's Twilio number." — Atlas has a Twilio connector for SMS from the user's number (skills/using-twilio).
- "Read a campaign's replies with `UpdateCampaignReply` (or `ListInstantlyReplies` for Instantly)." — Atlas reads a campaign's replies with UpdateCampaignReply, and Instantly's with ListInstantlyReplies.
- "- The platform's sign-in goes to the user with Take over (`RequestTakeOver`). Sending, scheduling or activating a campaign there reaches many people, so the Subagent proposes that button with `ProposeElementClick`, and its card waits in the chat: tell the user it's there." — A platform's sign-in is the user's through Take over; sending or activating a campaign reaches many people, which always gets a card (docs/adr/2026-10-29-approvals-sit-above-a-code-floor.md).

## Replaced

- "- Show the user the final audience with its size, the exact content, the sender and the send time with its timezone, and get their approval before sending, scheduling or activating anything." → "- Show the user the final audience with its size, the exact content, the sender and the send time with its timezone. A campaign or any send reaching many people goes on its action's own card (Send, Launch), which the user clicks; don't also ask in chat whether to go ahead." — Sends reaching many people are the floor: their action's own card is the approval, and SendCampaignMessage and LaunchCampaign say to use it rather than a chat question (atlas/tools/action_words.py).
- "- [Brevo](https://www.brevo.com/), a European platform for email and SMS campaigns, for audiences already managed there." → "- Brevo, when switched on for this profile and connected (the `using-hosted-mcp-communications` skill), for contacts and email and SMS campaigns." — Brevo is a hosted MCP preset for contacts and email and SMS campaigns (atlas/hosted_mcp_catalog.json); presets start switched off per profile, so the line is conditional.
- "- Use the [Intercom](https://app.intercom.com/) inbox only to send a customer reply, which the Intercom connector cannot do." → "- Use the [Intercom](https://app.intercom.com/) inbox for customer replies." — Intercom's connector is switched off in this build (skills/using-intercom; the can't-do line above it), so the inbox is the route for any reply, not only the one the connector can't send.
- "A lesson about what worked can improve a skill, but individual customer details do not belong in reusable instructions." → "A lesson the user wants kept can go into their skill with `UpdateSkill` (action write) when they ask; individual customer details never do." — Atlas saves a skill only when the user asks (UpdateSkill (action write)).
- "- Klaviyo (the `using-hosted-mcp-communications` skill) for" → "- Klaviyo, when switched on for this profile and connected (the `using-hosted-mcp-communications` skill), for" — Hosted MCP presets start switched off per profile (atlas/hosted_mcp_catalog.py); an admin turns one on with hosted_mcp.enabled.
- "- Beehiiv (the `using-hosted-mcp-communications` skill) for" → "- Beehiiv, when switched on for this profile and connected (the `using-hosted-mcp-communications` skill), for" — Hosted MCP presets start switched off per profile (atlas/hosted_mcp_catalog.py); an admin turns one on with hosted_mcp.enabled.
- "- Quo (the `using-hosted-mcp-communications` skill) for" → "- Quo, when switched on for this profile and connected (the `using-hosted-mcp-communications` skill), for" — Hosted MCP presets start switched off per profile (atlas/hosted_mcp_catalog.py); an admin turns one on with hosted_mcp.enabled.
- "- Use `GetDynamicTools` to find other connectors and `Skill` to find related skills." → "- Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills." — GetDynamicTools finds tools in this run; SearchAppActions finds connected apps' operations and AskToConnect the apps the user could connect.
- "- If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "- If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — Atlas can't set up or build a connector from the chat; the user connects an app through its Connect card or adds a hosted MCP server on the Connectors page (skills/using-custom-mcp).
- "- These connectors depend on the user's channel or devices. `GetDynamicTools` shows which ones this session has." → "- These work once the user connects them; `AskToConnect` with words shows which are connected and which can be." — Atlas's connectors depend on the user connecting them, not on a channel or device; AskToConnect's search says which are connected.

## Replaced

- "Plan and send consented email, SMS and newsletter outreach to the user's customers or subscribers, then measure replies and results." → "When the user wants to email, text or send a newsletter to their customers or subscribers, such as a promotion, an announcement or a win-back, or to see how that send did, read this before you choose recipients or write it. Cold messages to new prospects are cold-outreach." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
- The line Atlas added for a campaign send said "that button goes on a `ProposeElementClick` card the user clicks", as if the reader proposed it. Only the computerUse Subagent proposes a click, so the line now has the Subagent propose it and the reader tell the user the card is there.
