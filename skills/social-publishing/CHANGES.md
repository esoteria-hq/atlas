# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "only for a personal photo or video post when Facebook Internal is not available, since the Facebook connector publishes personal posts as text only" — Atlas has neither Facebook connector (both guides are marked missing), so the Facebook site is Atlas's only way to post there, not a fallback for what a connector can't do.
- "only to edit a caption or to delete or archive a post, which the Instagram connector cannot do" — Atlas has no Instagram connector (its guide is marked missing), so the Instagram site is Atlas's only way to post there, not a fallback for what the connector can't do.
- "- Moltbook (the `using-moltbook` skill (missing)) for posting as the user's agent on Moltbook, the social network for AI agents." — Atlas can't reach this app: it has no connector or hosted MCP preset for it, so the line pointed at a missing guide with no route.
- "- vidIQ (the `using-vidiq` skill (missing)) for YouTube titles, thumbnails and scripts." — Atlas can't reach this app: it has no connector or hosted MCP preset for it, so the line pointed at a missing guide with no route.
- "- FLUX by Black Forest Labs (the `using-black-forest-labs` skill (missing)) for generating and editing images." — Atlas can't reach this app: it has no connector or hosted MCP preset for it, so the line pointed at a missing guide with no route.
- "- Magnific (the `using-magnific` skill (missing)) for upscaling, resizing and cleaning up images, and for generating images and video." — Atlas can't reach this app: it has no connector or hosted MCP preset for it, so the line pointed at a missing guide with no route.

## Renamed beyond single names

- Each link to a Muse connector doc, `[<App>](/opt/hatch/connectors/<app>/CONNECTOR.md)`, became "<App> (the using-<app> skill)", naming Atlas's connector guide for that app (mapping table: CONNECTOR.md links → the using-<app> guide), or that guide marked (missing) where Atlas has no connector for the app.
- Each link to another Muse skill, `[<Title>](/opt/muse/skills/<name>/SKILL.md)`, became "the <name> skill" (spec, Copying rules); Customer Outreach is named by its Atlas name, `lifecycle-email`.
- "through `browser.browse`" became "with a computerUse Subagent through Task". Mapping table: browser.browse → a computerUse Subagent through Task, with "with" so the sentence reads.

## Can't-do lines added

- Atlas can't do this step yet: generating video

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured skill.yaml description, renamed by the table; Muse's `include_in_prompt` and other skill.yaml fields are dropped. It was rewritten later; Replaced gives it as it is now.
- "- When Krea, fal.ai, Runway or HeyGen is switched on for this profile and connected (the `using-hosted-mcp-design` skill), generate through `RunAppAction`; generation can use the user's credits there." — The creative-connector half of the marked step is possible: Krea, fal.ai, Runway and HeyGen are hosted MCP presets (atlas/hosted_mcp_catalog.json; skills/using-hosted-mcp-design); presets start switched off per profile (atlas/hosted_mcp_catalog.py), so the line is conditional and the marks for built-in generation stay.
- "- Buffer, Postiz and Zernio, when switched on for this profile and connected (the `using-hosted-mcp-communications` skill), for drafting, scheduling and publishing posts across the user's connected networks." — Buffer, Postiz and Zernio are hosted MCP presets that draft, schedule and publish across networks (skills/using-hosted-mcp-communications/references/buffer.md, postiz.md, zernio.md); presets start switched off per profile, so the line is conditional.
- "- Hand each network's sign-in to the user with Take over (`RequestTakeOver`) and carry on after Hand back. Attach media from the cloud computer with `AttachFileToElement`." — No social network has a connector in Atlas, so every post is made in Atlas's browser: a sign-in is the user's through Take over, and AttachFileToElement attaches files from the cloud computer.

## Replaced

- "When the user supplied the exact text and media, the connector's own approval prompt is that check." → "When the user supplied the exact text and media, their request is that check." — Atlas has no social connector with an approval prompt; under Atlas's approvals the user's own request for that exact post is the check (docs/adr/2026-10-29-approvals-follow-grok-bot-above-a-code-floor.md).
- "- Let delegated or scheduled work publish only the exact post the user approved. Prefer the platform's own scheduling when the connector supports it." → "- Subagents and routine runs prepare posts and never publish them, so publishing waits for the user's yes. Prefer the platform's own scheduling for a set time." — Atlas's subagents never send and a routine run never asks the user, so neither publishes (atlas/harness/delegation.py; atlas/tools/routines.py).
- "against the limits in each connector's docs." → "against each network's own published limits." — Atlas has no social connector docs; each network publishes its own limits.
- "- Runway (the `using-hosted-mcp-design` skill) for generating" → "- Runway, when switched on for this profile and connected (the `using-hosted-mcp-design` skill), for generating" — Hosted MCP presets start switched off per profile (atlas/hosted_mcp_catalog.py); an admin turns one on with hosted_mcp.enabled.
- "- HeyGen (the `using-hosted-mcp-design` skill) for presenter" → "- HeyGen, when switched on for this profile and connected (the `using-hosted-mcp-design` skill), for presenter" — Hosted MCP presets start switched off per profile (atlas/hosted_mcp_catalog.py).
- "- Krea (the `using-hosted-mcp-design` skill) for generating images" → "- Krea, when switched on for this profile and connected (the `using-hosted-mcp-design` skill), for generating images" — Hosted MCP presets start switched off per profile (atlas/hosted_mcp_catalog.py).
- "- Use `GetDynamicTools` to find other connectors and `Skill` to find related skills." → "- Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills." — GetDynamicTools finds tools in this run; SearchAppActions finds connected apps' operations and AskToConnect the apps the user could connect.
- "- If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "- If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — Atlas can't set up or build a connector from the chat; the user connects an app through its Connect card or adds a hosted MCP server on the Connectors page (skills/using-custom-mcp).
- "- These connectors depend on the user's channel or devices. `GetDynamicTools` shows which ones this session has." → "- These work once the user connects them; `AskToConnect` with words shows which are connected and which can be." — Atlas's connectors depend on the user connecting them, not on a channel or device; AskToConnect's search says which are connected.

## Merged: x-brief's "Draft a post or reply"

Its three-shape rule comes in as the section "Draft a post or reply", with its thread, reply and
attribution rules, as decided. Muse's text is unchanged. SOURCE.json's entry marked `merged` names
the template, its creator and the file it fed.

## Added

- "- Ask nothing you can infer. The user's angle is the only thing worth asking about, and only when the item allows more than one." — step 1.
- "- Match how they write. With past posts in hand, keep their sentence length, casing, and vocabulary. Without them, write plain and short and say you guessed at the voice." — step 2, as captured.
- "- Give three drafts in different shapes: the flat statement, the one with a specific number or example, and the question. Each under 280 characters on X unless they asked for a thread." — step 3; "on X" since this skill covers every network.
- "- A thread gets a first post that stands on its own, then three to six posts of one point each, and a last post with the link. A reply stays under two sentences and adds something the original post did not say." — steps 4 and 5.
- "- Attribute anything you took from someone else's post, with the link. Never claim a number, a customer, or a result the user has not given you. Never write engagement bait, and never write a subtweet about a named person." — steps 6 and 7.

## Not taken

- "Inputs: the item or thread they picked, their beat, and their own past posts when they have shared any." — x-brief's daily-brief items.
- "Never post, reply, like, or DM, even when the user asked for the draft. Sending is a separate yes for that specific message." — "Get approval for the exact post" already covers it, and a post goes out from its card.
- "Save drafts dated under x-brief." — x-brief's own folder.

## Can't-do lines removed

- "generating images" above "Start from the user's own photos and videos. Generate images or video …": Atlas makes pictures with GenerateImage (2026-11-03 verification, issue 72).

## Replaced

- "Plan, create and publish or schedule social posts once the user approves the exact copy and media, then verify each post went out." → "When the user wants a post, thread, reply or caption written for X, LinkedIn, Instagram, Facebook or another network, or wants something posted or scheduled, read this before you draft or publish. How past posts performed is social-content-performance." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
