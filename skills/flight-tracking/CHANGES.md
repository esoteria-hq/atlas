# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase or link rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- ", or when the runtime hands off a validated booking for an upcoming flight" — False about Atlas: no runtime hands Atlas a validated booking; monitoring starts when the user asks.
- "Either one authorizes the watch, so after a runtime handoff start without asking." — False about Atlas: there is no runtime handoff, so the user's request is the only authority to start the watch.
- "Do not call the CLI to test availability." — Atlas has no Duffel CLI; there is nothing to call.

## Renamed beyond single names

- "[FlightAware](/opt/hatch/connectors/flightaware/CONNECTOR.md)" became "FlightAware (missing)" (2 times). Atlas has no FlightAware connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[Gmail](/opt/hatch/connectors/gmail/CONNECTOR.md)" became "Gmail (the `using-google` skill)". A Muse connector's CONNECTOR.md link is the matching Atlas `using-<app>` guide (mapping table: CONNECTOR.md links → the using-<app> guide).
- "[Outlook Mail](/opt/hatch/connectors/outlook_mail/CONNECTOR.md)" became "Outlook Mail (the `using-microsoft` skill)". A Muse connector's CONNECTOR.md link is the matching Atlas `using-<app>` guide (mapping table: CONNECTOR.md links → the using-<app> guide).
- "[Duffel](/opt/hatch/connectors/duffel/CONNECTOR.md)" became "Duffel (missing)". Atlas has no Duffel connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[fare check](/opt/hatch/connectors/duffel/references/fare-check.md)" became "fare check (missing)". Atlas has no Duffel connector, so the link to its guide's reference file is kept as text and marked missing (spec, "Copying rules").
- "[Custom Connectors and MCPs](/opt/muse/skills/custom-connector-setup/SKILL.md)" became "the `custom-connector-setup` skill". A link to another imported skill is rewritten to its Atlas name (spec, "Copying rules").
- "use a matching user goal" became "use a matching Open item". A Muse user goal is an Atlas Open item, a goal or plan the user has going on (mapping table: user_goal.* → open_items).
- "`user_goal.create_entry` for a user goal" became "`UpdateOpenItems` for an Open item". A Muse user goal is an Atlas Open item, whose evidence open_items records (mapping table: user_goal.* → open_items).
- "For a user goal," became "For an Open item,". A Muse user goal is an Atlas Open item (mapping table: user_goal.* → open_items).
- "Tracking owner" became "routine owner". A Muse Tracking item is an Atlas routine, made with routine_schedule (mapping table: tracking.create → routine_schedule).
- "`~/workspace/goals/<goal-slug>/hidden_files/travel/flight.json`" became "the routine's own memory (`UpdateRoutineProgress`)". Muse keeps a goal's job state in a hidden workspace file; an Atlas routine keeps its state across runs with UpdateRoutineProgress (mapping table: hidden_files/ → UpdateRoutineProgress).

## Can't-do lines added

Nothing was added.
- Atlas can't do this step yet: a flight-status feed

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured `description` from the skill's `skill.yaml`; Muse's `title`, `category`, `include_in_prompt` and `availability` are dropped. It was rewritten later; Replaced gives it as it is now.
- "A run tells the user with `PublishResultCard`; an unchanged check sets `UpdateRoutineProgress` quiet and finishes without a card." — A routine run tells the user only through PublishResultCard, and UpdateRoutineProgress's quiet finishes an unchanged run without a card (atlas/tools/routine_progress.py).

## Replaced

- "including a trip already in memory," → "When the user asks whether their flight is on time, delayed or cancelled, which gate or terminal it uses, 'when's my flight?', or wants updates on a flight they booked, read this before you answer, even when you remember the time. Finding or booking a flight is flight-booking." — A trip lives in Atlas's Open items, not only memory (atlas/harness/prompt_text.py), so the description said "including a trip already in Open items or memory,". It was rewritten again later: the last Replaced section gives the line in between.
- "from the request, memory or an authorized confirmation." → "from the request, Open items, memory or an authorized confirmation." — A trip lives in Atlas's Open items, not only memory.
- "or a remembered time, since memory identifies the trip but" → "or a remembered time, since an Open item or memory identifies the trip but" — A trip lives in Atlas's Open items, not only memory.
- "- List the owner's jobs with `routine_list` and reuse an equivalent goal-owned job instead of adding another. Each job has the owner `goal:<goal-slug>`." → "- List routines with `UpdateRoutine` with action "get" and reuse an equivalent one instead of adding another. A routine that serves the trip's Open item names it with `open_item_id`, so closing the item stops it." — Atlas routines have no owner field; a routine that serves an Open item names it with open_item_id, and closing the item stops it (atlas/tools/routines.py).
- "- The status job, `flight-status-<goal-slug>`, reads the next active leg from FlightAware on the cadence in the FlightAware (missing) connector docs." → "- The status routine reads the next active leg from the airline's flight-status page or FlightAware's public flight page (`WebFetch`, or a computerUse Subagent when the page needs a browser), checking more often as departure nears." — Atlas has no FlightAware connector (can't-do line: a flight-status feed), so the status job had no source; Atlas reads the airline's or FlightAware's public status page.
- "- Write each job's body so it stands alone, because the cron worker sees neither this skill nor the conversation. Include the owner, the state file path, the exact legs and booked baseline, the exact commands each run needs, the comparison and alert rules from the connector docs, the deduplication rule, failure handling, cadence changes and stop conditions." → "- Write the routine's instruction so it stands alone: the exact legs and booked baseline, the comparison and alert rules, deduplication, failure handling and stop conditions. Load `writing-routines` before choosing the trigger and connected accounts." — Atlas's routine takes an instruction and requirements (accounts and sources); there is no state file or command list (routine_schedule, routine_propose).
- "- Record the ids of the jobs that exist in the state file and read" → "- Record the ids of the jobs that exist in `UpdateRoutineProgress` and read" — Atlas keeps a routine's state with UpdateRoutineProgress.
- "persist its stable fingerprint in the state file and add" → "persist its stable fingerprint in `UpdateRoutineProgress` and add" — Atlas keeps a routine's state with UpdateRoutineProgress.
- "- When a cancellation is confirmed and no replacement exists, stop all of the trip's monitoring jobs. - After the final leg lands, complete a routine owner with `routine_check`, which retires its goal-owned jobs. For an Open item, remove the trip's monitoring jobs with `routine_manage` and leave the goal itself to the user." → "- When a cancellation is confirmed with no replacement, or the final leg lands, end the routine with `UpdateRoutine` with action "delete"; for an Open item, close it with `UpdateOpenItems`, which stops the routines that name it." — routine_manage acts only on the user's request and its delete waits on a card; a run ends itself with routine_check complete, and resolving an Open item stops the routines that name it (atlas/tools/routines.py; atlas/harness/prompt_text.py).
- "- Use `GetDynamicTools` to find other connectors and `Skill` to find related skills." → "- Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills." — GetDynamicTools finds tools in this run; SearchAppActions finds connected apps' operations and AskToConnect the apps the user could connect.
- "- If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "- If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — Atlas can't set up or build a connector from the chat; the user connects an app through its Connect card or adds a hosted MCP server on the Connectors page (skills/using-custom-mcp).


## Routine tools after rebase

Use the single `UpdateRoutine` tool from main, with create, get or delete as the action, and load
`writing-routines`. The removed routine tools and duplicate skill no longer ship.

## Replaced

- "Check a flight's live status, including a trip already in Open items or memory, and monitor a booked trip for schedule, gate, cancellation and fare changes worth acting on." → "When the user asks whether their flight is on time, delayed or cancelled, which gate or terminal it uses, 'when's my flight?', or wants updates on a flight they booked, read this before you answer, even when you remember the time. Finding or booking a flight is flight-booking." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's `browser.browse` was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
