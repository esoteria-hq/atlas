# atlas/api/: what the desktop talks to

A map of this area's topic files.

## Map

- `docs/guides/api/contracts.md`: contract models and the generator, methods and handlers, profile
  events and `pages.changed`, HTTP routes and the `/ws` dispatch, the user's own methods and
  Forget everything, the token on sockets, request keys, invalid params.
- `docs/guides/api/sessions.md`: the turn state, live and stored sessions, message files,
  `prompt.submit`, corrections, `on_screen`, Stop, history, SendToUser and the Status line, the
  event vocabulary, replay.
- `docs/guides/api/compose.md`: `compose.submit` and `compose.app_act`.
- `docs/guides/api/screen.md`: `screen.open`, the Screen's socket, Screen requests and Hand back.
- `docs/guides/api/devices.md`: the Mac route, a Device's line, dictation, reading coverage.
- `docs/guides/api/rolodex.md`: the Rolodex's pages and methods, `rolodex.changed`, its readings.
- `docs/guides/api/engine-work.md`: `create_app` and shutdown, compatibility, crash reports, the
  engine's own work, background loops, one-off tasks, `atlas serve`.
- `docs/guides/api/auto-review.md`: Settings → Auto-review, the "Add rule?" and Auto Review cards,
  permission levels and draft modes, `auto_review.numbers`.
- `docs/guides/api/memory.md`: What Atlas knows: its reads, edits, Forget and markers.
- `docs/guides/api/trail.md`: What Atlas did: `trail.list`, seen rows, dismissed cards.
- `docs/guides/api/approval-cards.md`: one reply card per thread, review cards and their kinds on
  the wire, Launch and Finance cards, card reliability.
- `docs/guides/api/money.md`: `worth.tally` and `financial.summary`.
- `docs/guides/api/prospect-lists.md`: `prospect_list.list` and `prospect_list.rows`, the lists
  Atlas fills as Sales' list view reads them.
- `docs/guides/api/atlas-balance.md`: the Atlas balance (Stackless) and `balance.read`, Sales
  quotes, the business address, retained campaigns.
- `docs/guides/api/connections.md`: sign-ins and keys, the Connectors page, switched-off apps, API
  connectors, hosted MCP and MCP App cards, GitHub, Notion, Obsidian, Linear, Figma, public
  research.
- `docs/guides/api/calendar.md`: the calendar's methods, recordings, page asks.
- `docs/guides/api/published-files.md`: `artifact` reads, Drive files, Canvas sources, shares.
- `docs/guides/api/routines.md`: routine configuration, suggestions, memory, teaching, automatic
  routines, event routines and custom workflows, Routine Delete.
- `docs/guides/api/briefs.md`: brief workflows, post-meeting admission, page suggestions and
  their ground (`page.suggest`), the day's starters (`starters.today`), and the suggestions shown
  and picked (`suggestion.shown`, `suggestion.picked`).
- `docs/guides/api/tasks.md`: the task runtime's specs, compaction, to-do lists, `task.answer`.
- `docs/guides/api/rounds.md`: Rounds, the upkeep before each, how an Open item's check is
  scheduled, and `open_item.list`.
- `docs/guides/api/source-observation.md`: source families, `source.list` and its health, Stuck
  cards and lost access, connection assessment, Slack callbacks, `InstantSources`, source
  recovery, first discovery.
- `docs/guides/api/card-attention.md`: `execution.attention` (Not now, Dismiss, tracking) and an
  `ExecutionCard`'s evidence.
- `docs/guides/api/vault.md`: Settings › Vault and Settings › Secrets.
- `docs/guides/api/skill-review.md`: the weekly skill review.
- `docs/guides/api/bringing.md`: Settings' What Atlas brings you: the Level, writing first's
  hours and number, standing checks, Preferences and lessons on one page.
