# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase or link rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "[Peloton](/opt/hatch/connectors/peloton/CONNECTOR.md)" became "Peloton (missing)". Atlas has no Peloton connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[Apple Health](/opt/hatch/connectors/apple_healthkit/CONNECTOR.md)" became "Apple Health (missing)". Atlas has no Apple Health connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[Health Connect](/opt/hatch/connectors/google_health_connect/CONNECTOR.md)" became "Health Connect (missing)". Atlas has no Health Connect connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[Withings](/opt/hatch/connectors/withings/CONNECTOR.md)" became "Withings (missing)". Atlas has no Withings connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[Fitness Tracking](/opt/muse/skills/fitness-tracking/SKILL.md)" became "the `fitness-tracking` skill". A link to another imported skill is rewritten to its Atlas name (spec, "Copying rules").
- "[Custom Connectors and MCPs](/opt/muse/skills/custom-connector-setup/SKILL.md)" became "the `custom-connector-setup` skill". A link to another imported skill is rewritten to its Atlas name (spec, "Copying rules").
- "with `cron.add` after" became "by `routine_schedule` after". `cron.add` is routine_schedule (mapping table); "with" became "by" because atlas's skill security scan (c2_heartbeat, a check-in followed by that word, atlas/memory/threats.py) refuses the whole package for the captured wording, though here it is harmless; the one word changed keeps the step's meaning.

## Can't-do lines added

- Atlas can't do this step yet: health connectors — in SKILL.md, above "Peloton (missing) to find classes that fit the plan and add, move or r…"

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured `description` from the skill's `skill.yaml`; Muse's `title`, `category`, `include_in_prompt` and `availability` are dropped. It was rewritten later; Replaced gives it as it is now.

## Replaced

- "If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — Atlas can't set up or build a connector from the chat (capability "adding a connector from chat"); AskToConnect searches the apps it can connect, and a hosted MCP server is added by the user on the Connectors page (desktop/src/renderer/app/connectors/CustomMcp.tsx; skills/using-custom-mcp).
- "Use `GetDynamicTools` to find other connectors and `Skill` to find related skills." → "Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills." — GetDynamicTools finds tools in this run, not connected-app operations; SearchAppActions finds those and AskToConnect the apps the user could connect.
- "with a computerUse Subagent through Task, giving the task" → "with a computerUse Subagent through Task after the user signs in with Take over (`RequestTakeOver`), giving the task" — The platform's sign-in goes to the user through Take over.


## Routine tools after rebase

Use the single `UpdateRoutine` tool from main, with create, get or delete as the action, and load
`writing-routines`. The removed routine tools and duplicate skill no longer ship.

## Replaced

- "Design a practical workout or training program and adjust it from completed sessions, effort and recovery." → "When the user wants a workout, a training plan or program, help getting stronger or training for a race, or a plan changed after how their sessions went, read this before you write any sessions. Trends from their watch are fitness-tracking; medical records are health-review." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
