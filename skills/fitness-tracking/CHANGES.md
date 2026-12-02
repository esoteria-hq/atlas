# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase or link rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "[Apple Health](/opt/hatch/connectors/apple_healthkit/CONNECTOR.md)" became "Apple Health (missing)". Atlas has no Apple Health connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[Health Connect](/opt/hatch/connectors/google_health_connect/CONNECTOR.md)" became "Health Connect (missing)". Atlas has no Health Connect connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[Withings](/opt/hatch/connectors/withings/CONNECTOR.md)" became "Withings (missing)". Atlas has no Withings connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[FORM](/opt/hatch/connectors/form_mcp/CONNECTOR.md)" became "FORM (missing)". Atlas has no FORM connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[Workout Planning](/opt/muse/skills/workout-planning/SKILL.md)" became "the `workout-planning` skill". A link to another imported skill is rewritten to its Atlas name (spec, "Copying rules").
- "[Health Review and Visit Preparation](/opt/muse/skills/health-review/SKILL.md)" became "the `health-review` skill". A link to another imported skill is rewritten to its Atlas name (spec, "Copying rules").
- "[Custom Connectors and MCPs](/opt/muse/skills/custom-connector-setup/SKILL.md)" became "the `custom-connector-setup` skill". A link to another imported skill is rewritten to its Atlas name (spec, "Copying rules").

## Can't-do lines added

- Atlas can't do this step yet: health connectors — in SKILL.md, above "Read phone-synced data from Apple Health on an iPhone or Health Connec…"

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured `description` from the skill's `skill.yaml`; Muse's `title`, `category`, `include_in_prompt` and `availability` are dropped. It was rewritten later; Replaced gives it as it is now.
- "Find that email with SearchEmailThreads and read the CSV with ReadConnectedFile." — Atlas can read the export email itself (SearchEmailThreads) and its attachment (ReadConnectedFile).

## Replaced

- "If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — Atlas can't set up or build a connector from the chat (capability "adding a connector from chat"); AskToConnect searches the apps it can connect, and a hosted MCP server is added by the user on the Connectors page (desktop/src/renderer/app/connectors/CustomMcp.tsx; skills/using-custom-mcp).
- "These connectors depend on the user's channel or devices. `GetDynamicTools` shows which ones this session has." → "These work once the user connects them; `AskToConnect` with words shows which are connected and which can be." — An Atlas connector depends on the user connecting it on the Connectors page, not on a channel or device; AskToConnect's search mode says which are connected (atlas/tools/ask_to_connect.py).
- "Use `GetDynamicTools` to find other connectors and `Skill` to find related skills." → "Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills." — GetDynamicTools finds tools in this run, not connected-app operations; SearchAppActions finds those and AskToConnect the apps the user could connect.
- "- Many wearable apps can share their data into Apple Health or Health Connect once the user turns that on in the app, which lets you read it directly." → "- Ask the user to export the data, such as Apple Health's Export All Health Data or a Garmin or WHOOP CSV, and send it; read it with ReadMessageFile, or copy it with CopyToCloudComputer and work through it in terminal." — Atlas reads neither Apple Health nor Health Connect (capability "health connectors"); an export the user sends is read with ReadMessageFile or worked through in terminal after CopyToCloudComputer.
- "without a connector with a computerUse Subagent through Task. Give the task" → "without a connector with a computerUse Subagent through Task; the user signs in with Take over (`RequestTakeOver`), and you carry on after Hand back. Give the task" — The account's sign-in goes to the user through Take over (RequestTakeOver).
- "Save explicit preferences, such as goals or preferred units, where they help later." → "Save explicit preferences, such as goals or preferred units, with `UpdateMemory` as a 'Prefers:' entry." — In Atlas, lasting preferences go in memory (atlas/tools/memory.py).

## Replaced

- "Review activity, sleep, recovery and body measurements over time against the user's goals, using comparable data from their devices and apps." → "When the user asks how their steps, workouts, sleep, recovery, heart rate or weight have been trending, or what their watch, Apple Health or fitness app shows, read this before you read or compare any numbers. Planning workouts is workout-planning; medical records or a doctor visit is health-review." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
