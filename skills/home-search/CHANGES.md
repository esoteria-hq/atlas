# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase or link rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "[Places Search](/opt/hatch/connectors/places/CONNECTOR.md)" became "Places Search (missing)". Atlas has no Places Search connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[Google Calendar](/opt/hatch/connectors/google_calendar/CONNECTOR.md)" became "Google Calendar (the `using-google` skill)". A Muse connector's CONNECTOR.md link is the matching Atlas `using-<app>` guide (mapping table: CONNECTOR.md links → the using-<app> guide).
- "[Outlook Calendar](/opt/hatch/connectors/outlook_calendar/CONNECTOR.md)" became "Outlook Calendar (the `using-microsoft` skill)". A Muse connector's CONNECTOR.md link is the matching Atlas `using-<app>` guide (mapping table: CONNECTOR.md links → the using-<app> guide).
- "[Redfin](/opt/hatch/connectors/redfin/CONNECTOR.md)" became "Redfin (missing)". Atlas has no Redfin connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[HasData](/opt/hatch/connectors/hasdata_mcp/CONNECTOR.md)" became "HasData (missing)". Atlas has no HasData connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[Custom Connectors and MCPs](/opt/muse/skills/custom-connector-setup/SKILL.md)" became "the `custom-connector-setup` skill". A link to another imported skill is rewritten to its Atlas name (spec, "Copying rules").

## Can't-do lines added

- Atlas can't do this step yet: maps and routing — in SKILL.md, above "Compare current listings and remove duplicates of the same property. C…"
- Atlas can't do this step yet: maps and routing — in SKILL.md, above "Plan a visit day only when the user asks. Check the calendar for free …"

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured `description` from the skill's `skill.yaml`; Muse's `title`, `category`, `include_in_prompt` and `availability` are dropped. It was rewritten later; Replaced gives it as it is now.
- "Requesting a tour sends the user's details: get their yes on the exact request first, and by email send it with DraftExternalMessage." — A tour request on a portal or by email sends the user's details to someone, so it waits for their yes (docs/adr/2026-10-29-approvals-follow-grok-bot-above-a-code-floor.md); Atlas emails with DraftExternalMessage.
- "Until then, have a computerUse Subagent read the travel time from Google Maps directions (google.com/maps/dir/<from>/<to>, with the departure time set) and give its source." — The map tools are missing, but Google Maps directions open in the cloud browser and LookAtPage reads a map, so a travel time is still within reach.
- "Until then, have a computerUse Subagent read the driving times from Google Maps directions (google.com/maps/dir/<from>/<to>, with the departure time set) and give their source." — The map tools are missing, but Google Maps directions open in the cloud browser, so driving times are still within reach.

## Replaced

- "If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — Atlas can't set up or build a connector from the chat (capability "adding a connector from chat"); AskToConnect searches the apps it can connect, and a hosted MCP server is added by the user on the Connectors page (desktop/src/renderer/app/connectors/CustomMcp.tsx; skills/using-custom-mcp).
- "These connectors depend on the user's channel or devices. `GetDynamicTools` shows which ones this session has." → "These work once the user connects them; `AskToConnect` with words shows which are connected and which can be." — An Atlas connector depends on the user connecting it on the Connectors page, not on a channel or device; AskToConnect's search mode says which are connected (atlas/tools/ask_to_connect.py).
- "Use `GetDynamicTools` to find other connectors and `Skill` to find related skills." → "Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills." — GetDynamicTools finds tools in this run, not connected-app operations; SearchAppActions finds those and AskToConnect the apps the user could connect.
- "Use local public records and map tools for property taxes, parcel boundaries and travel," → "Use local public records for property taxes and parcel boundaries, and Google Maps, through a computerUse Subagent, for travel," — Atlas has no map tools (capability "maps and routing"); Google Maps opens in its browser, which a computerUse Subagent drives.
- "In a fast market, offer a daily check for new matching listings with `routine_schedule`." → "In a fast market, offer a daily check for new matching listings, proposed with `UpdateRoutine` with action "create" for the user to confirm." — A daily check the user keeps is a routine, proposed with routine_propose for the user's confirmation; routine_schedule arranges later work for the current goal (atlas/tools/routines.py).


## Routine tools after rebase

Use the single `UpdateRoutine` tool from main, with create, get or delete as the action, and load
`writing-routines`. The removed routine tools and duplicate skill no longer ship.

## Replaced

- "Find and compare homes to buy or rent in the market where the user is looking, then plan open-house visits or request tours." → "When the user is looking for a home or apartment to buy or rent, asks about listings or prices in an area, or wants open houses or tours planned, read this before you search any listing site. Comparing home-loan offers is mortgage-comparison." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
- Lines Atlas added for Google Maps said to read it "in your browser"; they now have a computerUse Subagent read it.
