# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- Each link to a Muse connector doc, `[<App>](/opt/hatch/connectors/<app>/CONNECTOR.md)`, became "<App> (the using-<app> skill)", naming Atlas's connector guide for that app (mapping table: CONNECTOR.md links → the using-<app> guide), or that guide marked (missing) where Atlas has no connector for the app.
- Each link to another Muse skill, `[<Title>](/opt/muse/skills/<name>/SKILL.md)`, became "the <name> skill" (spec, Copying rules); Customer Outreach is named by its Atlas name, `lifecycle-email`.

## Can't-do lines added

- Atlas can't do this step yet: widgets in replies

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured skill.yaml description, renamed by the table; Muse's `include_in_prompt` and other skill.yaml fields are dropped. It was rewritten later; Replaced gives it as it is now.
- "- YouTube, TikTok, LinkedIn and X public reads (`ReadYouTubeItem`, `ListTikTokVideos`, `ListLinkedInCompanyPosts`, `ListXUserPosts`) give the public views, likes and comments on the user's own posts; reach, impressions and follower splits need the network's analytics site." — Atlas reads public counts on the user's own posts with ReadYouTubeItem, ListTikTokVideos, ListLinkedInCompanyPosts and ListXUserPosts; the list named only connectors Atlas lacks.
- "- Buffer and Postiz, when switched on for this profile and connected (the `using-hosted-mcp-communications` skill), for the performance of posts published through them." — Buffer and Postiz are hosted MCP presets that report post performance (skills/using-hosted-mcp-communications/references/buffer.md, postiz.md); presets start switched off per profile (atlas/hosted_mcp_catalog.py), so the line is conditional.
- "- Instead, when a grid helps, make it as an .html page with `WriteDocument`, which opens beside the chat; otherwise use a short labelled list." — An in-reply widget is impossible, but WriteDocument makes the same grid as an .html page that opens beside the chat (atlas/tools/documents.py).
- "Draw a chart with `WriteDocument` (an .html page or a spreadsheet chart)." — Atlas's chat renders no charts; a chart needs a file, which WriteDocument makes.

## Replaced

- "- Comparisons with competitors, peers or industry norms use Social Competitor Analysis, which `Skill` finds when this session has it. Public figures cannot fill a gap in the user's private metrics." → "- Comparisons with competitors, peers or industry norms are a separate question; public figures cannot fill a gap in the user's private metrics." — Atlas bundles no Social Competitor Analysis skill, so Skill can't find it.
- "- Use `GetDynamicTools` to find other connectors and `Skill` to find related skills." → "- Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills." — GetDynamicTools finds tools in this run; SearchAppActions finds connected apps' operations and AskToConnect the apps the user could connect.
- "- If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "- If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — Atlas can't set up or build a connector from the chat; the user connects an app through its Connect card or adds a hosted MCP server on the Connectors page (skills/using-custom-mcp).
- "- These connectors depend on the user's channel or devices. `GetDynamicTools` shows which ones this session has." → "- These work once the user connects them; `AskToConnect` with words shows which are connected and which can be." — Atlas's connectors depend on the user connecting them, not on a channel or device; AskToConnect's search says which are connected.


## Routine tools after rebase

Use the single `UpdateRoutine` tool from main, with create, get or delete as the action, and load
`writing-routines`. The removed routine tools and duplicate skill no longer ship.

## Replaced

- "Analyze the user's own social posts and account metrics, explain what worked and recommend the next experiment." → "When the user asks how their posts are doing, which posts worked best, how a launch landed on Instagram, LinkedIn, X, YouTube or another network, or what to post next, read this before you pull any numbers. Writing or posting content is social-publishing." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
