# Atlas — repo structure and architecture

Status: draft for review · 2026-10-09

Current execution/review behaviour is controlled by
`docs/specs/2026-10-15-requested-work-autonomy.md`; the tree describes available modules rather
than granting every API mutation direct execution.

## 1. What Atlas is

Atlas is a proactive sales agent. It runs on a server and works in the background
(follows up, watches replies, nudges stale deals), and it lives on the user's computer
as a desktop app with two global hotkeys that work inside any other app:

- **Dictate** — hold the key, speak, release: the text is typed into whatever app is in front.
- **Compose** — press the chord in Gmail/Outlook/LinkedIn/anywhere, speak an instruction:
  Atlas reads the front window, works out which email/person it is, pulls the full thread
  and the user's context (CRM, past emails, how they write), and answers or drafts in the
  **capsule**. Tab types the draft into the app. The user still presses Send.
  (`.scratch/compose/spec.md`)

The user's request authorizes actions within scope; ask only for missing decisions or permission.

This repo is a clean rebuild of old Atlas (`docs/old-atlas.md`). Its structure is modeled on
Hermes Agent (`NousResearch/hermes-agent`, MIT). We reuse ideas and docs from both,
and copy Hermes code only with its notice (see `THIRD_PARTY_NOTICES.md`).

## 2. Decisions

| Area | Decision |
|---|---|
| Server engine | Python — agent harness, worker, API in one package `atlas/` |
| App | Desktop app: Electron + React (TypeScript), Mac **and** Windows from v1 |
| OS hooks | Small native helper per OS: Swift (Mac), C# (Windows), one shared command contract |
| Hotkeys | Dictate: **fn** (Mac) / **Right Ctrl** (Windows). Compose: **⌥Space** (Mac) / **Alt+Shift+Space** (Windows) |
| Compose context | Screenshot of the front window + app/title/URL → model identifies the email → full thread via Gmail/Outlook API |
| Deployment | Same as old Atlas: EC2 server mode, engine runs server-side, desktop is a thin client |
| Isolation | One profile = one person = one Linux user with a 0700 home |
| Storage | SQLite, one database per profile |
| Model | OpenAI, Responses API, one transport. Default model in `config/models.yaml` |
| Speech-to-text | Deepgram Nova-3 streaming behind a `SpeechToText` interface, audio through the server (docs/adr/2026-10-09-deepgram-speech-to-text-through-the-server.md) |
| Repo | Private |

Defaults I chose without asking (change any of them in review):
HubSpot as the first CRM; Gmail + Outlook both in v1 (Compose needs them);
screenshots are used for the run and not stored; helper speaks line-delimited JSON over stdio;
Python 3.12 + uv + ruff + pyright + pytest; Electron via electron-vite, Tailwind, shadcn/ui,
nanostores, TanStack Query.

## 3. System overview

```
 User's Mac / PC                                    EC2 (one box, many profiles)
┌───────────────────────────────┐          ┌───────────────────────────────────────────┐
│ Atlas desktop (Electron)      │  HTTPS + │ Caddy (TLS :443)                          │
│  main window: orb, approvals, │ WebSocket│   └─ atlas gateway  (token → profile)     │
│  settings, onboarding         │─────────▶│                                           │
│  capsule window (floating)    │          │ per profile  (Linux user atlas-<name>):   │
│  native helper (Swift / C#)   │          │   atlas serve   API · WebSocket · voice   │
│   hotkeys · window capture ·  │          │   atlas worker  scheduler · jobs · events │
│   type into apps              │          │   ~/.atlas/  atlas.db · config · creds    │
│  no keys, no prompts          │          └──────────────────────┬────────────────────┘
└───────────────────────────────┘                                 │
                                        OpenAI · Gmail · Outlook · HubSpot · …
```

Processes:

| Process | Where | Count | Job |
|---|---|---|---|
| `atlas gateway` | EC2 | 1 per server | The only public door. Checks the bearer token, proxies HTTP + WS to that profile's Unix socket (docs/adr/2026-10-09-profiles-listen-on-unix-sockets.md) |
| `atlas serve` | EC2 | 1 per profile | FastAPI: REST + WebSocket (JSON-RPC + events) + voice stream. Runs interactive agent runs (chat, Compose) and Atlas's own runs, the Rolodex's readings among them |
| `atlas worker` | EC2 | 1 per profile | Runs the profile's due jobs (`jobs` rows) one at a time, each on a lease (no built-in kind is left); the engine copies runs' Traces to Langfuse. Later monitors, inbound events → proactive agent runs → approval cards |
| Atlas desktop | User's machine | 1 | UI + supervises the native helper |
| `atlas-helper` | User's machine | 1 | Hotkeys, window capture, typing into other apps |

The agent harness is a **library**, not a process: `serve` and `worker` both create runs from it.

## 4. Repo tree

```
atlas/
├── AGENTS.md                    # hub for coding agents: what Atlas is, global rules, routing table
├── CLAUDE.md                    # one line: see AGENTS.md
├── README.md
├── GLOSSARY.md                  # the project's words (§11)
├── THIRD_PARTY_NOTICES.md       # Hermes MIT notice for anything copied
├── docs/
│   ├── adr/                     # one file per decision, named YYYY-MM-DD-slug.md (never numbered)
│   └── specs/                   # this file and later specs
├── config/
│   └── models.yaml              # model + STT choices (read by atlas/config.py at runtime)
├── pyproject.toml · uv.lock
│
├── atlas/                       # ── Python engine (runs on EC2, one per profile) ──
│   ├── AGENTS.md
│   ├── cli.py                   # atlas serve | worker | gateway | migrate | token set | rolodex accuracy | …
│   ├── config.py                # loads config/models.yaml, ~/.atlas/config.yaml (behaviour), secrets;
│   │                            #   writes only config.yaml's timezone: (a Device reports it)
│   ├── config_file.py           # a YAML settings file read as a mapping, kept parsed until the file changes
│   ├── config_supplies.py       # config.yaml's research rates and quotas, price list and Blitz share (re-exported by config.py)
│   ├── reading_settings.py      # the Rolodex's reading settings (config.yaml's rolodex:): the night's time, the first fill's and a day's spending limits
│   ├── side_model.py            # the model side calls outside any run reach (offer replies, page suggestions, write-up parts), at the rolodex effort
│   ├── strict_json.py           # the strict JSON side calls ask for and read back as data: one-line values, real dates, quotes checked
│   ├── time_zones.py            # a zone's current IANA name (Asia/Calcutta is Asia/Kolkata), from tzdata
│   ├── file_limits.py           # the supported-file readers' limits, outside config: the parser process starts for each file
│   ├── pictures.py              # pictures as the model takes them: any kind decoded (HEIC through pillow-heif), at most 2048 px, JPEG or PNG, as a Picture; a leaf
│   ├── file_kinds.py            # the endings of data, web page, code, notebook and email files, one table for message files, the reader and previews; a leaf
│   ├── forgotten_topics.py      # a forgotten line's topic: the "don't relearn" marker's label and which texts are on it; a leaf memory, the store and the engine share
│   ├── paths.py                 # every path: ATLAS_HOME, model choices, the server's sockets + registry
│   ├── sign_in_return.py        # a sign-in's return address (the server's public address), routing state, an admin link's form, and the page either shows (gateway + profile)
│   ├── client_description.py    # Esoteria's client description (client ID metadata document): what the gateway serves, the client id MCP sign-in names
│   ├── workspace.py             # a Slack or Notion workspace (id, name, address): who signed in where (integrations) + each connection (store)
│   ├── crm_account.py           # a CRM account (id, name, API address) and the user's own user there: who signed in where (integrations) + each connection (store)
│   ├── apps.py                  # the apps table: each more-apps CRM or prospecting app as data (shelf, route, how it connects, tile words, sheet, who-is-signed-in read); providers + connectors + tools + store names
│   ├── apps_entry.py            # what an entry of the apps table holds: shelf, route, how it connects, tile words, who-is-signed-in read, sheet (never, never words, free, changes, credits, launches, balance, caps)
│   ├── apps_crm.py              # the apps table's CRMs (Attio, Close, folk, Streak, Day.ai, Affinity, ActiveCampaign, Copper, Nutshell)
│   ├── apps_find_people.py      # the apps table's people and email finders, the shelf's whole list: those reached through their MCP servers (Hunter, Prospeo, RocketReach, Anymail Finder, Findymail, Lusha, LeadMagic, Dropcontact, Bouncer, SignalHire with a key), then apps_find_people_api's
│   ├── apps_find_people_api.py  # the apps table's finders and checkers reached through their own APIs (Tomba, Icypeas, FullEnrich, ZeroBounce)
│   ├── apps_research.py         # the apps table's research apps (TheirStack, Store Leads, Explorium, Coresignal)
│   ├── apps_outreach.py         # the apps table's outreach apps (Smartlead, its key in the query, its launches reading the campaign's status first)
│   ├── native_connectors.py     # each native connector (Google, Slack, HubSpot, Stripe…) as one entry of data: name, tile, how it connects, the key file's names for its client, finance switch, admin link; and the page's shelves in order; a leaf every layer reads
│   ├── connector_lines.py       # each connector's tile line by provider id (a native connector's entry, an app's `what`), for the Connectors page and ask_to_connect's search; a leaf over the two tables
│   │
│   ├── harness/                 # the agent loop on OpenAI — knows nothing about HTTP, jobs or UI
│   │   ├── AGENTS.md
│   │   ├── agent.py             # Agent.run(session_id, text, trigger, toolset) → Run (public face)
│   │   ├── approval_outcomes.py # what became of each decided card (id, target, provider accepted or confirmed done), as the [Cards decided since the user's last message: …] line words it
│   │   ├── assignment.py        # a Subagent's assignment: its job, where the task came from by origin, the parent's paid quote, its rules
│   │   ├── task_authority.py    # a task's authority, as the Task note reads it: origin, the user's directions, routine mandate, standing purpose, accepted quote, inherited scope, trigger
│   │   ├── loop.py              # the tool loop: call model → save reply → run its calls → take corrections → repeat → answer
│   │   ├── stopped_calls.py     # what a stop, a correction or a restart leaves of a run: the cut-short call's part kept, each call it kept from running answered
│   │   ├── tool_results.py      # a call's result as a run saves it for the model, bounded within one response's TURN_CHARS; its step done or uncertain
│   │   ├── tool_call.py         # one tool call as its own task, its waits on busy providers reported live
│   │   ├── control.py           # RunControl: stop a run, cut its model call short, hand it corrections
│   │   ├── prompt.py            # system prompt: stable → context → changing, per surface; versioned
│   │   ├── frozen_prompt.py     # a session's frozen prompt and pinned tools: made on its first run, built again for a new PROMPT_VERSION or model, narrowed once
│   │   ├── prompt_text.py       # the main instructions' words (how they write, sections, surfaces)
│   │   ├── sending_prompt.py    # their words on sends (draft card or send now) and Auto Review rules
│   │   ├── rolodex_index.py     # the Rolodex's index.md as a prompt block: the most recently in touch first, everyone else by company; pages added mid-chat
│   │   ├── rep_time.py          # the user's time: session start date, [Now: …] on each message
│   │   ├── titles.py            # session titles: derived at once, then the model's in the background
│   │   ├── memory_upkeep.py     # hourly: learn from what the user said since the last look
│   │   ├── memory_handovers.py  # the upkeep's hand-overs: the user's own mail in, notes out
│   │   ├── background.py        # the side calls an Agent runs beside its runs, cancelled on close
│   │   ├── messages.py          # shape rules before every send (one result per tool call)
│   │   ├── openai_transport.py  # Responses API: history → input items, streaming, reasoning headroom, usage
│   │   ├── pricing.py           # list price per model (incl. the long-context step) → each call's cost
│   │   ├── budget.py            # model calls with tools, then one closing call without: checkpoint, Check-in or limit
│   │   ├── checkpoint_call.py   # which closing call it is, and its bounded, fenced retries
│   │   ├── loop_guards.py       # Hermes's loop guardrails: notes on repeats, refusals past the limits
│   │   ├── compression.py       # past 250K input tokens: summarize all but the recent tail, in place
│   │   ├── compression_text.py  # the summarizer's instructions and the summary's frame
│   │   ├── skill_loads.py       # the skills a conversation loaded (successful skill_view results), for the summary and the Task note
│   │   └── events.py            # RunEvent stream (message.delta, tool.start, …) for whoever listens
│   │
│   ├── memory/                  # USER.md · MEMORY.md — a leaf: reads only paths
│   │   ├── context.py           # memory changed since the frozen prompt, for the Task note
│   │   ├── store.py             # the one memory writer: capped lines in their sections, locked atomic writes, the prompt blocks
│   │   ├── archive.py           # Archived memory: lines moved out to make room, never in the prompt, still searched
│   │   ├── forget.py            # Forget: a line's words and topic out of every memory store, the log keeping only that something was forgotten
│   │   ├── your_voice.py        # YOUR_VOICE.md: how the user writes, read by the your_voice tool
│   │   └── threats.py           # injection / exfiltration patterns every entry is scanned for
│   │
│   ├── your_voice/              # Your voice: from sent mail and edits to drafts (one side call)
│   │   └── learn.py             # YourVoice: on new mail, then when 30 days old, on the app's loop
│   │
│   ├── tools/                   # what the model can call
│   │   ├── AGENTS.md
│   │   ├── registry.py          # definitions; dispatch → JSON string; re-exports declarations
│   │   ├── declarations.py      # register(name, schema, handler, check_fn, ...): each tool's Declaration and the lookups of it
│   │   ├── tool_effects.py      # which tools change something and how a change waits for the user: WRITES, MIXED, card tools, review_asked
│   │   ├── tool_outcome.py      # tool result type, re-exported by the registry
│   │   ├── instruction_parts.py # what tools give the main instructions and the Task note: the Skills section, the capability line, Atlas mailboxes offered, the skill context (the registry re-exports them)
│   │   ├── action_words.py      # words tool descriptions share: what reaches people, what uses credits
│   │   ├── acts.py              # which calls act for the user (ACTS); a Notepad write never does
│   │   ├── toolsets.py          # chat · compose · proactive · research · rolodex_reading — which tools each run sees; SEALED_TOOLSETS
│   │   ├── offered_toolsets.py  # a toolset as a run is offered it: less the screen's drivers, and for the runs that never ask, what may wait on the user
│   │   ├── research_and_lookups.py  # the source each public research tool reads, and Atlas's own paid lookups, by name
│   │   ├── ask_user.py           # ask_user: Compose's questions back to the user; ends the run
│   │   ├── email.py             # SearchEmailThreads, ReadEmailThread, across every connection
│   │   ├── email_send.py        # SendEmail (an email.send card that goes now), SaveEmailDraft (one of Atlas's own per thread); never to someone left out of every draft
│   │   ├── external_messages.py # DraftExternalMessage: the draft card for an email, Slack message or text (platform), in its direct send's fields
│   │   ├── calendar.py          # ListCalendarEvents, FindFreeTime, EditCalendarEvent (a card when anyone is told)
│   │   ├── files.py             # SearchConnectedFiles, ReadConnectedFile: Drive, OneDrive and SharePoint (ReadConnectedFile: Slack files too); connected_file_save: any file in the file shape into a drive
│   │   ├── contacts.py          # FindContacts
│   │   ├── slack.py             # SearchSlack, FindSlackPeopleAndChannels: every connected workspace, reading only
│   │   ├── slack_read.py        # ReadSlackConversation: one conversation, a page a call, in the workspace it is in
│   │   ├── slack_read_by_the_run.py   # the Slack messages a run read, from its ReadSlackConversation and SearchSlack results: what memory_you_said checks a Slack message against
│   │   ├── slack_send.py        # SendSlackMessage: a message to a channel, thread, DM or group DM, with any files in the file shape (a slack.send card)
│   │   ├── slack_results.py     # what the Slack tools share: where a message link or a conversation is, threads, text cut to fit, an answer or why not
│   │   ├── any_product.py       # SearchGoogleMethods/call, SearchMicrosoftMethods/call (changes as cards)
│   │   ├── instantly.py         # ListInstantlyCampaigns (numbers, one campaign's sequence), ListInstantlyReplies: reads only
│   │   ├── instantly_api.py     # SearchInstantlyMethods/call: Instantly's catalogue, reads at once, changes as instantly_changes allows
│   │   ├── apps_api.py          # SearchAppActions/call: shared app discovery, permitted reads, scoped research/preparation credits; sending/protected/unknown changes retain review or refusal, Compose only reads
│   │   ├── app_connections.py   # which of the user's connections an app call reaches, and the account and action a RunAppAction call is
│   │   ├── app_rules.py         # what an app action does, by its app's sheet and its name's words (never, free read, free change, credits, launch, change); a spend's estimate, a launch's campaign and people
│   │   ├── app_cards.py         # an app action's card: a cost card (credits.spend, work app.action) or a launch card (app.launch), proposed and answered at once
│   │   ├── instantly_changes.py # which Instantly changes run at once (editing, pausing, adding leads to Atlas's own paused campaigns) and which are cards (launching, adding to one sending)
│   │   ├── instantly_draft.py   # CreateInstantlyCampaign: a prospect list into a new paused "Atlas: …" campaign (chat only)
│   │   ├── instantly_launch.py  # LaunchInstantlyCampaign: proposes an instantly.send card launching an Atlas campaign (chat only)
│   │   ├── apple_notes.py       # MacReadNotes/read/create/append: Apple Notes on the user's Mac; supported requested edits execute within scope
│   │   ├── imessage.py          # SearchIMessages/read, SendIMessage (an imessage.send card, its words and files in the file shape): Messages on the user's Mac
│   │   ├── mac_files.py         # SearchComputerFiles, ListComputerFolder, and Read with a machineId: files anywhere on the user's Mac
│   │   ├── machines.py          # ListMachines: the user's computers and their machineIds
│   │   ├── mac_file_bytes.py    # a Mac file's bytes a chunk at a time (files.read), checked against its fingerprint
│   │   ├── file_words.py        # a file's words for the reading tools: a PDF's pages asked for, scanned pages read by a look, 20 a read
│   │   ├── mac_file_changes.py  # OpenMacFile/change, CopyFromCloudComputer, CopyToCloudComputer: chat only, one Mac, the Trash as undo
│   │   ├── file_shape.py        # a file a tool's arguments name in the file shape: who asks for it (as file sources pin it), and its bytes for private work
│   │   ├── cloud_computer_copies.py # copy_to_cloud_computer: any file into the task's work folder; the upload mac_file_to_cloud_computer shares
│   │   ├── on_the_mac.py        # asking the user's Mac from a run, its refusals in words for the model
│   │   ├── prospects.py         # FindApolloProspects (Apollo, free), ReadProspectList, EditProspectList (by rule, research answer too): prospect lists
│   │   ├── prospects_enrich.py  # FindApolloEmails: a list's work emails from Apollo, on a credits.spend card
│   │   ├── prospects_research.py   # RunClayResearch: each company on a list researched in Clay, on a credits.spend card
│   │   ├── cloud_computer.py    # the browser tools on the user's cloud computer
│   │   ├── shell.py             # Shell and AwaitShell: commands on the cloud computer, or with a machineId on the user's Mac
│   │   ├── connected.py · arguments.py   # which connection a tool uses; reading the model's arguments
│   │   ├── rolodex_page_reads.py # ReadRolodexIndex, SearchRolodex, ReadRolodexFile, ListRolodexLinks, FindRolodexRoutes, ListRolodexHistory: the Rolodex's read tools
│   │   ├── rolodex_pages.py     # UpdateRolodex (write, edit, undo, forget, log): the only way a run changes the Rolodex's folder; users_word checked against the session; a delete waits on its card
│   │   ├── rolodex_uploads.py   # ReadRolodexUpload: a CSV or LinkedIn file the user handed in, read a part at a time by a reading
│   │   ├── mac_documents.py     # mac_documents_changed: the documents changed in a span in the folders Atlas reads on its own (the Rolodex's readings)
│   │   ├── crm_change.py        # EditCrmRecord (chat and proactive runs): a change to a deal or person in the user's CRM (stage, amount, close date, next step; title, phone, company; a note), a scoped internal crm.change receipt; a teammate's record, unsupported field or unknown pipeline stage refused before execution
│   │   ├── requested_work.py    # known requested reversible edits through durable hidden receipts; explicit review/protected effects keep their cards
│   │   ├── memory.py            # memory: add/replace/remove on USER.md, MEMORY.md (through atlas.memory)
│   │   ├── memory_you_said.py   # the reading's: a fact the user wrote in their own email or Slack, to memory
│   │   ├── your_voice.py        # your_voice: how the user writes, read fresh on each call
│   │   ├── discovery.py         # bounded search, exact describe and concrete dispatch bridge
│   │   ├── discovery_tools.py   # discovery handlers and current connection availability hints
│   │   ├── session_search.py    # session_search: find, read, scroll or browse earlier sessions (no LLM)
│   │   ├── research.py          # web_search, web_extract: the web through Tavily (pages read on its machines)
│   │   ├── saved.py             # kept / answered / saved_whole: a long result's start and end, the whole saved in saved/
│   │   ├── file_tools.py        # Read, search_files, write_file, patch: saved/ (server, read only), notepad/ (server), the cloud computer's home folder (~/…, relative paths in the task folder)
│   │   ├── notepad_files.py     # the file tools on the session's Notepad: pages read, searched, written and patched on the server
│   │   ├── folders.py           # which of Atlas's folders a file tool's path names
│   │   ├── cloud_computer_asks.py   # asking the run's cloud computer, ended by Stop (browser, Shell and file tools)
│   │   ├── untrusted.py         # the label on others' words; addresses carrying a key refused
│   │   └── wording.py           # a count in words
│   │
│   ├── connections/             # a connected account in use, whatever its provider
│   │   ├── reach.py             # Reach: one connection with its provider's clients, fresh tokens, patience
│   │   ├── clients.py           # what a provider's clients do for each kind of work (mail, calendar, …); a CRM account's address
│   │   ├── apps.py              # an apps-table app's clients: its own kind of work ("apps"), its actions and running one
│   │   ├── app_actions.py       # an app's actions as one connection reaches them, kept an hour per connection
│   │   ├── google.py · microsoft.py · slack.py · hubspot.py · salesforce.py · pipedrive.py · apollo.py · instantly.py · clay.py   # each provider's clients (Slack, Apollo, Instantly, Clay: only their own kind; HubSpot, Salesforce and Pipedrive: only reading their CRM and changing a record within the user's requested scope, within their limits)
│   │   ├── slack_searches.py    # Slack's search in one workspace, made readable
│   │   ├── slack_finds.py       # people and channels in one workspace, by name, email or id
│   │   ├── slack_conversations.py   # one channel, DM or thread in one workspace, a page at a time
│   │   ├── slack_directory.py   # names for Slack's codes, looked up once per call and kept no longer
│   │   ├── slack_files.py       # a file posted in Slack (found by id or link, in the workspace named or the first that has it) and its words; which workspace a call means
│   │   ├── slack_sends.py       # a slack.send card's payload and warnings, the user's edit, posting it
│   │   ├── slack_shares.py      # the files a slack.send card shares: fetched through file sources after Approve (digest-checked), uploaded and shared as one message
│   │   ├── apollo_people.py     # Apollo's people search: Atlas's filters in Apollo's words, page by page
│   │   ├── apollo_emails.py     # Apollo's bulk match, ten people a call (spends credits), and the credits left
│   │   ├── clay_research.py     # a list's rows by company, Clay's balance, a run of up to 100 companies started, its results read
│   │   ├── instantly_reads.py   # Instantly's campaigns with their numbers, one campaign, replies as plain text
│   │   ├── instantly_drafts.py  # Instantly's sending accounts, a new campaign in its shape, leads added 1,000 a call
│   │   ├── instantly_leads.py   # a campaign's leads, and which of some leads the user left out
│   │   ├── mail_reading.py      # a mailbox's headers: the user's addresses, the changed-since marker, pages of headers, what changed since it, one message (first discovery, campaign checks and replies, Outlook's current reads)
│   │   ├── crm_reading.py       # a CRM's objects in order, a page of an object's records changed in a window, records by id (a record's current evidence)
│   │   ├── crm_changes.py       # a record in the user's CRM as it stands now, a change checked into a crm.change card's payload (and the user's edits), written once within request scope or after a legacy decision, a note added, read back
│   │   ├── calendar_reading.py  # a calendar a month at a time and what changed since a marker, left from the old Rolodex's reading: nothing outside connections/ calls it
│   │   ├── file_sources.py      # the file shape every tool names a file in, and its words for the model; pin (name, size, media type, digest now, for a card), total_over (files over a card's most), fetch and fetch_all (the bytes after Approve, digest-checked) for message, published, cloud computer, Drive/OneDrive, email and Slack files
│   │   └── mail.py · calendar.py · files.py · contacts.py   # each everyday operation, whatever the provider
│   │
│   ├── devices/                 # the user's computers on the device line, and asking one (ADR 2026-10-10)
│   │   └── devices.py           # Devices: which are on the line, the one used last first, waits, Stop
│   │
│   ├── integrations/            # one small client per external service; no agent logic
│   │   ├── oauth.py             # standard OAuth (Google, Microsoft): consent URL (PKCE), exchange, refresh
│   │   ├── tokens.py            # each connection's secret, its tokens or its key, in ~/.atlas/credentials (0600), and the file lock one process holds to refresh them
│   │   ├── keys.py              # connecting with a key: whose account it is, Atlas's guesses, refused in words
│   │   ├── access.py            # a fresh access token per connection, refreshed once under a lock (across serve and worker too), each provider its way
│   │   ├── errors.py            # a provider's refusal as a few plain kinds, with words for the user and its own words; a 5xx may have done it
│   │   ├── url_parts.py         # an id made safe to put in a URL path
│   │   ├── providers.py         # every provider, one entry each (its sign-in, or its key test); those set up, by name
│   │   ├── slack.py             # Slack's sign-in (user scopes, no PKCE), rotating refresh, who signed in where, revoke, Web API calls (error codes → plain kinds)
│   │   ├── slack_web.py         # search.messages, users.*, conversations.* (DMs listed, never opened) read into plain types; message links
│   │   ├── slack_post.py        # chat.postMessage, chat.getPermalink, a DM or group DM opened to post in (for requested execution or a legacy card decision)
│   │   ├── slack_files.py       # files.info, and downloads from files.slack.com only
│   │   ├── slack_uploads.py     # files shared in a message: upload address, the bytes (files.slack.com only), completion
│   │   ├── slack_text.py        # Slack's markup and ts made readable (names, links, times), and the user's words made markup again
│   │   ├── cloud_computer.py    # the user's cloud computer's service, with the machine's key
│   │   ├── machine_broker.py    # the server's machine broker, asked to wake the cloud computer
│   │   ├── mcp.py               # a small MCP client over Streamable HTTP, a sign-in's token or a key as the bearer: one tool call, or the server's tool list (every page, annotations never read), in its own session (JSON or an event stream)
│   │   ├── mcp_sign_in.py       # signing in the MCP way: metadata, the profile's own registration (kept in credentials/), PKCE, refresh, revoke
│   │   ├── mcp_apps.py          # an apps-table app through its MCP server, from its entry alone: sign-in, who signed in by the read it names, its actions, running one
│   │   ├── app_actions.py       # an app action: one shape whether a tool on an MCP server or a catalogue's method; the vendor's words cut short
│   │   ├── api_apps.py          # an apps-table app through its own API, from its entry and committed catalogue: its actions, a call carrying the user's token or key as the entry says
│   │   ├── api_keys.py          # an apps-table app connected with a key, to its API (Nutshell, Icypeas, FullEnrich, ZeroBounce, Coresignal, Smartlead) or as the bearer on its MCP server (SignalHire): the key tested by the free read its entry names, refused in the app's words
│   │   ├── apollo.py            # Apollo through its MCP server: Atlas's allow-list of its tools, calling one, who signed in
│   │   ├── instantly.py         # Instantly's API v2 with the user's key: the key's test, its workspace, CRM-recorder webhooks, a request within its limits
│   │   ├── clay.py              # Clay's public API with the user's key: the key's test (GET /me), the research function checked without running it, a request (401, or 403 on /me: reconnect)
│   │   ├── tavily.py            # Tavily's search and extract, answers reused for 20 minutes
│   │   ├── deepgram.py          # Deepgram's batch Listen: a meeting's stereo audio, or a recording the user sent heard as one channel (its turns, "Speaker 1", "Speaker 2")
│   │   ├── cloud_computer_file_transport.py  # authorized file byte requests and dispatch guards
│   │   ├── cloud_computer_files.py  # the cloud computer's /files/*: lines, search, write, patch, typed
│   │   ├── google.py            # Google's scopes (every product), the signed-in account, revoke
│   │   ├── gmail.py             # search, threads as text, attachments, send, drafts; for reading: messages by time, headers only, send-as, history id
│   │   ├── google_calendar.py   # events, free/busy, create / update / cancel / respond
│   │   ├── google_calendar_reading.py   # for reading: the primary calendar's meetings by window, each occurrence on its own; a sync token; what changed since one
│   │   ├── google_drive.py      # Drive search, download, export; Sheets values
│   │   ├── google_people.py     # contacts, people emailed, directory
│   │   ├── file_text.py         # Common bounded reader: Office Markdown, PDF pages (scanned ones named and rendered), Excel rows, notebooks, email files, kinds by ending
│   │   ├── file_parse.py        # Disposable local parsing process, with format/package limits
│   │   ├── page_render.py       # Disposable process rendering one PDF page as a JPEG with poppler (a scanned page, for a look)
│   │   ├── notebook_text.py · email_file_text.py   # a notebook's cells; an .eml or .msg file's header, words and attachments' names, and one attached file taken out whole (in file_parse's process)
│   │   ├── mime.py              # an email as bytes to send
│   │   ├── api_catalogue.py     # a catalogue's methods: search, a call's URL
│   │   ├── google_catalogue.py · microsoft_catalogue.py · instantly_catalogue.py   # catalogues/*.json, reads, refusals
│   │   ├── instantly_zones.py   # the timezones Instantly's schedules take, and the one keeping the user's clock
│   │   ├── outlook_zones.py     # the timezones Graph takes for an event's times, and the one keeping the user's clock
│   │   ├── zone_lists.py        # a provider's list of timezones: the one on it keeping the user's clock
│   │   ├── provider_catalogues.py   # each provider's catalogue and API hosts, one entry each
│   │   ├── api_call.py          # any catalogue method, called on its provider's hosts
│   │   ├── microsoft.py         # Microsoft's scopes (every product), the account, IT admin approval
│   │   ├── outlook.py           # Outlook mail over Graph: search, conversations, attachments, send
│   │   ├── outlook_reading.py   # for reading: Inbox and Sent Items by time, headers only, a delta link per folder, one message, the account's aliases
│   │   ├── mail_types.py        # email from any provider: search fields, threads, an email to send
│   │   ├── mail_text.py         # an HTML email as plain text
│   │   ├── outlook_calendar.py  # Outlook calendar over Graph: events, getSchedule, changes
│   │   ├── outlook_calendar_reading.py  # for reading: the calendar view of a window, a calendar view delta link, what changed since one
│   │   ├── graph_pages.py       # Graph's pages as both Outlook readers ask them: a path or Graph's own next or delta link, immutable ids, whether a delta link is lost
│   │   ├── onedrive.py          # OneDrive and SharePoint: Microsoft Search, downloads
│   │   ├── outlook_people.py    # Microsoft's people for the user
│   │   ├── calendar_types.py · file_types.py · contact_types.py   # shared by both providers
│   │   ├── limits.py            # a provider's published request limits, and how long the next request waits to keep within them
│   │   ├── crm_types.py         # a CRM's records as every CRM's client answers them (people, companies, deals, activity), the records read in (ReadIn), a person or deal as a change reads it (CrmEditable); where a CRM's stage sits on Atlas's ladder
│   │   ├── crm_lists.py         # one object read from several lists of ids in turn, a first read cut off resuming from where every list has got
│   │   ├── hubspot.py           # HubSpot's sign-in (no PKCE, /oauth/v3/token), the user's owner id, revoke; CRM search in windows past its 10,000-result cap (narrowed by owner or by associated records), associations, batch reads, deal stages; a record updated, a record made, an owner named; its limits
│   │   ├── hubspot_records.py   # HubSpot's objects in order, the properties asked, their associations, the searches for notes on the records read in, each record in the shared CRM shapes (a won deal a client, an open one a prospect)
│   │   ├── hubspot_changes.py   # what Atlas may change on a HubSpot deal or contact, and how (its properties, a stage by id in the deal's pipeline, a note with its association)
│   │   ├── salesforce.py        # Salesforce's sign-in (PKCE at login.salesforce.com, no expiry given), the user's user and the CRM account's address (userinfo), an account without API access refused, revoke; SOQL query/queryAll with nextRecordsUrl, SOSL search, a Lightning note's body (VersionData); a record updated, a record made (refusals in Salesforce's words); the pace Atlas keeps
│   │   ├── salesforce_records.py   # Salesforce's objects in order (Account, Contact, Lead, Opportunity, Event, Task, Note, ContentNote, EmailMessage), the SOQL each is read by (notes only on the records read in, paged by stamp and id), each record in the shared CRM shapes (an Event never held, an email logged as a task not read, a Lightning note in full)
│   │   ├── salesforce_changes.py   # what Atlas may change on an opportunity, contact or lead, and how (its fields, a stage by API name among the CRM account's active stages, a Note)
│   │   ├── pipedrive.py         # Pipedrive's sign-in (no PKCE, HTTP Basic, the company's api_domain), the user's user, revoke; v2 lists by update time and owner (archived deals' apart), v1 notes by start and updated_since; deal stages; v2 persons and organizations search, an organization's persons; a deal or person updated, a v1 note made, a user named; its limits
│   │   ├── pipedrive_records.py # Pipedrive's objects in order (the user's own activities; notes whoever's), each record in the shared CRM shapes (a won deal a client, an open one a prospect)
│   │   └── pipedrive_changes.py # what Atlas may change on a Pipedrive deal or person, and how (its fields, a stage by id in the deal's pipeline, a v1 note)
│   │
│   ├── voice/                   # speech-to-text for Dictate, Compose and orb chat
│   │   ├── stt.py               # SpeechToText interface: stream audio in, partial/final text out
│   │   ├── deepgram_stt.py      # Nova-3 v1 Listen streaming
│   │   ├── meeting_stt.py       # a meeting's stereo recording through integrations/deepgram.py, relabelled by the Mac's speaker timeline
│   │   └── dictate.py           # transcript → trimmed text to type (no LLM pass)
│   │
│   ├── compose/                 # the ⌥Space flow (.scratch/compose/spec.md)
│   │   ├── compose.py           # Composer: the press's session (3 hours), the screen as data → Agent.run
│   │   ├── exclusions.py        # checks generated drafts against the Rolodex before delivery and storage
│   │   └── blocklist.py         # password managers never photographed (generated into the desktop too)
│   │
│   ├── proactive/               # how Atlas acts without being asked (Hermes cron/ model)
│   │   ├── worker.py            # atlas worker: a look every 5 s keeps each job's schedule (config.yaml) and runs each due job on a lease it renews while the run goes on, up to the longest its kind may take; Clock
│   │   ├── jobs.py              # JobKind: what a job of a kind runs, the longest a run of it may take, how long its lease holds once no worker renews it, and how often it runs when config says
│   │   ├── events.py            # inbound events (webhooks, monitor hits) queued for the worker
│   │   ├── routine_block.py     # a routine as each of its runs reads it once ("This routine"): who set it up, when it runs, what it delivers, its accounts, tools and changes
│   │   ├── event_messages.py    # what a run an event started reads about it, as Atlas's own words: a wake-up's first message, a routine's line naming its change, the fresh read of the source, each saying how much it covers
│   │   └── builtin_jobs.py      # builtin_jobs(openai): none left (the Rolodex's readings are api/rolodex_reading.py's runs); a job row of a kind no longer here is never claimed
│   │
│   ├── approvals/               # the outbound gate
│   │   ├── approvals.py         # propose(kind, payload) → card; approve (with edits) / dismiss; execute on approve; carry on at start
│   │   ├── card_files.py        # card files (an email's attachments, a Slack message's or a text's files), and the user's edit taking some off (`files`): the positions that stay, in order
│   │   ├── text_files.py        # a text's files: at most 10 and 100 MB, pictures only to SMS (before the card); after Send fetched and staged on its Mac (imessage.stage)
│   │   ├── cost_cards.py        # cost cards (credits.spend): the count the user may change, the estimate, spending in tens
│   │   ├── clay_research.py     # a research card's work: Clay runs of 100 started once, checked on the clock, carried on after a restart
│   │   ├── spent.py             # how a spend ended, and credits in words
│   │   ├── launch_cards.py      # launch cards (instantly.send): an Atlas campaign launched as shown, or people added to one sending
│   │   ├── app_spends.py        # a cost card whose work is an app action: the stored call run once, the balance read around it
│   │   ├── app_launches.py      # launch cards for any app (app.launch): the stored call run once, what the app answered kept
│   │   ├── app_answers.py       # what an app answered to a card's action, as the card keeps it (its start when long, the whole saved)
│   │   └── crm_changes.py       # a requested or legacy-approved crm.change executed and read back, its Rolodex page kept in step with what the CRM says now; done only when the read-back holds the new values
│   │
│   ├── store/                   # SQLite per profile
│   │   ├── db.py                # connect() (WAL, migrated), transaction(), migrate() (individual migrations or declared atomic batches, foreign keys checked before commit)
│   │   ├── migrations/          # YYYYMMDDHHMM_slug.sql tracked in applied_migrations; batches.json groups adjacent files atomically
│   │   ├── sessions.py          # sessions, messages (the one history format), the user's list
│   │   ├── frozen_prompts.py    # a session's frozen prompt, pinned tools and catalog (content-addressed) and the model, prompt version and instructions they were built with
│   │   ├── jobs.py              # jobs and job runs: claim on a lease, renew it, record success or failure only while the run is still the job's, let go, due now
│   │   ├── task_directions.py   # the directions the user gave a task, which are its authority, each with when it was given
│   │   ├── accepted_quotes.py   # the paid quote the user accepted for a task's family, from the server's records: its lookups, campaign, budget and status
│   │   ├── runs.py · approvals.py · usage.py · takes.py
│   │   ├── connections.py       # each connected account: provider, address, products, state, settings, notice, who connected it by an admin link; a Slack workspace or CRM account
│   │   ├── admin_links.py       # admin links by their SHA-256: provider, return address, seven days, connected once
│   │   ├── connect_search.py    # an ask_to_connect search (a call with a `query`) asks nothing: the one definition the newest-ask reads and the tool share
│   │   ├── made_files.py        # the files Atlas made, editable without a card while private
│   │   ├── made_campaigns.py    # the Instantly campaigns Atlas made, by connection: the only ones it changes
│   │   ├── prospects.py         # prospect lists and their rows: made, paged, kept or dropped, research answers
│   │   ├── research_runs.py     # researches under way: each Clay run's companies, id and how far it got
│   │   ├── left_out.py          # the people the user left out: each Rolodex page's left_out, with the campaign-only list of names at companies
│   │   ├── devices.py           # each Device seen on the device line: name, platform, apps on, last seen
│   │   ├── session_search.py    # what session_search reads: matches in every source, windows, recent
│   │   ├── saved_results.py     # saved results on disk: a folder per session, wrapped lines, pattern search
│   │   ├── notepad.py           # the session's Notepad: pages as rows, revision-checked writes within a limit, reads per task
│   │   ├── search.py            # FTS5 over messages: the user's or model's words as a safe query, snippets
│   │   ├── rolodex_pages.py     # the Rolodex's folder, a git repo of markdown pages, and the only way into it: checked changes, one commit each, one at a time across processes; History and undo; the index's reads
│   │   ├── rolodex_rules.md     # the RULES.md Atlas ships into a new Rolodex
│   │   ├── rolodex_top_block.py # a page's top block (its YAML fields) and the check every written page passes; handles as compared
│   │   ├── rolodex_page_index.py # the throwaway SQLite index of the pages (top blocks, handles, links, words), rebuilt from the files alone
│   │   ├── rolodex_index_lines.py # index.md's lines and the page each belongs to, so a delete or an undo takes or puts back a page's lines whole
│   │   ├── rolodex_page_checks.py # the checks on a page's own words: its Uncertainties line, and each quote it adds found in the source note its line cites
│   │   ├── rolodex_deal_pages.py # a deal page and its entry in its company page's deals: the check that it names an entry linking it back
│   │   ├── rolodex_people.py    # the pages as the engine asks of them: whose page an address is, names, Left out (and leaving out at once), deals, CRM links, the user's addresses
│   │   ├── rolodex_rules.py     # what an address says alone: free mail, robots' mailboxes, company domains, names; words compared case and spacing aside
│   │   ├── rolodex_log.py       # log.md's headings as code reads them: the last reading, how far the first fill has got, lint's accuracy grades
│   │   ├── rolodex_readings.py  # each reading Atlas started (first fill, night, documents, upload): its task, the user's day, what readings have spent
│   │   ├── rolodex_uploads.py   # the CSVs and LinkedIn files the user handed in, kept until a reading reads them
│   │   ├── rolodex_forget.py    # Forget (lines, pages and a forgotten topic's lines out of every file and commit), Forget everything (the folder gone, with every Rolodex table), Export (the folder's files)
│   │   ├── forgetting.py        # what a store declares for Forget everything: its step and phase, or the sessions it holds; a table's fate; the Agent's port (Stopping)
│   │   ├── forget_everything.py # Forget everything in the store: every store's FORGETTING, run phase by phase
│   │   ├── forget_everything_tables.py # every table's fate on Forget everything, which a test checks against the schema
│   │   └── rolodex_carry_over.py # the user's own words carried once from the old Rolodex's tables onto pages, before the first fill
│   │
│   ├── api/                     # FastAPI — the only thing the desktop talks to
│   │   ├── AGENTS.md
│   │   ├── app.py               # app factory, auth middleware, GET /health
│   │   ├── background_loops.py  # the engine's long-lived loops, each restarted after a wait when it fails, and their health
│   │   ├── engine_work.py       # runs the engine's own work: each concern's start, its cadence (every pass, every N s, a loop), its close in reverse order
│   │   ├── own_work.py          # the engine's own work as one list of concerns in start order; the optional ones (OwnWork) only `atlas serve` runs
│   │   ├── engine_clock.py      # waits on the engine's clock that look at it again every second, so a test's moved clock ends them
│   │   ├── auth.py              # bearer token check (defense in depth behind the gateway)
│   │   ├── routers/             # planned: one file per REST area (routes are added by each area's module today)
│   │   ├── ws.py                # WebSocket: JSON-RPC methods (live and stored sessions) + events + replay
│   │   ├── live_sessions.py     # live session state: event seq, replay buffer, run, attached clients; profile events to every client
│   │   ├── history.py           # a session as the user sees it: replies with tool steps and corrections
│   │   ├── sign_ins.py          # connecting an account: consent link, GET /oauth/callback (no token)
│   │   ├── admin_links.py       # connection.invite and GET /connect/<link> (no token): the user's admin signs in for them
│   │   ├── connections.py       # connections for Settings: list, remove
│   │   ├── connection_keys.py   # connecting with a key (connection.add_key) and a connection's settings (connection.update)
│   │   ├── connectors.py        # every connector this Atlas knows; the Connectors list (connector.list)
│   │   ├── rolodex_pages.py     # rolodex.pages, rolodex.page, rolodex.source, rolodex.history, rolodex.undo; files handed in kept for a reading (rolodex.upload_csv, rolodex.upload_linkedin, rolodex.linkedin_file)
│   │   ├── rolodex_changes.py   # rolodex.changed to each client that read the Rolodex: after this process's writes, and every 5 s while anyone follows (the folder's newest commit)
│   │   ├── page_changes.py      # pages.changed (and routines.changed, connections.changed) to every client, a loop of its own (own_work): what each followed page shows, compared as its reads answer
│   │   ├── rolodex_reading.py   # starts the Rolodex's readings, a step of each pass (own_work): the carry-over once, the first fill, hourly when something is new, files handed in, the Mac's documents; each a capped run
│   │   ├── rolodex_reading_due.py # when each reading is due: the hour's and the day's, the first fill's next, Glances; when the last day's reading began
│   │   ├── approval_cards.py    # cards on the wire: in a reply, decided, an update to every client
│   │   ├── one_reply.py         # one reply card waits per thread: a newer reply replaces the waiting one
│   │   ├── voice_ws.py          # WS /voice/dictate and /voice/compose: audio in → transcript out
│   │   ├── device_ws.py         # WS /device: a Device's line; asks out, answers matched back by id; hello, switches and active told to the listener create_app gives it
│   │   └── contracts/           # Pydantic models = THE wire contract (TS types generated from here)
│   │
│   ├── gateway/
│   │   ├── gateway.py           # a Device's key and its Account's Plan → profile socket; proxies HTTP + WS; a sign-in's return by its state, an admin link by its profile; Atlas's client description
│   │   ├── accounts.py          # the Accounts store (SQLite): Accounts, Devices, each profile's token; plans.py (each Plan), jobs.py (the builder's jobs, the waiting list), invites.py (invites, guests, not_new: each Account's invite link, its guests and their free weeks, and every email that was a guest or had a Plan)
│   │   ├── invite_pages.py      # /invite/<code>: who invited the visitor, signing in, joining, the Mac app's download; POST /invite/start starts a guest's free week in the browser
│   │   ├── sign_in.py · desktop_sign_in.py · account.py   # signing in at the website and the desktop; the Account and its Devices
│   │   ├── plan_pages.py · stripe.py · stripe_events.py   # /plan, Stripe's calls, its signed events
│   │   └── downloads.py · website.py · settings.py        # /download, the website's build, gateway.json
│   │
│   ├── builder/                 # the builder (`profilectl work`, root): builds, locks, unlocks, deletes as Plans change; its emails and Slack
│   │
│   └── machines/                # the machine broker (`atlas machines`, root): each user's cloud computer
│       ├── broker.py            # create · delete · wake · sleep · list · inspect, each profile its own only
│       ├── socket.py            # its Unix socket: the kernel says who asks
│       ├── release_endpoint.py  # where a booting machine takes its key hash and release
│       ├── aws.py               # the fleet on EC2 (boto3, only here)
│       └── fleet.py · records.py · probe.py · service.py
│
├── cloud_computer/              # ── the service on each user's cloud computer (own project, own pins) ──
│   ├── AGENTS.md
│   ├── cloud_computer/          # app (API, key check) · browser (browser-use) · chrome (its Chrome) · contracts
│   └── tests/                   # against a real headless Chrome and local pages
│
├── desktop/                     # ── Electron app (Mac + Windows) ──
│   ├── AGENTS.md
│   ├── package.json · electron.vite.config.ts · electron-builder.yml · tsconfig.json
│   ├── src/
│   │   ├── main/                # Node side: no UI, no agent logic
│   │   │   ├── index.ts         # app lifecycle, single instance
│   │   │   ├── main-faults.ts · renderer-recovery.ts  # uncaught faults logged; a dead page reloaded
│   │   │   ├── windows.ts       # main window
│   │   │   ├── capsule.ts       # capsule window: never focused, parked transparent between takes (hidden on Linux)
│   │   │   ├── hotkeys.ts       # helper key events → each key's gesture (hold / tap-latch / taint)
│   │   │   ├── listening.ts     # one listening press: mic from key-down, voice socket, caps, Esc
│   │   │   ├── keys.ts · one-mic.ts · global-key.ts  # arming and routing the keys; one mic; Esc and Tab
│   │   │   ├── dictate/         # take controller, typing (deliver.ts), voice socket, wiring
│   │   │   ├── compose/         # Compose controller, its shortcut, its own /ws connection, step lines
│   │   │   ├── helper/          # spawn + supervise atlas-helper; typed commands over the contract
│   │   │   ├── device/          # the device line (WS /device), this Device's id, switches and clock's zone, asks answered
│   │   │   ├── apple-notes/     # Apple Notes through fixed JXA scripts, read and written when the engine asks
│   │   │   ├── imessage/        # Messages' chat.db read with node:sqlite; approved texts and their staged files (stage.ts: Atlas's folder in Messages' attachments) sent by AppleScript, files confirmed from chat.db
│   │   │   ├── mac-files/       # Files: the folders Atlas reads on its own, for the Rolodex's readings (Spotlight, the documents filter, chunks); anywhere on the Mac for chat (anywhere, changes, off-limits)
│   │   │   ├── osascript.ts     # running osascript for those apps, and their refusals in words
│   │   │   ├── connection.ts    # server URL + token from ~/.atlas/client.json
│   │   │   ├── sign-in.ts       # does the server take the token? (signed out vs offline); a provider's sign-in page
│   │   │   ├── permissions.ts   # Dictate's permissions asked again once onboarding is done
│   │   │   ├── grants.ts        # each permission read, asked and its settings opened; one lost
│   │   │   ├── onboarding.ts    # the window's onboarding and permission IPC, the launch check
│   │   │   ├── desktop-state.ts # ~/.atlas/desktop-state.json: onboarded, permissions seen
│   │   │   ├── downloads.ts     # a file saved to the user's Downloads, never over another
│   │   │   ├── tray.ts          # Live status, voice, meetings, pages, ready updates and Quit
│   │   │   └── updater.ts       # where this build stands against the server's (no updater ships yet)
│   │   ├── preload/
│   │   │   └── index.ts         # window.atlas.* — the ONLY bridge between renderer and main
│   │   ├── renderer/            # React
│   │   │   ├── main.tsx
│   │   │   ├── app/             # one folder per feature: route/view + its actions; a page's folder has a page.ts
│   │   │   │   ├── MainWindow.tsx  # the main window: data, navigation, the shell around the page
│   │   │   │   ├── window-pages.ts # every folder's page.ts, found by the build and checked as the window loads
│   │   │   │   ├── main-window.css # Tailwind + old Atlas's paper-and-ink tokens as the theme
│   │   │   │   ├── shell/       # rail, top bar, back/forward stack, swipe, crumbs (.scratch/main-window)
│   │   │   │   ├── home/        # the orb, the greeting, the month line, the ask box, what waits, today, what Atlas wrote
│   │   │   │   ├── calendar/    # the month and the chosen day: meetings, their documents, Join
│   │   │   │   ├── meeting/     # a meeting: its brief, write-up (commitments) and transcript, Chat
│   │   │   │   ├── routines/    # the user's routines, New routine, a routine's runs, the built-ins behind Manage
│   │   │   │   ├── memory/      # what Atlas remembers: the overview and the memory files line by line
│   │   │   │   ├── connectors/  # what Atlas can reach, each app once: On this Mac, then Add more by kind, Connected (a tile per connection), the consent (sign-in or key, then its questions) and Manage (another account of the same app) drawers, files handed in
│   │   │   │   ├── settings/    # a page per section: account, Auto-review, voice keys, billing, Vault, alerts, privacy, updates; On this Mac (shown on Connectors)
│   │   │   │   ├── documents/   # what Atlas wrote for the user: the list and the reader
│   │   │   │   ├── rolodex/     # the Rolodex's pages as rows under their tabs, Find, Within reach, how far the first fill has read
│   │   │   │   ├── person/      # a person's or a company's Rolodex page: its markdown with [[links]] and source notes, its facts, Fix, Remind me, History with Undo
│   │   │   │   ├── trail/       # everything Atlas made, did and learned; a record opens where it leads
│   │   │   │   ├── files/       # a file's paper beside the Trail: previews (pdf.js), Download, Drive
│   │   │   │   ├── page-ask/    # asking about the page: each page's words, the line and foot boxes
│   │   │   │   ├── access/      # the Signed out takeover
│   │   │   │   ├── capsule/     # Dictate + Compose pill: listening, answer, Tab to insert
│   │   │   │   ├── session/     # the Session page: talk to Atlas, see what it's doing (its steps, a wait on a busy provider)
│   │   │   │   ├── approvals/   # specific outbound/protected/Needs approval cards: its yes / Edit / Not now / Dismiss; ordinary requested receipts stay hidden, scoped research credits can execute
│   │   │   │   ├── cards/       # Atlas cards: result, question, stuck, did-it-go-through and Connect cards, Not now and Dismiss
│   │   │   │   ├── onboarding/  # Connect, then Let Atlas in; Let Atlas back in
│   │   │   │   └── settings/
│   │   │   ├── store/           # nanostores atoms, one file per feature (or `<feature>-<topic>.ts` siblings)
│   │   │   ├── api/             # WS JSON-RPC client + each page's data (sources.ts; who serves each read
│   │   │   │                    #   in each build, the engine, sample.ts or empty.ts: source-map.ts)
│   │   │   ├── lib/             # pure helpers: PCM16 chunking, mic level, formatting
│   │   │   ├── public/          # served as-is: the mic's AudioWorklet (pcm-capture.js)
│   │   │   ├── assets/fonts/    # Exo 2, Share Tech (Share Tech Mono comes from @fontsource)
│   │   │   └── components/      # icon set, brand, still orb, page frame, drawer, ask frame, markdown, toast,
│   │   │                        #   crash card; ui/: shadcn + paper.css
│   │   └── contract/
│   │       └── generated.ts     # generated from atlas/api/contracts (and the kinds a message's files may be) — never edit by hand
│   ├── preview/                 # `bun run preview`: the main window in a browser over the tests' fake engine
│   │                            #   and a seeded sample world (never packaged; README.md)
│   ├── native/
│   │   ├── contract.md          # the helper commands both binaries implement (§6)
│   │   ├── conformance/         # one test suite run against each binary on its own OS
│   │   ├── mac/                 # Swift package → atlas-helper
│   │   └── windows/             # .NET console app → atlas-helper.exe
│   └── tests/                   # vitest (unit), playwright (e2e)
│
├── infra/
│   ├── cloud-computer/          # each user's cloud computer: provision.sh, take-release.sh, firewall, proxy, units, conformance
│   └── server/                  # README.md: the server's layout, owners and modes
│       ├── provision-ec2.sh     # set up a server from bare Ubuntu, install a release, smoke check
│       ├── profilectl.py        # create | list | delete | rotate-token | migrate | restart  (prints the install one-liner)
│       ├── set_key.py           # `set-key NAME`: one key into /etc/atlas/keys.env, hidden input
│       ├── Caddyfile
│       ├── conformance/run.py   # proves profile isolation from outside; CI and after each deploy
│       ├── cloud-computers-iam-policy.json   # the server role's cloud computer permissions
│       └── systemd/             # gateway, machines, serve@, worker@, atlas.slice and profile limits
│
├── skills/                      # Atlas's OWN runtime skills (sales plays), SKILL.md format
│   └── follow-up/SKILL.md       #   (not the coding skills — those live in .claude/skills/)
│
├── evals/                       # one folder per question: README, fixtures, scorer, results/
│   ├── compose-finds-thread/    # screenshots → did Atlas pick the right thread?
│   └── draft-quality/           # does the draft sound like the user and say the right thing?
│
├── formal/                      # formal models: one folder each, a TLA+ model or a Lean proof,
│   │                            #   its breaks and the code it covers (scripts/formal.py)
│   ├── action_floor/            #   Lean: no setting lets a card the floor keeps go uncarded
│   ├── card_group_press/        #   TLA+: a card group's press wakes its chat once
│   ├── chat_events/             #   TLA+: a window shows a chat's events once and in order
│   └── request_keys/            #   TLA+: a press runs once through drops and restarts
│
├── tests/                       # pytest, mirrors atlas/
│   ├── conftest.py              # temp ATLAS_HOME, no real network, no real home dir
│   └── fakes/
│       ├── fake_openai.py       # scripted OpenAI server that records every request
│       ├── fake_google.py · fake_microsoft.py · fake_slack.py · fake_apollo.py · fake_instantly.py · fake_clay.py   # each provider pretended in-process, recording every request
│       └── fake_mcp_vendor.py · mcp_vendors.py · mcp_prospecting_vendors.py   # any apps-table app's MCP server and sign-in server, set per app
│
├── scripts/
│   ├── check                    # everything CI runs, locally: ruff, pyright, import rules, pytest,
│   │                            #   contract staleness, the cloud computer service's own checks
│   │                            #   and tests (real Chrome), desktop typecheck/lint/test
│   ├── gen_contracts.py         # Pydantic models and `type` aliases → desktop/src/contract/generated.ts
│   │                            #   + JSON-RPC method, session and profile event maps and frames from
│   │                            #   contracts/registry.py
│   │                            #   + the bearer subprotocol prefix from atlas/bearer.py
│   ├── build_google_catalogue.py · build_microsoft_catalogue.py · build_instantly_catalogue.py
│   │                            #   the shipped "any product" catalogues, from Google's Discovery,
│   │                            #   Graph's and Instantly's OpenAPI documents
│   ├── build_<app id>_catalogue.py   # each API app's committed catalogue (Copper, Tomba, Nutshell,
│   │                            #   Coresignal, FullEnrich from their API descriptions; Icypeas,
│   │                            #   ZeroBounce and Smartlead, with smartlead_campaign_methods.py,
│   │                            #   from their docs)
│   ├── catalogue_steps.py       # what every catalogue builder shares: downloading a description,
│   │                            #   reading its schemas, a parameter's and a body field's shape,
│   │                            #   checking ids and writing the catalogue
│   ├── release.py               # server release: the committed tree, stamped with its commit
│   ├── deploy                   # release → server over SSH → provision-ec2.sh update (rolls back)
│   ├── formal.py                # the formal models: installs pinned Java, TLC and Lean, checks each
│   │                            #   model and its breaks, holds covered code to its model
│   ├── desktop-developer-mode   # on | off | status: the team's own install shows run costs
│   │                            #   (the `developer` file in the app's user data)
│   └── test.sh                  # the one way to run Python tests
│
└── .github/workflows/
    ├── ci.yml                   # Python + desktop checks (Linux)
    ├── cloud-computer.yml       # the cloud computer's checks + its conformance, when it changes
    ├── helpers.yml              # build + conformance: Swift on macOS, C# on Windows
    ├── server.yml               # a fresh Ubuntu server set up by provision-ec2.sh + its conformance,
    │                            #   when what a release ships changes
    └── desktop-release.yml      # signed desktop builds (notarized Mac, signed Windows), by hand
```

No root `package.json`: the desktop is the only JS project. The WS client is in `desktop/src/shared/`,
built into both main (Compose's own connection) and the renderer (as are Files' folder names,
`mac-folders.ts`); when a browser version arrives, it and the generated contract move into a package
of their own.

## 5. Boundaries — who may import whom

```
api ──▶ harness, compose, your_voice, approvals, proactive, voice, connections,
        devices, integrations, store
compose ──▶ harness, tools, approvals, store
proactive ──▶ harness, tools, approvals, connections, integrations, store
your_voice ──▶ harness (transport), connections, integrations, memory, store
harness ──▶ tools (registry only), store (runs/messages only), memory
tools ──▶ connections, devices, integrations, approvals, memory
approvals ──▶ connections, devices, integrations, store
devices ──▶ store
connections ──▶ integrations, store
integrations ──▶ (nothing internal except config/paths, and the leaves pictures and file_kinds)
store ──▶ (nothing internal except config/paths/workspace, and the leaves pictures and file_kinds)
pictures ──▶ (nothing internal: the store's messages, the harness, api and compose prepare pictures here)
file_kinds ──▶ (nothing internal: the store and the common reader share its endings)
memory ──▶ (nothing internal except paths)
gateway ──▶ (nothing internal except config)
desktop ──▶ the wire contract only (never Python)
```

- Nothing imports `api/` except `cli.py`.
- `store/` imports nothing above it, so the Rolodex's guardrails hold with no network and no
  model; a reading reaches the pages only through the page tools (`.scratch/rolodex-wiki/spec.md`,
  Import boundaries).
- `harness/` never imports `api/`, `proactive/`, `compose/`, `your_voice/`, `connections/`,
  `devices/` or `integrations/`.
- Enforced by `import-linter` in `scripts/check`.
- Desktop: renderer never touches Node; only `window.atlas.*` from preload, and the engine's
  chat socket, which it opens itself (`docs/adr/2026-10-09-the-renderer-owns-the-chat-socket.md`).
  Main never holds agent logic.

## 6. Native helper contract

One binary per OS, same commands. The Electron main process spawns it and talks
line-delimited JSON over stdin/stdout.

| Command | Does | Mac | Windows |
|---|---|---|---|
| `keys` | Streams events: `dictate.down/taint/up`, `compose.down/taint/up`, `click` | CGEventTap, listen-only (fn has no Carbon bit; `globalShortcut` holds ⌥Space and the tap hears its release) | WH_KEYBOARD_LL (Right Ctrl, Alt+Shift+Space) |
| `capture` | Front window → JPEG + app name, window title, browser URL, highlighted text | `screencapture -l` + Accessibility | Windows.Graphics.Capture + UI Automation |
| `insert-text` | Types text into the focused field | Accessibility insert + read-back | SendInput Unicode |
| `paste` | Sends ⌘V / Ctrl+V to the front app (main owns the clipboard) | CGEvent | SendInput |
| `frontmost` | The front app's name | NSWorkspace | GetForegroundWindow |
| `secure-input` | Whether a password field owns the keyboard | `IsSecureEventInputEnabled` | always off |
| `permissions` | Reports/requests the keyboard and screen grants (main asks for the mic itself) | Accessibility, Input Monitoring, Screen Recording | — |

Requests, replies, events and error codes in full: `desktop/native/contract.md`.

Each command answers `{"ok":true,…}` or `{"ok":false,"error":"<code>"}` with a distinct
code per failure (e.g. `accessibility_denied`), so the UI can tell the user exactly what to fix.
Reference implementation of the Mac fn tap: old Atlas `apps/desktop/src/main/fn-tap.ts`
and `packages/capture/native`.

## 7. Flows

**Dictate** (full behaviour: `.scratch/dictate/spec.md`)
1. Helper: `dictate.down` → main's gesture machine (hold ≥180 ms = push-to-talk, quick tap =
   hands-free latch) → main shows the capsule (listening), its renderer opens the mic.
2. PCM16 audio goes renderer → main → `WS /voice/dictate` → `voice/deepgram_stt.py`.
3. Release → `stop` → Deepgram flushes → `voice/dictate.py` trims (no LLM pass) →
   `transcript.final` → main types it: helper `insert-text`, else clipboard `paste`.
4. Main reports where the text went; the server saves the take.

**Compose** (full behaviour: `.scratch/compose/spec.md`)
1. Helper: `compose.down` (⌥Space held by `globalShortcut`, heard by the tap) → capsule listens,
   mic on; the words go to `WS /voice/compose`.
2. Release → helper `capture` (front window only, highlighted text, URL) → main's own `/ws`:
   `compose.submit {instruction, screen}`. While the capsule still shows an answer, questions or
   a drafted card, the words follow those up (a change to its card is `approval.revise`, a figure
   `approval.value`). Otherwise, with Atlas's own window in front at the press (focused,
   its screen not a takeover), main hands the words to that window instead, which reads them
   (`compose.app_act {words, phrases, card_lit, question_waits}` on its own socket), runs the say
   phrase they fit or acts on its lit card (a change said to a routine Atlas proposed in a chat
   goes into that chat and `routine.cancel` cancels the proposal), and otherwise puts them into the
   window: a question Atlas waits on in the chat (its answer, after a 5-second Undo), the open chat
   (`prompt.submit`), the page ask (`page.ask`, `meeting.ask`) or a new chat, each but the answer
   with `on_screen` (the page's name and the lit card), which the model reads as data. It answers
   what they did for the capsule to say; words it can't take, or doesn't take in time, carry on as
   above (`docs/adr/2026-10-14-inside-atlas-compose-works-the-page.md`).
3. `Composer.press` → `Agent.run(trigger="compose", toolset="compose")` in the user's Compose
   session: the model reads the picture (this press only, never stored) → `SearchEmailThreads` →
   `ReadEmailThread` → `SearchRolodex` / `ReadRolodexFile` → writes in Your voice.
   People left out on their Rolodex pages are kept out before text is delivered or stored. Compose asks back
   for missing decisions; requested sends execute in scope, while drafting alone does not authorize sending.
4. The capsule shows the steps, then the plain-text answer; Tab → `insert-text`. Changes by voice.
5. Password managers never photographed; the picture discarded after the run.

**Proactive (e.g. reply-watch)**
1. Gmail/Outlook push a change notice (`docs/adr/2026-10-09-events-arrive-by-push.md`) → the
   worker reads what changed and checks it against the rules (no model call).
2. Event passes → `Agent.run(toolset="proactive")` with a fresh session.
3. The durable task follows the saved instruction: drafting produces a draft; requested sending
   checks scope and records its actual receipt. Nothing useful to report → `[SILENT]`.
4. A missing decision or login creates a durable wait; an uncertain action requires reconciliation.
   General child tasks share the root's authority, Stop and cost tracking.

**Chat (orb)**: typed or spoken message → `ws` `prompt.submit` → `Agent.run(toolset="chat")`
→ events stream back (`message.delta`, `tool.start`, `message.complete`).
Edit and regenerate are the same submit naming the user message it replaces, which with everything
after it is deactivated first.

## 8. Data (per profile, `~/.atlas/atlas.db`)

| Table | Holds |
|---|---|
| `sessions` | one conversation or run context; `source` = chat / compose / job / event; its frozen system prompt; compressed in place (`docs/adr/2026-10-09-compression-rewrites-a-session-in-place.md`) |
| `frozen_texts` | system prompts, pinned definition lists and separately pinned versioned concrete catalogs, stored once by SHA-256 |
| `messages` | role, content, tool calls (saved **before** any of them executes, so a crash can't repeat a send), tool results; `active` off once an edit or regenerate replaced it (never deleted); `compacted` once compression summarized it (still shown and searchable), and `summary` on the summary it wrote (sent first, never shown); FTS5 index for search |
| `runs` | one agent run: trigger, toolset, status, model, tokens, cost |
| `jobs` / `job_runs` | work the worker runs on a schedule (kind, every how many seconds, next run, lease until, last status, failure streak, last error; a built-in's id is its kind, added by migration) and each run of it (started, finished, status: running / ok / failed / cut off, a summary of counts, error) |
| `events` | inbound webhooks / monitor hits waiting for the worker |
| `approvals` | proposed outbound actions: kind, payload (and the original when the user edited it), status (pending → dismissed, or pending → sending → sent/failed/unknown), the user message its outcome went out with |
| `connections` | each connected account (Google, Microsoft, a Slack workspace, Apollo, Instantly, Clay): provider, address, account key (one row each: the address, or Slack's workspace and member, Apollo's team and user, Instantly's workspace, Clay's workspace and user), granted scopes, state (connected / needs reconnect) and why, a Slack connection's workspace (id, name, address), its settings (the user's answers, such as Clay's research function) and its notice (what the user should know of it from its last connect) |
| `made_files` | files Atlas made in the user's Drive, whose edits need no card while nobody else can see them |
| `made_campaigns` | campaigns Atlas made in the user's Instantly, by connection (forgotten with it), with their name and prospect list: the only campaigns Atlas changes |
| `prospect_lists` / `prospect_rows` | people Atlas found for the user to reach: a named list (the ask, where from, the search, the session that made it) and its numbered rows (person, company, place, Apollo id, email and its status, phone, research answer with its question, why and source, kept or dropped, CRM link) |
| `researches` / `research_runs` | a research the user approved (its list, question, research function, balance before) and its runs in Clay: the companies each covers, Clay's run id once given, how far it got (waiting, starting, running, done, refused, unknown, not run), what it answered and failed |
| `left_out_people` | the campaign-only list of people the user left out by name and company, who have no Rolodex page; everyone else left out is their page's `left_out` |
| `memory_upkeep_read` | how far the hourly memory upkeep has read each session the user's own words started (when it last looked is its job's last run, `memory.upkeep`; `memory_upkeep_checks` and `skill_review_checks`, the old last checks, are unread and dropped later) |
| `usage` | tokens and cost of each model call, by session, task (run, a Rolodex reading's calls among them; title, compression summary, memory upkeep (memory review before it), your voice; rolodex, side calls outside a run, with no session; llm_wiki, the retired LLM wiki's rows) and model; kept when its session is deleted |
| `takes` | one Dictate each: text, front app, outcome (typed / pasted / left on clipboard / empty), audio length, release-to-text time |
| `rolodex_readings` | each Rolodex reading Atlas started: its kind (first_fill, nightly (the hourly reading), documents, upload), task, the user's day it began on and whether a Mac was on the line; what readings spent is their tasks' |
| `people`, `touches`, `deals`, `facts`, `llm_wiki_*` and the rest of the old Rolodex and LLM wiki | retired 2026-10-23 (`docs/adr/2026-10-23-the-rolodex-is-an-llm-wiki-of-markdown-pages.md`): read once by the carry-over, otherwise unread, until a later migration drops them |

Outside the DB, everything else under `ATLAS_HOME` (`~/.atlas/`, every path from `atlas/paths.py`):

| Path | Holds |
|---|---|
| `atlas.db` | the tables above |
| `config.yaml` | behaviour |
| `token.sha256` | the SHA-256 of the user's token; the token itself is never stored |
| `credentials/` | 0700: each connection's OAuth tokens (0600 each), self-registered OAuth clients (`<provider>-registration.json`), `cloud-computer.key`, `research-cursors.key`, `request-keys.key` (the request keys' fingerprint secret) |
| `memories/` | `USER.md`, `MEMORY.md`, `YOUR_VOICE.md`, `YOUR_VOICE.rep.json` (the user's own word on their voice) and `changes.jsonl` (every change), `daily/` (daily learnings), and `archived.jsonl` (Archived memory). Forget removes the line's words from all of them (`docs/adr/2026-10-30-memory-is-two-files.md`, `docs/adr/2026-10-31-a-full-memory-file-makes-room.md`, `docs/adr/2026-10-31-forget-purges-everywhere-and-keeps-a-marker.md`) | <!-- allow-word: rep -->
| `saved/` | each session's saved results, a folder per session |
| `message_files/` | the files the user sent with chat messages |
| `published/` | retained cloud results, immutable versions kept apart from sessions |
| `skills/` | the user's own skills; `.disabled.json` the ones switched off |
| `checkout_skills/` | read-only cached skills from tasks' GitHub checkouts (`project_skills/`, its pre-home-folder cache of Projects' skills, is deleted once moved in) |
| `.skill-admissions.json` | the bundled skills' security scan results |
| `recordings/` | completed meeting audio, kept for transcription and retries |
| `rolodex/` | the Rolodex: a git repo of markdown pages, written only through `store.rolodex_pages` |
| `rolodex-index.db` | its throwaway index, rebuilt from the files |
| `rolodex.lock` | one Rolodex change at a time across processes |
| `rolodex-uploads/` | 0700: files the user handed in, kept until a reading reads them |
| `.document-worker.lock`, `.atlas-folder-<digest>.lock` | one document worker, and one find-or-make of an account's Atlas folder, at a time across processes |
Server-wide API keys: `/etc/atlas/keys.env` (root, 0600; old Atlas called it `atlas-keys.env`).
Never on the desktop.

## 9. Deployment (same model as old Atlas)

- `profilectl.py create <name>` → Linux user `atlas-<name>` (home 0700), `~/.atlas` scaffold,
  migrations, bearer token (only its hash stored in the gateway registry), enables
  `atlas-serve@<name>` and `atlas-worker@<name>`, prints the desktop install one-liner. Deploys
  run `profilectl restart`, which enables both units of every profile before restarting them. How it all fits: `infra/server/README.md`.
- Caddy terminates TLS on :443 → `atlas gateway` (on a Unix socket only Caddy can open) → the
  profile's Unix socket, which only that profile and the gateway can open.
- Tailscale for operator access. `atlas.slice` caps memory/CPU per profile.
- **Change from old Atlas:** proactive jobs are rows in `jobs`, run by `atlas worker`, not
  per-profile systemd timers. Old Atlas shipped a bug where new timers were never enabled on
  existing profiles (old Atlas `infra/server/README.md`, ADR-203). With jobs as data, a
  deploy's migration adds a new job to every profile.

## 10. Quality

- `scripts/check` runs everything CI runs; CI runs only `scripts/check` plus the helper builds
  and the server conformance suite (both need a real OS: macOS, Windows, a systemd Linux).
- Python: ruff (lint + format), pyright, pytest via `scripts/test.sh` (temp `ATLAS_HOME`,
  `TZ=UTC`, credentials unset). Tests assert behaviour, never source text or snapshots.
- Every model-facing test uses `tests/fakes/fake_openai.py` and asserts what was sent.
- Contract: `gen_contracts.py` output is checked in; a test fails if it's stale.
- Desktop: TypeScript strict, `bun lint`, `bun fmt`, vitest; Playwright for the capsule and approvals.
- Helpers: one conformance suite, run on macOS and Windows runners.
- Size limits from day one: functions ≤ 100 lines, files ≤ 800 lines (old Atlas had twelve
  files over 2,000 lines).
- Evals: one folder per question, run against weaker models too; results committed.

## 11. Glossary seeds (for GLOSSARY.md)

**Profile** — one person's isolated Atlas on the server. **Capsule** — the floating pill for
Dictate and Compose. **Orb** — the main window's talk-to-Atlas view. **Dictate** — speech typed
into any app. **Compose** — screen-aware drafting in any app. **Run** — one execution of the
agent harness. **Trigger** — what started a run (chat, compose, job, event). **Job** — a
scheduled proactive task. **Monitor** — a cheap check that decides whether to wake the model.
**Approval card** — a proposed outbound action waiting for the user. **Toolset** — the tools one
run may see. **Helper** — the native per-OS binary.

## 12. Borrowed, and deliberately not borrowed

From Hermes (`~/code/hermes-agent`):
agent as a library (`run_agent.py`, `agent/conversation_loop.py`); frozen system prompt and
caching rules (`agent/AGENTS.md`); tool registry + toolsets + `check_fn` (`tools/registry.py`,
`toolsets.py`); save tool call before executing (`agent/turn_tool_round.py`); job model,
at-most-once scheduling, monitors, `[SILENT]` (`cron/`); Pydantic contracts → generated TS
(`tui_gateway/contracts/`, `scripts/gen_gateway_contracts.py`); WS event vocabulary + replay;
fake OpenAI server in tests (`tests/fakes/fake_llm_provider.py`); AGENTS.md hub + per-area files.

Not taken from Hermes: ~40 model providers, ~20 chat platforms, multi-profile in one process,
plugin catalog, TUI, the mixin-heavy facades.

From old Atlas: EC2 server mode, gateway + Caddy + per-profile Linux
users, `profilectl`; approval cards for anything outbound; fn-tap and Windows key mapping
(`docs/WINDOWS-CLIENT.md`); campaign pipeline design (`docs/CAMPAIGN.md`, `new_docs/campaign/`).

Ported from old Atlas piece by piece, rewired to this repo's contract (`docs/old-atlas.md`):
the desktop UI, capsule, orb, hotkeys, native helpers and EC2 setup. Left behind: per-profile
systemd timers, the hand-written `api.ts` with no shared types, multi-thousand-line files.

## 13. v1 scope

In: Dictate, Compose (Gmail + Outlook), orb chat, approval cards, reply-watch and stale-deal
jobs, HubSpot, Google + Microsoft sign-in, Mac + Windows, EC2 per-person profiles.

Later: prospecting/campaigns (Apollo, Clay, Instantly), Salesforce/Pipedrive, browser version,
team/company layer, meeting capture, Slack, iOS.

## Calendar and meeting recording extension (2026-10-10)

`atlas/api/calendar.py`, `meeting_handlers.py`, `meeting_chat.py`, `recordings.py` and
`transcript_handlers.py` serve connected primary-calendar reads/writes, retained meeting detail,
page chat and recoverable transcript processing. `contracts/meetings.py` is their wire source;
`store/meetings.py` retains the identities, recordings and page-session association;
`voice/meeting_stt.py` transcribes stereo audio through `integrations/deepgram.py`, Deepgram's
batch client, which also hears a recording the user sends in chat as one channel. The desktop's
`api/live-meetings.ts` adapts those
methods to the existing month/day/meeting views. `main/meetings/` owns native capture, consent,
call detection, local diarization and durable upload. Native helpers have dedicated child-process
modes beside the existing JSON-lines hotkey process. Full behavior and validation:
`docs/specs/2026-10-10-calendar-and-meeting-recordings.md`.

## Desktop release implementation

Signed Mac DMG/ZIP and Windows NSIS packages now use an embedded HTTPS feed. Desktop updates and
server deployment are independent; see [the update and release contract](2026-10-10-desktop-updates-and-releases.md)
for compatibility floors, guarded restarts, durable drafts and promotion.

## Notion and Obsidian additions

See [connection setup](2026-10-11-notion-and-obsidian.md). `integrations/notion.py` owns OAuth,
`notion_api.py` REST errors, `oauth_account.py` the shared authorization identity, and
`connections/notion.py` authorized operations. Tools live in `tools/notion.py` and `tools/obsidian.py`;
`api/contracts/obsidian.py` defines the device payloads. Desktop vault operations live in
`main/obsidian/`, device wiring in `main/device/local-apps.ts` and `local-connectors.ts`, and
connection controls in Obsidian's Connectors tile (`renderer/api/local-connectors.ts`,
`renderer/app/connectors/LocalManage.tsx`). Nothing joins background reading.

Teach Atlas (`docs/specs/2026-11-03-teach-a-task.md`) adds `atlas/api/teaching.py`,
`teaching_processor.py`, `contracts/teaching.py` and `atlas/store/demonstrations.py`. The
independent cloud service records the task's screen in `cloud_computer/teaching.py`, with
retained routes in `teaching_routes.py` and Screen routes in `screen_routes.py`. Desktop
`app/teaching/` supplies the Screen's Teach a task controls.

## Linear, Figma and public research additions

Linear and Figma ([the spec](2026-10-11-linear-and-figma.md)): `integrations/linear.py` and
`figma.py` own each sign-in and API, `connections/linear.py` and `figma.py` the authorized
operations, `tools/linear.py` and `tools/figma.py` the tools, and `store/connector_writes.py` each
write's intent and receipt. Linear's events arrive at an opaque route the gateway forwards to one
profile (`linear_event_route.py`, `linear_event_setup.py`, `api/linear_events.py`,
`integrations/linear_events.py`, `store/linear_events.py`). The public research connections
([the spec](2026-10-11-public-research-connections.md)) are `integrations/` and `connections/`
`scrapecreators.py`, `youtube.py`, `public_x.py`, `xquik.py` and `reddit.py` (with
`reddit_auth.py`), the keyless sources `integrations/hacker_news.py` and `polymarket.py`, and
their tools in `tools/` (`x_research.py`, `youtube.py`, `reddit.py`, `tiktok.py`, `linkedin.py`,
`hacker_news.py`, `polymarket.py`, `feeds.py`), each paid call admitted by
`tools/research_authority.py` and counted in `store/research_charges.py` and `youtube_quota.py`;
`api/research.py` and `api/feeds.py` serve the Connectors page's research section. They sit in
the same provider lists as the apps table's (the wire's `Provider`/`KeyProvider`,
`PROVIDER_NAMES`, the connections table's check, `atlas.connections.reach`).

## Proactive productivity additions

Source events, Open items and proactive cards ([event workflows](2026-10-15-atlas-event-workflows.md),
[coverage](2026-10-15-proactive-coverage-and-acceptance.md), and the Google, Microsoft, business,
declared and Device `*-source-observation.md` specs):

- **Callback routes.** `source_event_route.py` names the exact signed provider paths the gateway
  and a profile share; `gateway/source_callbacks.py` relays Google, Graph and custom-webhook
  callbacks to their fixed profile and `gateway/slack_callbacks.py` fans Slack's one app-wide
  signed callback out to covered profiles. `slack_event_signing.py` verifies Slack's signature.
  Admin setup CLIs: `slack_event_setup.py`, `graph_event_setup.py` (with
  `connections/graph_event_setup.py` validating the selected resources).
- **Bindings and provider clients** (`integrations/`): `google_event_bindings.py`,
  `google_channel_bindings.py`, `google_push_auth.py`, `google_observation.py`,
  `graph_event_bindings.py`, `graph_subscriptions.py`, `slack_events.py`, `custom_webhooks.py`.
- **Engine** (`proactive/`): `event_dispatch.py` admits an observation to its owning event
  routine or as ambient work; `event_choice_questions.py` asks which workflow owns a conflict;
  `round_messages.py` writes a round's first message (`api/rounds.py` starts the rounds and
  restarts overdue item checks); `capabilities.py`,
  `capability_details.py` and `declared_sources.py` declare what each source can do.
- **Source families** (`api/`), one set per provider or kind:
  - Google: `google_events.py`, `google_observers.py`, `google_current.py`,
    `google_event_context.py`, `google_calendar_pages.py`, `google_calendar_wakes.py`,
    `google_source_health.py`.
  - Microsoft Graph: `graph_events.py`, `graph_notice_identity.py`, `graph_state_receipts.py`,
    `graph_observers.py`, `graph_delta_recovery.py`, `graph_mail_recovery.py`,
    `graph_scoped_recovery.py`, `graph_current.py`, `graph_event_context.py`,
    `graph_source_health.py`.
  - Slack: `slack_events.py`, `slack_current.py`, `slack_event_context.py`,
    `slack_source_health.py`.
  - Linear: `linear_event_context.py` beside the existing `linear_events.py`.
  - Custom webhooks: `custom_webhook_events.py`, `custom_webhook_context.py`, `webhook_handlers.py`.
  - Business evidence (CRM and finance records an Open item's check or the day's end reads):
    `business_observers.py` (shared helpers), `business_invoices.py`, `business_crm_context.py`,
    `business_event_context.py`.
  - Atlas's own records (campaign and purchase receipts): `declared_lifecycle.py`,
    `declared_current.py`, `declared_values.py`, `declared_event_context.py`.
  - Device: `device_bootstrap.py`, `device_current.py`, `device_event_context.py`,
    `device_source_health.py`.
  - Instant notices: `atlas/connections/instant_sources.py` and its per-app pieces,
    `source_catch_up.py`, `graph_calendar_wakes.py`; the server's route broker is `atlas/routes/`.
  - Commitments and lifecycles: `promise_observers.py`, `promise_context.py`,
    `campaign_observation_context.py`, `research_observation_context.py`.
  - Shared: `source_observers.py` (collection and admission), `event_context.py` (current context
    before Open items), `source_authority.py`, `source_handlers.py` (`source.list`),
    `source_health.py` (the `Health` every `*_source_health.describe` returns),
    `connection_context.py` (connection assessment), `routine_event_coverage.py`,
    `event_choices.py`, `open_items_control.py`, `open_item_scope.py`.
  - Contracts: `contracts/sources.py`, `google_events.py`, `graph_events.py`, `slack_events.py`,
    `webhooks.py`, and its method entry `registry_webhooks.py`.
- **Store** (`store/`): `observations.py`, `event_ownership.py`, `source_positions.py`,
  `source_wakes.py`, `source_echoes.py`, `google_callbacks.py`,
  `device_receipts.py`; the watches `declared_watches.py`, `device_watches.py` (read only: nothing
  writes them since Atlas stopped checking apps on a timer), `device_source_bootstraps.py`; Open items
  `open_items.py`, `open_item_sources.py`, `open_item_checks.py`,
  `promise_observations.py`; and
  cards `execution_attention.py`, `task_inputs.py`.
- **Tools** (`tools/`): `open_items.py`, `proactive_result.py`, `source_status.py`,
  `meeting_transcript.py`.
- **Desktop**: `app/home/HomeNeeds.tsx`, `app/home/HomeResults.tsx`, `app/cards/`,
  `app/connectors/SourceMonitoring.tsx`, `app/routines/WebhookSetup.tsx`.
- **Evals**: `evals/proactivity/` replays labelled proactive judgment cases.
