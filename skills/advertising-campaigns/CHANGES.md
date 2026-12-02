# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "only for what the connector cannot do, which is Billing and Payments, a campaign the advertiser chooses to build themselves, and a customer list of thousands of rows" — Atlas has no Meta Business Manager connector (its guide is marked missing), so Ads Manager is the only way Atlas reaches a Meta ad account, and "only for what the connector cannot do" would keep it off the one route it has.

## Renamed beyond single names

- Each link to a Muse connector doc, `[<App>](/opt/hatch/connectors/<app>/CONNECTOR.md)`, became "<App> (the using-<app> skill)", naming Atlas's connector guide for that app (mapping table: CONNECTOR.md links → the using-<app> guide), or that guide marked (missing) where Atlas has no connector for the app.
- Each link to another Muse skill, `[<Title>](/opt/muse/skills/<name>/SKILL.md)`, became "the <name> skill" (spec, Copying rules); Customer Outreach is named by its Atlas name, `lifecycle-email`.
- "through `browser.browse`" became "with a computerUse Subagent through Task". Mapping table: browser.browse → a computerUse Subagent through Task, with "with" so the sentence reads.
- In references/analysis.md: "such as Meta's [evidence](/opt/hatch/connectors/meta_ads/references/evidence.md) and [metrics](/opt/hatch/connectors/meta_ads/references/metrics.md)." became "such as Meta's evidence and metrics in the `using-meta-ads` skill (missing).". Muse's Meta connector references were never captured and Atlas has no Meta Ads connector, so the links name that connector's guide, marked missing (mapping table: /opt/hatch/ → the package's own files; CONNECTOR.md → the using-<app> guide).
- In references/presentation.md: "such as Meta's [chart renderer](/opt/hatch/connectors/meta_ads/references/charts.md)." became "such as Meta's chart renderer in the `using-meta-ads` skill (missing).". Muse's Meta connector references were never captured and Atlas has no Meta Ads connector, so the links name that connector's guide, marked missing (mapping table: /opt/hatch/ → the package's own files; CONNECTOR.md → the using-<app> guide).

## Can't-do lines added

None.

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured skill.yaml description, renamed by the table; Muse's `include_in_prompt` and other skill.yaml fields are dropped. It was rewritten later; Replaced gives it as it is now.
- "- When Ryze AI is switched on for this profile and connected (the `using-hosted-mcp-productivity` skill), it reads Google Ads and Meta Ads performance, GA4 and Search Console in one place." — Ryze AI is a hosted MCP preset that reads Google Ads and Meta Ads (skills/using-hosted-mcp-productivity/references/ryze-ai.md); presets start switched off per profile (atlas/hosted_mcp_catalog.py), so the line is conditional.
- "Have the Subagent save a paused campaign with ordinary clicks. Publishing, a budget increase and any payment step spend the advertiser's money, so the Subagent proposes that button with `ProposeElementClick`, and its card waits in the chat: tell the user it's there. The ad account's sign-in goes to the user with Take over (`RequestTakeOver`)." — Atlas reaches ad accounts only in its browser, through a computerUse Subagent; a click that starts or raises spend is money, which always gets a card (docs/adr/2026-10-29-approvals-follow-grok-bot-above-a-code-floor.md), the Subagent's ProposeElementClick card in the chat; and a sign-in is the user's through Take over.

## Replaced

- "Offer a recurring read-only report through `routine_schedule`, or a one-time approved change, instead." → "Offer a recurring read-only report as a routine with `UpdateRoutine` with action "create", or a one-time approved change, instead." — A standing report the user keeps is a routine made with routine_propose; routine_schedule arranges later work for the current goal (atlas/tools/routines.py).
- "- When a chart is asked for by name, draw it with an available renderer, such as Meta's chart renderer in the `using-meta-ads` skill (missing)." → "- When a chart is asked for by name, draw it with `WriteDocument`: an .html page with the chart built in, or a spreadsheet chart." — Atlas has no Meta chart renderer; WriteDocument makes an .html page or a spreadsheet chart (atlas/document_models.py, Sheet.charts).
- "Follow the platform's own audience guidance in its connector docs." → "Follow the platform's own audience guidance in its help pages (`WebSearch`, `WebFetch`)." — Atlas has no connector docs for ad platforms; their help pages are public.
- "- For a platform's field definitions, levels and coverage, read its connector docs, such as Meta's evidence and metrics in the `using-meta-ads` skill (missing)." → "- For a platform's field definitions, levels and coverage, read the platform's own help pages (`WebSearch`, `WebFetch`)." — Atlas has no Meta Ads guide; the platform's help pages are public.
- "- Use `GetDynamicTools` to find other connectors and `Skill` to find related skills." → "- Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills." — GetDynamicTools finds tools in this run; SearchAppActions finds connected apps' operations and AskToConnect the apps the user could connect.
- "- If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "- If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — Atlas can't set up or build a connector from the chat; the user connects an app through its Connect card or adds a hosted MCP server on the Connectors page (skills/using-custom-mcp).


## Routine tools after rebase

Use the single `UpdateRoutine` tool from main, with create, get or delete as the action, and load
`writing-routines`. The removed routine tools and duplicate skill no longer ship.

## Merged: distro-bot's `ad-accounts`, `ad-creative` and `campaign-loop`

Their export column list, "build paused, read back, start on a second yes", copy lengths, the
pre-show claim checklist, one change per campaign per pass, never calling a winner below the sample
and the learn log come in as `references/accounts-copy-and-the-loop.md`, with a pointer from
SKILL.md, as decided. Muse's text is unchanged. Image and video generation stays out, and so does
the autopilot: Atlas never runs recurring spend-adjacent changes.

## Added

- "- Use [accounts, copy and the improvement loop](references/accounts-copy-and-the-loop.md) to read and change an ad account, write ad copy to each platform's lengths, and improve a running campaign one change at a time." — SKILL.md's pointer, under a new heading "Run campaigns pass by pass".
- "Keep the plans, the change log and the learn log in the Project selected for this work (project_list); with no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for them." — distro-bot kept these under its own home folder; a file that lasts across chats lives in a Project.
- "Connector first. Without one, the ad account in the cloud computer's browser after the user signs in with Take over (`RequestTakeOver`): the reporting table's text or a screenshot, never a click that changes anything. Sessions stay in that browser, so never sign out or switch accounts." — ad-accounts' connect order, without SearchPlugins and request_box_help: Atlas offers connectors on the Connectors page, and a sign-in is the user's, through Take over.
- "Export: name the report to download (by day: campaign, ad set, ad, spend, impressions, clicks, results, value), dropped in chat. Connector output in another shape: write a CSV with those columns first." — the export column list, without the bot's ingest helper.
- "Creative: each ad's text, headline, image or video, audience, and landing page." — without the bot's `<home>/accounts` file.
- "Connector: make the change, then read it back. Browser: a screenshot before, the edit, then a screenshot showing the new value. New campaigns and ad sets are built paused and read back; starting them is a separate approval, on the publish card." — "started on a second yes" becomes the card that starts spend, as SKILL.md's Websites section says.
- "Never touch billing, payment methods, users and access, account or pixel settings, or terms. Never delete anything." — ad-accounts' Never list.
- "One angle per ad: the hook, the claim and its proof, the offer, the call to action. 3 to 5 variants that differ in one thing (hook, visual, or offer), so the test reads." — ad-creative's Brief, without the bot's playbook and positioning files.
- "Platform lengths: Meta primary text near 125 characters and headlines near 40, Google headlines 30 and descriptions 90, X 280. Before showing: every number has a source, no testimonial or customer name without permission, no competitor named, nothing the product can't do today, and nothing ad rules ban (health, money, or personal-attribute claims, before and after)." — ad-creative's Copy, without the voice teammate.
- "1. Fresh numbers, read as above." — campaign-loop's step 1, without the bot's status and playbook helper.
- "2. Pacing against the budget, flags (spikes, cost jumps, stopped results, stale data), winners and losers with their confidence, fatigue, channel mix. A spend or broken-results flag leads." — step 2, the bot's report helper's contents.
- "3. At most one change per campaign per pass: pause a loser, refresh a tired ad, add a variant from a winner, tune targeting, or move budget toward the best cost per result. Never call a winner below the sample the analysis names." — step 3, without the bot's targeting file and playbook.
- "4. Show the change with its numbers and wait for the user. A change that starts or raises spend goes on its card." — step 4's ask lane, in Atlas's terms; the autopilot lane is dropped.
- "5. One line in the learn log per result: what won, by how much, at what confidence, and what lost." — step 5, the learn log.
- "Report: spend against the budget, then results and cost per result by channel with the change since last period, what changed and why, flags, and the next tests. Numbers carry source and date. A quiet day is one line." — campaign-loop's Report, "the cap" as the budget.

## Not taken

- "## Images and video" — generation through the bot's helper and the user's FAL, Higgsfield or xAI keys; dropped as decided.
- "## Deliver" — one SendToUser message with the images.
- "## Autopilot guardrails" — Atlas never runs recurring spend-adjacent changes, as decided.
- "## New campaign" and "## Undo" — the bot's plan files and its propose, approve and revert helper; SKILL.md already plans a new campaign and gets its approvals.
- "distro.py set platform <name> <connector|browser|export> "<account>". Never re-ask a declined card." — the bot's helper.

## Replaced

- "Plan, launch and improve paid advertising, from the business goal, audience and channel to creative, budget, approval and performance analysis. Use for any request to write or create an ad, even with no platform named or in a restricted category, and for whether an image, claim, logo, likeness or copy may be used in an ad." → "When the user wants to run, write or improve a paid ad, spend on Google, Meta, LinkedIn or TikTok ads, asks why their ads aren't bringing results, or asks whether an image, claim or logo may be used in an ad, read this before you plan, write ad copy or open an ad account. An email outreach campaign is campaign." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
- The line Atlas added for spend clicks told the reader to propose the click itself: "Save a paused campaign with ordinary clicks. Publishing, a budget increase and any payment step spend the advertiser's money, so put that button on a `ProposeElementClick` card the user approves." Only the computerUse Subagent proposes a click, so the line now has the Subagent propose it and the reader tell the user the card is there.
