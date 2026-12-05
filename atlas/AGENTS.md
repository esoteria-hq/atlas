# atlas/: the engine

This guide is a map: one line per topic, naming the file that holds its detail.

## Map

Each topic's detail, moved from this guide unchanged, so a code path there that doesn't start at
the repo root (`store/vault.py`, `api/rounds.py`) is under `atlas/`. `rg -l '<name>'
docs/guides/engine`, by a module's name, finds its topic.

- `docs/guides/engine/pyproject.md`: the import layers, the clock rule (TID251 and its
  exemptions) and dependency bounds.
- `docs/guides/engine/engine-work.md`: the engine's services and concerns, one-off tasks, what
  start settles of the last process (cards, orders, runs, model calls, holds on spending), and
  jobs: the worker, leases and longest runs, stuck cards, a new job kind, row job kinds, the
  engine's own jobs (Link purchases, calendar offers, Atlas mailbox renewals, the memory upkeep,
  the skill review), Trace copies to Langfuse and run alarms.
- `docs/guides/engine/tests.md`: tests mirroring `atlas/`, the throwaway home and its migrated
  database, the fake OpenAI, side calls and routed replies, Holds and Subagent report turns,
  waits that fail only on a hang, `quiet_for`, `MovableClock` and late requests.
- `docs/guides/engine/store.md`: the profile database: `connect()`, auto-vacuum and `atlas
  compact`, Atlas's finished work going after 30 days, transactions, migrations, atomic batches
  and rebuilds, declared lifecycles, chat display flags, `messages_fts` and search queries.
- `docs/guides/engine/tasks.md`: the task runtime and action policy, protected logins, login
  cards for runs nobody watches, routine delivery, costs without dollar caps, why a task waits,
  compaction and task continuity (the call quantum, Check-ins), to-do lists.
- `docs/guides/engine/memory.md`: USER.md and MEMORY.md and their layout, a line's evidence, daily
  files and learnings, Heard, the cap and Archived memory, the memory upkeep, the memory log, the
  user's own changes on What Atlas knows, memory as "you", Your voice's file, Forget and its
  "don't relearn" markers, and how Your voice is learned.
- `docs/guides/engine/forget-everything.md`: what Forget everything clears and keeps, each table's
  fate, the requests it answered before, frozen prompts rebuilt, and its hold on new work (loops,
  one-off tasks, task pickup, jobs, Your voice).
- `docs/guides/engine/rolodex.md`: the Rolodex's folder and files (Deal pages and Topic pages
  among them, a deal's stage kept only in its company's entry), who writes pages and Rolodex
  notes, `rolodex_pages.write` and its refusals, overviews and sections, deletes and the index,
  History and undo, the page index, the rest of the engine's reads and writes (Left out, deals,
  CRM links, figures said again), the user's own addresses, words and log.md, readings, uploads,
  forgetting and forgotten marks, envelopes, the list of people to read and Touches, RULES.md
  upgrades, carry-over from the old tables, Worth and the month's worth, the Trail's reads, side
  calls and strict JSON, CRM changes kept on pages; and the two retired reading flows.
- `docs/guides/engine/config.md`: `config/models.yaml` (models, efforts, reviewer, Subagents,
  model APIs, speech), the profile's `config.yaml` (name, voice, time zone, Rolodex settings,
  prospects, Instantly, Clay, finance switches, the user's coding agents, proactivity and rounds,
  writing first, the price list, the Blitz share), secrets and the test fakes that
  stand in for each provider, the lines the engine writes, and the cloud computer's address and
  key.
- `docs/guides/engine/cloud-computer.md`: paying at a checkout, private fills, the client's
  modules, sleep and wake through the machine broker, early wake, the broker's sleeps reaching the
  engine, admission and computer costs, the month's hours and app quotas pausing work, the broker
  itself (`atlas.machines`), owed Stops, hibernation, the user's time zone on each request,
  command receipts and redelivery, fresh connections, HTTP 5xx replies and phase timings.
- `docs/guides/engine/campaigns.md`: prospect lists, company lists, Clay research runs, who is
  Left out and the refusal every send uses, the Instantly campaigns Atlas made, Stacked campaigns,
  campaign CRM activity, campaign opt-outs and `config.save_line`.
- `docs/guides/engine/files.md`: saved results, the Notepad, reading binary files
  (`integrations.file_text`: PDFs and scanned pages, Office, notebooks, email files, parser
  limits), pictures prepared for the model, the table of file kinds, saved workbook checks.
- `docs/guides/engine/skills.md`: product skills, native documents and their checks, Drive files
  and follow-up changes, Teach Atlas.
- `docs/guides/engine/connectors.md`: the nine and the four API connectors, the hosted catalog,
  native sales connections, sales-only access, Notion and Obsidian, the native connector entries,
  the apps table (a new app, every entry's fields, API routes, keys and their checks, MCP
  clients), connection upgrades, Linear and Figma, public research, hosted MCP connections.
- `docs/guides/engine/routines.md`: a routine's three stores of state and its fence, definitions,
  the user's clock and timing, suggestions, rewrites, descriptions, saving with no yes and held
  changes, routine memory and monitoring, mailbox watches and public pages, a routine's run (its
  block, first message, admission, toolset), reusing completed chat work, routines Atlas
  schedules itself, origins, occurrences and retries.
- `docs/guides/engine/coding-jobs.md`: the model relay and its tokens, coding jobs (drivers,
  repositories, pushes and pull requests, waiting and news, Stops, follow-ups, transcripts, the
  job's card, the user's Claude Code and Codex), jobs on the user's Mac, GitHub's events and its
  routines, why GitHub's words are never the user's, and what a job can reach (files, network,
  secrets, GitHub).
- `docs/guides/engine/transcripts.md`: a meeting transcript's short replies and speaker labels.
- `docs/guides/engine/briefs.md`: brief skills, morning, pre-meeting and transcript-ready
  write-ups, meetings and recordings, write-up rewrites, verdicts and CRM parts, meeting promises,
  missed runs and delivery.
- `docs/guides/engine/documents.md`: what `document.list`, `document.get` and `document.read` serve
  (brief editions, files from chats, routines and Atlas's own work), which files count, document
  reads, summaries and sources.
- `docs/guides/engine/proactive-work.md`: a Wake-up's stage, observations and their admission,
  what an event's run reads and card headings, investigations and Open items, the Decision model,
  the Round and the apps it goes over, last-step questions, card moments and expiry, notices,
  the tidy-up, withdrawing a card that waited, one run per Open item, a card's liveness, one card per
  Open item, joining and withdrawing live cards, Atlas's own work and Auto Review, capability and
  health, source references and history, source events, and first useful discovery.
- `docs/guides/engine/atlas-balance.md`: the Atlas balance ledger, Sales quotes (steps, plans,
  prices, holds, charges and settling, revisions), Atlas's own lookups and the Blitz share,
  Stackless campaigns and the footer, Atlas mailbox orders, readiness, renewals and ends, unknown
  lookup outcomes, Blitz coverage.
- `docs/guides/engine/card-valuation.md`: card financial research: requests, the financial run
  and its first message, sources and refreshes, figures, corrections and money words, a card's
  worth on its deal, totals and results shown.
- `docs/guides/engine/vault.md`: the Vault's sealing and key, entries and logins, fill references,
  generated passwords, Secure Form saves, and what memory never repeats of it.
