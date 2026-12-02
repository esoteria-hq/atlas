# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase or link rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "[Custom Connectors and MCPs](/opt/muse/skills/custom-connector-setup/SKILL.md)" became "the `custom-connector-setup` skill". A link to another imported skill is rewritten to its Atlas name (spec, "Copying rules").
- "/opt/hatch/bin/media-library" became "media-library" (2 times). Muse's bundled commands live in /opt/hatch/bin, which Atlas has no copy of; the command keeps its name and its steps carry a can't-do line (mapping table: /opt/hatch/ paths).

## Capture fixes

- "Ñ" became "—" and " ? " in the Workflow rule became " → ". The capture converted characters outside plain ASCII from the clipboard's Latin-1 (PR #144's workspace-files README), so Muse's em dashes and arrows arrived as stray letters.

## Can't-do lines added

- Atlas can't do this step yet: photo library — in SKILL.md, above "Search connected galleries for explicit gallery requests, or when uplo…"
- Atlas can't do this step yet: photo library — in SKILL.md, above "Use `Shell` to run `media-library <subcommand> [options]` for uploa…"
- Atlas can't do this step yet: maps and routing — in SKILL.md, above "**Location.** Geocoded city/county, state, and country names are in th…"
- Atlas can't do this step yet: photo library

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured `description` from the skill's `skill.yaml`; Muse's `title`, `category`, `include_in_prompt` and `availability` are dropped.

## Replaced

- "If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — Atlas can't set up or build a connector from the chat (capability "adding a connector from chat"); AskToConnect searches the apps it can connect, and a hosted MCP server is added by the user on the Connectors page (desktop/src/renderer/app/connectors/CustomMcp.tsx; skills/using-custom-mcp).
- "Use `GetDynamicTools` to find other connectors and `Skill` to find related skills." → "Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills." — GetDynamicTools finds tools in this run, not connected-app operations; SearchAppActions finds those and AskToConnect the apps the user could connect.
- "Find the user's photos in Atlas's uploaded library or a connected device gallery. The `media-library` CLI covers uploaded photos only." → "Atlas has no photo library of its own. Find the user's photos on their Mac with SearchMacFiles (kind image, after/before), read Apple Photos' dates, places and albums with Shell (with the Mac's machineId) on a copy of its Photos.sqlite when the Mac allows it, and show a photo by putting its Mac path on a MEDIA line." — Atlas has no uploaded photo library or device gallery (capability "photo library"), but reaches the user's photos on their Mac: SearchMacFiles takes kind image with dates, Shell (with the Mac's machineId) reads another app's database from a copy, and a Mac path goes on a MEDIA line.
- "- This skill uses native tools and does not require an account connector." → "- Photos the user keeps in Google Drive or OneDrive are found with SearchConnectedFiles." — False about Atlas, which has none of these native tools; SearchConnectedFiles reaches photos in the user's drives.
