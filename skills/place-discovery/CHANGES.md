# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase or link rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "- Use `widget.create_map_widget` with one `rich_place` element per place. Take `place_id`, the canonical `name` and `coordinate` from the same details record:" — Muse's map widget, which Atlas lacks (can't-do line: maps and routing, kept above the first step); the line added after it gives Atlas's route.
- "- Put the places named in the text first, in the order they were named, then other relevant returned places that have an ID and coordinates. Omit any place whose details or coordinates are missing, and never infer an ID or geocode a name." — Muse's map widget, which Atlas lacks (can't-do line: maps and routing, kept above the first step); the line added after it gives Atlas's route.
- "- Create one map per answer and present its returned embed once." — Muse's map widget, which Atlas lacks (can't-do line: maps and routing, kept above the first step); the line added after it gives Atlas's route.
- "- If map creation fails, answer without a map. Do not retry or build an HTML or image map instead." — Muse's map widget, which Atlas lacks (can't-do line: maps and routing, kept above the first step); the line added after it gives Atlas's route.
- "```json { "elements": [ { "kind": "rich_place", "place_id": "<numeric ID>", "name": "<name from the same record>", "coordinate": {"latitude": 0.0, "longitude": 0.0} } ] } ```" — The map widget's request shape, for the widget Atlas lacks.

## Renamed beyond single names

- "[Places Search](/opt/hatch/connectors/places/CONNECTOR.md)" became "Places Search (missing)" (3 times). Atlas has no Places Search connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[HasData](/opt/hatch/connectors/hasdata_mcp/CONNECTOR.md)" became "HasData (missing)". Atlas has no HasData connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[Custom Connectors and MCPs](/opt/muse/skills/custom-connector-setup/SKILL.md)" became "the `custom-connector-setup` skill". A link to another imported skill is rewritten to its Atlas name (spec, "Copying rules").

## Can't-do lines added

- Atlas can't do this step yet: maps and routing — in SKILL.md, above "Search for candidates with a place search, following the Places Search…"
- Atlas can't do this step yet: maps and routing — in SKILL.md, above "Show one map whenever a chosen place has a place ID and coordinates, e…"
- Atlas can't do this step yet: maps and routing — in SKILL.md, above "For directions, routes or travel times, use `map.navigation` instead o…"
- Atlas can't do this step yet: maps and routing — in references/map-presentation.md, above "Before creating a map, use details for the chosen numeric place IDs as…"

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured `description` from the skill's `skill.yaml`; Muse's `title`, `category`, `include_in_prompt` and `availability` are dropped. It was rewritten later; Replaced gives it as it is now.
- "- Without a place search, find candidates with `WebSearch` and with Google Maps through a computerUse Subagent, and confirm each place's address and hours on its own site." — The marked place-search step blocked the skill's first step with no route; Atlas finds places with WebSearch and Google Maps in its browser.
- "- Without it, have a computerUse Subagent read the route and time Google Maps gives, and say they are Google's estimate." — The marked routing step had no route; Atlas reads Google Maps' route and time in its browser.
- "- Give each place's verified address and returned link instead, as SKILL.md says." — The map file's remaining step had no route without the map widget; SKILL.md's no-map line is Atlas's route.

## Replaced

- "When every named place has a comparable `avg_rating`, order them highest first." → "When every named place has a comparable rating from the same source, order them highest first." — avg_rating is a field of the Places Search connector Atlas lacks.
- "- Use `GetDynamicTools` to find other connectors and `Skill` to find related skills." → "- Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills." — GetDynamicTools finds tools in this run; SearchAppActions finds connected apps' operations and AskToConnect the apps the user could connect.
- "- If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "- If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — Atlas can't set up or build a connector from the chat; the user connects an app through its Connect card or adds a hosted MCP server on the Connectors page (skills/using-custom-mcp).
- "- These connectors depend on the user's channel or devices. `GetDynamicTools` shows which ones this session has." → "- These work once the user connects them; `AskToConnect` with words shows which are connected and which can be." — Atlas's connectors depend on the user connecting them, not on a channel or device; AskToConnect's search says which are connected.

## Replaced

- "Find and compare places to go, such as restaurants, cafes, shops, parks and attractions, with verified locations, hours and a map." → "When the user asks where to go, what's nearby, or for a good cafe, shop, park, bar or thing to do in an area, read this before you name a single place. Where to eat is restaurant-recommendations; booking a table is restaurant-booking." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
- Lines Atlas added for Google Maps said to use it "in your browser"; they now have a computerUse Subagent use it.
