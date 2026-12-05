# Toolsets and the catalog

Namespaces, GetDynamicTools and CallDynamicTool, the tools sent with every request, the word search, the capability line, run kinds and which toolset offers which tool. Moved from `atlas/tools/AGENTS.md`.

- Every tool is registered in a namespace (`register(..., namespace=)`, typed
  `registry.Namespace`, read back with `registry.namespace_of`): `atlas` for Atlas's own, one per
  app (`google`, `microsoft`, `slack`, `notion`, `linear`, `figma`, `github`, `instantly`,
  `finance`, `calendar`, `mac`, `email`, `apps`, `cloud-computer`), `research` and `atlas-data`.
  A connected MCP connector is a namespace of its own, by its connection id; its tools are its
  turned-on contracts and run through `RunAppAction` (`discovery.named_call`, which puts
  `mcpDetails.description` on the card as its heading). `discovery_tools` hands
  `custom_mcp.listed` to `discovery.list_connectors_with`, so the registry's side never imports
  the connections.

- `GetDynamicTools`: no arguments lists the catalog by namespace; a
  `namespace` returns its tools' full schemas (with each tool's usage guides and availability,
  and the working rules once for the browser and computer tools); `namespace` and `toolName`
  return one tool; `pattern` (a regular expression, at most 256 characters, case-insensitive,
  `regex` with a time limit) searches tool and namespace names, within `namespace` when given.
  Catalog and pattern results cut a description to 200 characters with "... [truncated]".
  Every result carries `namespaceStatus` for the run's connectors: `ready`, `needsAuth` (the
  connection needs reconnecting; no tools are listed) or `error` (its server is no longer one
  Atlas may reach). `CallDynamicTool` takes `namespace`, `toolName`, `arguments`,
  `write_to_file` (the result saved whole under `saved/`, `saved.saved_file`, returning its path,
  size and line count) and `mcpDetails`. The old bridges are old tool names: `tool_search`'s `query`
  still runs the word search below, `tool_describe`'s `name` looks one tool up, and
  `tool_call`'s `name` and `arguments` still name a tool.

- Defined tools (sent in full with every request) are `discovery.defined(toolset)`. A chat sends
  its 21 always-sent tools, the web tools and the news tools, at most 28 in all, and nothing
  else (`discovery.CHAT_ALWAYS_SENT` with the two dynamic tools: SendToUser, ReactToMessage,
  SetStatus, UpdateMemory, RecallMemory, UpdateRoutine, Shell, Read, Skill, Screenshot, Task,
  SearchRolodex, ReadRolodexFile, UpdateRolodex, UpdateOpenItems, SearchEmailThreads,
  ReadEmailThread, ListCalendarEvents, DraftExternalMessage, WebSearch, WebFetch;
  `.scratch/atlas-harness-v2/spec.md`, Tools; and `discovery.NEWS_TOOLS`, whose stories show as
  headline cards only when the chat calls them itself: SearchHackerNews and ListHackerNewsStories
  while Hacker News is switched on, SearchReddit and ListSubredditPosts while Reddit is connected
  when the chat is pinned (`registry.unserved_sent`; else they stay in the catalog), and ReadFeed; docs/adr/2026-11-07-a-chat-sends-its-news-tools.md); its prompt's `<dynamic_tool_catalog>` names the rest, with a line
  saying Atlas's own tools come first and a one-line hint under each tool that needs one
  (`catalog_hints.py`: what it is for and the mistake to avoid, never a rule its description
  lacks). The catalog lists an app's tools only while a stored connection or a Mac serves them
  (`connected_tools.tools_connected`, by each tool's `needs` and `connections.reach.does`,
  installed into the registry as tools register so the harness never reaches a connection), and a rebuilt chat gains any it wasn't pinned with. One that can't run here stays sent and
  answers with what to do instead (Screenshot and Shell without a cloud computer); the web tools
  are sent only while the server has its search key, as everywhere. Every other kind
  of run sends the shared
  `CORE` (memory, the to-do list, past conversations, skills, the Rolodex's `ReadRolodexIndex`,
  `SearchRolodex` and `ReadRolodexFile`,
  email search/read/draft, Subagents, file tools, web search/extract, PublishFile,
  `RequestTakeOver`) plus its own additions: Compose's, proactive runs' (wake-ups and Open item
  checks) and briefs' question tool; `UpdateOpenItems` in Compose, so what the user mentions they
  have going on is kept; a
  routine's `UpdateRoutine`, `UpdateRoutineProgress`, `PublishResultCard`; a
  proactive run's `UpdateOpenItems`, `UpdateRoutineProgress`, `PublishResultCard`; a
  round's `UpdateOpenItems`, `UpdateStandingChecks`, `WriteRoundNote` and `StartWakeUp`; a card discussion's `AskUserQuestion`, `UpdateOpenItems`, `PublishResultCard` (a brief's card's discussion adds
  `UpdateBriefNotes`, `UpdateSkill`); a brief's `SetBriefCategory`; a Rolodex reading's whole toolset
  (`.scratch/instructions-rewrite/design/part1.json`, `tools.pinned`). Everything
  else in the toolset stays discoverable behind `GetDynamicTools` and `CallDynamicTool`, and a
  narrowed run
  (`narrow_tools`) keeps whichever of its defined tools remain allowed. The two ask tools' names
  live once, in `toolsets.ASK_USER_QUESTION` and `toolsets.BROWSER_ASK_USER`.

- `GetDynamicTools`'s word search (`query`, `tool_search`'s argument) scores a query's words
  against a tool's name and its task words
  (`discovery_tools._TASK_WORDS`: what people say for its work, "availability", "deck",
  "won"), five each, and its description and parameters, one each, all in simple word forms
  (`word_ranking`, which `Skill`'s search shares: schedule, scheduling, scheduled; a
  PascalCase name counts as its words, `ListRolodexHistory` as list, rolodex, history; an exact
  name first). A tool hard to find from a request gets task
  words there; `tests/tools/test_tool_search.py` holds the requests that must find their tool in
  the top three. Linear listing/search and project/comment readers have their own read-task
  hints alongside write tools; ranking grants no account access or execution authority.
  Each look logs `GetDynamicTools {json}` (trigger, its arguments, names found) and each
  validated `CallDynamicTool` logs `CallDynamicTool {json}` (trigger, target), so which tools to
  define is decided from use.

- `GetDynamicTools` returns a browser or computer tool with `working_rules`
  (`cloud_computer.WORKING_RULES`: observe first, numbered elements before pixels, observe again
  after a change, verify the outcome, where downloads land); `LocatePageTarget`'s description
  states them too, and `RequestTakeOver`'s says how sign-ins are handed over.

- The capability line (`capabilities.capability_line(tool_names, context=None)`, the harness's
  `registry.capability_line`) says what a run can do, "Available now: email (Gmail) · web
  research · cloud browser. Not connected: Notion", from the groups in `capabilities._GROUPS`.
  Without a context it is the prompt's snapshot: kinds of work from the tools alone, those that
  need a connection or a Mac under "When connected". With the run's `ToolContext` (the per-call
  task note) its tools must be configured, the cloud kinds need the run's cloud computer, and the
  rest are named from live state through the same reach check `GetDynamicTools`'s availability
  makes (`discovery_tools._served`, handed over with `capabilities.serve_with`, since the harness
  never imports the connections): a tool-backed app nothing serves under "Not connected" (email,
  calendar and CRM saying which of their apps this server can connect, "email (Google can be
  connected)", or "none can be connected yet"), one whose connections all need reconnecting
  under "Needs reconnecting". With `AskToConnect` in
  the run (a chat), it ends saying other apps on the Connectors page can be connected too, since
  the line names only apps with tools of their own. While the user has a Mac set up and none of
  their Macs is on the device line, it ends with `capabilities.MAC_OFFLINE`, naming the Mac: it
  is offline, so its files, notes, messages and apps can't be reached in this run, and Mac work
  waits until it's back. In work the user didn't ask
  for, while Files is on for a Mac on the line and none of its folders is open to Atlas, it ends
  with `capabilities.FILES_LOCKED`: the Mac's documents can't be read until the user allows them.

- **A run's kind decides its tools and its properties** (`store.run_kind`: `RunKind`, one row of
  `KINDS`, resolved from what its task stores by `kind_of`, read as `context.run.kind` and
  `Run.root_kind`; .scratch/run-kinds/spec.md). A row names the toolset its tasks store and what
  every run of it is: sealed, the user's own conversation or their chat itself, never asks,
  drives the screen, talks through SendToUser, brings cards, a Round, a Subagent's or a
  background run's and of which type. The offered toolsets (`offered_toolsets.OfferedToolsets`)
  leave out what the kind says (the screen's driving, what may wait on the user, saving a skill),
  `registry.kind_tools` pins a session's tools and `registry.subagent_tools` narrows a Subagent's
  from its parent's (`ToolFacts`). The prompt, dispatch's sealed refusal, the loop's delegation
  nudge, the Round's no-card rule and delegation read the kind, never a tool name or the prompt's
  text.

- A tool is eligible only when a toolset in `toolsets.py` names it (`chat`:
  `UpdateMemory`, `RecallMemory`, `SearchPastChats`, the Rolodex's page tools (`ROLODEX_PAGES`) and `LeaveRolodexNote`, and
  the connection tools: email, calendar, files, contacts,
  Slack, any product, the apps' pair (`SearchAppActions`, `RunAppAction`), Apple Notes,
  iMessage and the Mac's files, each always offered whether or not anything is connected; then `WebSearch` and
  `WebFetch`, offered when the key file holds a Tavily key or, with none, when Atlas browses in
  its own Chrome on the user's computer (`research._offered`); cloud tools only when the
  profile has a computer; file reads always. Chat adds `EditCrmRecord`, the prospect
  list tools, `CreateInstantlyCampaign` and `LaunchInstantlyCampaign`; Compose, proactive and child runs
  use the common toolset with Instantly's reads but not `SearchInstantlyMethods` or
  `RunInstantlyMethod`, and only `ReadProspectList` of the prospect list tools, so only chat changes
  lists, spends on them or changes Instantly. All four have the apps' pair; in Compose, and in
  a subagent a Compose press starts, its calls run only free reads.
  Only runs the user's own words started and a Rolodex reading change Rolodex pages: the page
  changes (`toolsets.ROLODEX_CHANGES`: `UpdateRolodex` and `ListRolodexHistory`) are in `chat`,
  `compose`, `discussion`, `brief_discussion` and `rolodex_reading` alone (`UpdateRolodex`
  forgets only in `chat`), and every other toolset that reads people has `LeaveRolodexNote`
  instead but `financial` and `coordinator`, which only read (`sign_in` and `tidy_up` read no
  pages) (`rolodex_notes.py`;
  `docs/adr/2026-10-30-only-the-users-own-runs-and-the-reading-write-rolodex-pages.md`;
  `tests/harness/test_rolodex_notes_from_outside_text.py` pins which).
  A routine's run uses `UpdateRoutine`: `chat` without what needs the user there
  (`toolsets.NEEDS_THE_USER_THERE`: `AskUserQuestion`, `AskToConnect`, `RequestTakeOver`),
  `ReadRoutineSource` and the page changes, with its run controls (`UpdateRoutineProgress`, `PublishResultCard`), the user's
  routines and the goals Atlas saved for them (`routine_automation`) alike, never narrowed to the
  tools or accounts a routine listed (docs/adr/2026-10-29-routine-runs-get-chats-tools.md); its
  sends, money and launches still wait on their cards, and public research has the same tools as
  a chat, public LinkedIn reads included. The user's
  discussion of a card (`execution.ask`) uses `discussion`: `proactive` without the run control
  `UpdateRoutineProgress`, with `UpdateRoutine` for an explicit request to change its routine, and
  `UpdateBriefNotes`; on a brief's card it uses `brief_discussion`, the same tools with `UpdateBriefNotes`,
  `UpdateSkill` defined, so a lasting change the user asks for there becomes a
  note on that brief. What it needs was settled when the
  routine was made (the writing-routines skill says so), so it goes on with its best guess or publishes a
  stuck result; it changes, reschedules, pauses or ends its own routine with `UpdateRoutine` (its id is
  in the routine block), and every routine it creates carries a goal and ends. Every run of
  Atlas's own has `UpdateRoutine` (a first discovery alone leaves it out). Only an Open item's check
  runs with `proactive` and may still ask (`proactive.scheduler.enqueue`). A wake-up of Atlas's own (`proactive.events.enqueue`) uses
  `wake_up`: `proactive` without the public LinkedIn reads, which outside chat run only on the
  targets a routine's instruction names (`research_authority`), so a wake-up is never offered a tool it
  is always refused. A Connection assessment of a newly connected account or Mac
  (`connection.ready`, `device.ready`) uses `connection_assessment`: `wake_up` without
  `toolsets.never_asks()` (every tool that may wait on the user, as it declares `waits_on`: asking,
  the sign-in hand-off, a recording's sign-in; and the Subagents', as it starts no helpers), read as
  the toolset is read, so it ends once it knows what
  needs the user; what blocks it stays an Open item for a later check (the wake-up
  surface's `WAKE_LEAVES` in place of `WAKE_ASKS`). A round (`api.rounds`) uses `round`: `wake_up` without the card and ask
  tools a round never has (`toolsets.ROUND_NEVER_HAS`: asking, the sign-in hand-off,
  `PublishResultCard`, `UpdateRoutineProgress`, and the money tools, `MONEY_TOOLS`, as no work of
  the round's reads a money app: `docs/adr/2026-11-18-the-round-never-reads-money-apps.md`), plus
  `WriteRoundNote`, which ends it with
  its note for the next round (`store/rounds.py`) and the apps it went over, each by a
  connection_id and product its first message listed (anything else is left out and named in
  the result's `warning`, the note kept), which keep the round's start as their last look
  (`store/last_looked.py`), and `StartWakeUp`. An item a round adds or revises keeps, like
  any item, what the work writing it runs with for its Next check
  (`open_items_control._keep_authority`), and a round adds no origin to the item's check
  routine, as a Wake-up adds none. `StartWakeUp`, offered to a round and the hourly tidy-up
  (`round_wake_ups.starter`; the settle and the one-time cleanup share the tidy-up's tools but are
  refused), starts the same Wake-up an app's change starts for an Open item that needs work now,
  or, from the tidy-up, to redo the item's card that is out of date, whose card then replaces it
  (`store/card_redos.py`); it answers started, waiting or refused with why
  (`api/round_wake_ups.py`, `docs/adr/2026-11-05-the-round-starts-wake-ups.md`); a round's `UpdateOpenItems` refuses a Next
  check of now (`open_items._START_A_WAKE_UP`) and keeps a later one. `routine_readiness` accepts only the tools `UpdateRoutine` offers.
  `AskToConnect` is chat's alone: anywhere else the same need is a stuck card with Connect.
  In a chat, `DraftExternalMessage` for an email or Slack message with no app connected for it
  puts up a Connect card itself through `AskToConnect`'s own path (`missing_app.py`) and ends
  the run: the card of the app the user's own words in the task named (its provider, tile or
  product for the work: "Outlook"), else of the one offered app that does the work. Where several
  offered apps do it (Google and Microsoft for mail) and the user named none, it makes no card
  and answers with them as `options`, for the model to ask which in one question widget;
  any call that made a Connect card waits on the user's
  answer (`task_endings.waits_on_the_user`) and is the step the card resumes
  (`connect_search.ASKS_THE_USER`;
  `docs/adr/2026-11-07-a-draft-through-a-missing-app-asks-with-its-connect-card.md`,
  `docs/adr/2026-11-07-a-draft-asks-which-app-when-several-fit.md`).
  A tool description mentions only tools offered by its toolset.
