# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "Hand over a Muse artifact through its card. `artifact.status` with the slug returns the `card.widget_id` to pass to `widget.present`." — Atlas shows a file it made in the chat itself; there is no artifact card, widget id or widget.present to hand it over with.

## Renamed beyond single names

- Each link to a Muse connector doc, `[<App>](/opt/hatch/connectors/<app>/CONNECTOR.md)`, became "<App> (the using-<app> skill)", naming Atlas's connector guide for that app (mapping table: CONNECTOR.md links → the using-<app> guide), or that guide marked (missing) where Atlas has no connector for the app.
- Each link to another Muse skill, `[<Title>](/opt/muse/skills/<name>/SKILL.md)`, became "the <name> skill", marked (missing) where Atlas doesn't bundle that skill (spec, Copying rules).
- "- A Muse page (`artifact.create_web_static`)" became "- An Atlas page (`artifact.create_web_static`)". "Muse" → "Atlas" with its article.
- "- A Muse app (`artifact.create_web_fullstack`)" became "- An Atlas app (`artifact.create_web_fullstack`)". "Muse" → "Atlas" with its article.
- "follow `~/docs/artifacts.md`." became "follow `~/docs/artifacts.md` (missing).". Muse's manual was never captured, so it is marked missing.
- "For a Muse artifact, pass" became "For an Atlas artifact, pass". "Muse" → "Atlas" with its article.
- "When the user reports that a Muse artifact misbehaves" became "When the user reports that an Atlas artifact misbehaves". "Muse" → "Atlas" with its article.
- "such as a private Muse app," became "such as a private Atlas app,". "Muse" → "Atlas".

## Can't-do lines added

- Atlas can't do this step yet: public pages
- Atlas can't do this step yet: apps that save data
- Atlas can't do this step yet: public pages
- Atlas can't do this step yet: apps that save data

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured skill.yaml description, renamed by the table; Muse's `include_in_prompt` and other skill.yaml fields are dropped. It was rewritten later; Replaced gives it as it is now.
- "Publish or deploy a hosted app only when the user asks for it: `RunAppAction` shows the exact change for review before it runs, as the `using-hosted-mcp-engineering` skill says." — In SKILL.md: Deploying a hosted app is publishing; the line names the tool's own review (generic MCP changes keep exact review) rather than a card rule, by the developer's approvals decision (audit-muse app-creation 7).
- "Webflow (the `using-hosted-mcp-productivity` skill) for a Webflow site." — In SKILL.md: Webflow and Framer have hosted MCP presets (references/webflow.md, references/framer.md), listed under When available because presets start switched off (audit-muse app-creation 4).
- "Framer (the `using-hosted-mcp-design` skill) for a Framer site." — In SKILL.md: Webflow and Framer have hosted MCP presets (references/webflow.md, references/framer.md), listed under When available because presets start switched off (audit-muse app-creation 4).

## Replaced

- "Atlas can't do this step yet: public pages - An Atlas page (`WriteDocument` with an `.html` file) can be shared as a public link, but every visitor runs it alone and nothing they enter is saved." → "- An Atlas page (`WriteDocument` with an `.html` file, everything inline) opens as a preview beside the chat for the user alone. It can't load anything from the internet, fetch new data or save what's entered. Atlas can't do this step yet: public pages - An Atlas page can be shared as a public link, where every visitor runs it alone." — In SKILL.md: An Atlas page is a sealed preview beside the chat that loads nothing from the internet (PublishFile, WriteDocument); the public-pages mark stays on the public-link part (audit-muse app-creation 1).
- "- For an Atlas artifact, pass the user's exact request and follow `~/docs/artifacts.md` (missing). Change an existing artifact with `WriteDocument` (mode edit)." → "- For an Atlas page, write its whole code as `WriteDocument`'s content, with scripts, styles, fonts and pictures inside the file. Change it with `WriteDocument` (mode edit)." — In SKILL.md: Atlas's page flow is known: WriteDocument with everything inline (PublishFile's description) (audit-muse app-creation 2).
- "- When the user reports that an Atlas artifact misbehaves or asks how it behaves, use `CheckDocument` rather than reading its source yourself." → "- When the user reports that an Atlas page misbehaves or asks how it behaves, read its source (copy it with `CopyToCloudComputer`, then `Read`), or open it in the cloud browser to see it run." — In SKILL.md: CheckDocument treats an .html file as text and can't run the page (atlas/integrations/document_worker.py) (audit-muse app-creation 3).
- "If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "If nothing here fits, offer an app on the Connectors page with `AskToConnect`; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — In SKILL.md: Atlas can't set up or build a connector from the chat; an app is connected on the Connectors page (AskToConnect) and a hosted MCP server is added there under Custom MCP connections (audit-muse X1).
- "such as [Webflow](https://webflow.com/), [Framer](https://www.framer.com/), [Squarespace]" → "such as [Squarespace]" — In SKILL.md: Webflow and Framer moved under When available as hosted MCP connectors (audit-muse app-creation 4).
- "Connecting a custom domain in Lovable or Replit is one example, since neither connector has a domain operation." → "Connecting a custom domain in Lovable or Replit is one example when `SearchAppActions` shows no domain operation." — In SKILL.md: Muse's claim about its own connectors, unchecked against Atlas's hosted MCP contracts (audit-muse app-creation 6).
- "- [Airtable](https://airtable.com/) and [Glide]" → "- Airtable (the `using-airtable` skill) and [Glide]" — In SKILL.md: Atlas has an Airtable connector (audit-muse app-creation 5).

## Replaced

- "Build or improve an app, page or tool for a concrete need, choosing between an Atlas artifact and a hosted builder, and verify that it works for the people who will use it." → "When the user wants an app, a web page, a calculator or another small tool built or changed, or asks you to make something in Lovable, Replit or Vercel, read this before you write any code or open a builder: who will use it decides between a private Atlas page and a hosted app. A report or dashboard to read is canvas." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
