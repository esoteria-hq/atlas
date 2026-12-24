# Tool declarations

How a tool is registered and what it declares where it registers: the handler, its gates (`Effects`), how a run counts it, step words, results and their words, `ToolContext`, the one format and old names, merged and split tools, `ToolOutcome`, the registry's facades, `needs`, credits and files, `ends_run` (with Connect cards and AskUserQuestion) and reading arguments. Moved from `atlas/tools/AGENTS.md`.

- A tool is `registry.register(name, schema, handler, check_fn=None, needs=None)` at the bottom of
  its module (`declarations`, which keeps each tool's `Declaration`; the registry re-exports it),
  and needs no import: start imports every module in `atlas/tools/`. `schema` is
  `{"description", "parameters"}` (JSON schema; offered with `strict: false`). A handler is
  `handler(args: dict, context: ToolContext) -> str` (`tool_context`; the registry passes it on),
  run on the event loop: sync, or async
  when it waits on the network (a provider's API), so pings and other sessions go on meanwhile.
  It returns a JSON string; failures return a JSON object with `"error"` for the model to read. `"error"`
  marks the call failed for the user, and the step's one-line summary is that error or the
  result's `"message"`.
  Cloud browser, Shell and native app registrations declare `device="cloud computer"` so
  scope checks know where they execute without relying on a model's claim.

- A tool declares the gates a call goes through where it registers, in one value:
  `register(effects=Effects(scope_checked=True, review="card"))` (`declarations.Effects`, one
  field per rule, each with its own docstring: scope checked, reviewed on a card or mixed, tells
  people, makes a card, deletes for good, access change, an input on the user's computer, may run
  on the user's computer, Atlas's own private work and the calls that only read as functions of
  the arguments, the requested action's description, when Auto Review checks a call:
  `auto_review=AsItRuns("the sentence the reviewer reads", only_looks=...)` for a tool checked
  right before it runs, `only_looks` the calls, by their arguments, it leaves alone, or
  `auto_review="when its card runs"`, and whether a working call acts for the user, `acts`, true
  or a function of the arguments, with `made_or_sent` for one that keeps a promise itself,
  `acts.acts` and `acts.made_or_sent` reading them). The default `Effects()` is a tool that only
  reads. `tool_effects`' rules (`changes_something`, `held_for_review`, `makes_cards`,
  `private_work`, `on_users_computer`, `scope_checked`) and Auto Review's
  (`auto_review_calls.reviewed`, `only_looks`) read it through `declarations.effects(name)`,
  by the tool's name now (`declarations.declared_now`; `declaration` also resolves an old name); a
  reader needing a set asks `declarations.tools_where(...)`. A rule reads `declarations`, never
  the registry: `declarations` imports nothing that reads it, so the package imports it first and
  every rule imports it at the top (`pyproject.toml`'s import contract). A write
  reviewed on a card (`review="card"`) that declares no `card=` fails as it registers.

- A tool declares how a run counts its call where it registers, in one value:
  `register(in_a_run=InARun(progress=True))` (`declarations.InARun`, each field with its own
  docstring). The harness's loop guardrails (`atlas/harness/loop_guards.py`) count every call by
  its name, arguments and result: a call that acts (`Effects.acts`) or is `progress` (one that
  changes the page, the terminal, the Notepad, memory or the to-do list; a function of the
  arguments for `Computer`, whose screenshot only looks) counts as a change, every other call as a
  read whose unchanged result is no progress. A tool that polls (honest waiting) is named `…_poll`
  or `…_get_result`, or declares `honest_waiting`, so its repeats are never refused;
  `failure_tolerant` failures are diagnosis, never set aside. The harness's `speaking` reads
  `speaks` (SendToUser, ReactToMessage) and `keeps_records` (the Status line, the to-do list, Open
  items' changes, a routine with a `goal`). A tool whose call ends the run on the user declares
  what its task then waits on beside `ends_run` (`register(waits_on="answer")`, "sign-in", or a
  function of the arguments, SendToUser's widget); declaring it on a tool that never ends the run
  fails as it registers. The harness asks the registry: `in_a_run(name)`, `makes_progress`,
  `keeps_records` and `waits_on`, by the tool's name now (`registry.declared_now`).

- A tool declares its step words where it registers (`register(step=...)`, required): a verb
  (`step_verbs.Verb`, so a verb with no forms fails type checking) and what it acts on, ("check",
  "your calendar") for "Checking your calendar" / "Checked your calendar". A `Step` adds `about`,
  a function of the call's arguments for who or what where cheap (the wording helpers are
  `step_words`', such as `step_words.sent_email`). The API puts them on every step the user sees
  (`step_words.step_words`, which asks `declarations.declaration`); a name that is no tool says
  "Working on your ask", never its name.

- Quote steps show only that the card is prepared and awaits Pay and start; model guidance
  about the work after payment stays in the tool result's `after_payment`, never its visible
  `message`. Campaign plan summaries say what was saved; completed campaign actions show the connected
  action's confirmed message. Receipt IDs and evidence remain in the result without becoming
  instructions in the user's step line. Waiting and uncertain actions never claim completion.

- A result's `message` (or `error`) is shown beside its step, less any sentence naming a tool, a
  field or the LLM wiki (`shown_summary`): put instructions for the model in such a sentence, and
  say where the user acts in the app's words ("on the Connectors page"). Every word the model
  reads (descriptions, parameter descriptions, results and errors) calls the person Atlas works for "the user" (`tests/harness/test_the_user_in_model_words.py` checks the definitions);
  a Rolodex page says `user` for the user's word (`left_out.by`, an `owes` item's `who`, a CRM
  record's `owner`), as History's `by` does, so a tool's result passes those values straight
  through. The step says it to the
  user, never about them: "Ask the user to connect Slack…" shows as "Connect Slack…", "the user's
  approval" as "your approval", and a sentence telling the model to tell or ask the user, or
  calling the model "you", isn't shown. `step_words` still reads "the user" the same way, for
  results stored before the words changed. So name the user as "the user", never "they" or
  "their", which the step can't turn into "you".

- `ToolContext(session_id, memory, database, memory_writes="full", providers=None,
  cloud_computer=None, web=None, blitz=None, transcriber=None, trigger="", look_at=None, clock=…,
  tool_call_id="",
  offered=frozenset(), stopped=None, waiting=None, devices=None)`
  is what a call may use of its run; `memory` is the run's `atlas.memory.store.MemoryStore`, `database` the
  profile's connection (sync reads on the event loop, writes in `transaction`). `look_at` is the
  harness's look (`registry.Look`): `look_at(Picture(media_type, base64), question)` for Atlas's
  own screen, `rep_file=True` for the user's own picture or page; it prepares the picture for the
  model itself (its real media type read from its bytes) and raises `LookFailed`. Every run the
  user's own words
  didn't start (a wake-up, a check, a round, a routine's run, news Atlas carries into a chat's
  work; `run_kind.started_by_the_user`) is `"heard"`: its writes become
  Heard, not yet kept (`memory.heard.hear`, learned from the store's `said_now()`, the message the
  run began with) and never touch the files, each quoting its `words`: the other person's exact words, accepted only when `heard_words.read_by_the_run`
  finds them in a string value of the JSON the run read in its own or its root's session (a
  source read Atlas carried in) or in a tool's result, case, spacing and curly quotes aside, at
  least two words (never Atlas's notice of the change or an id); otherwise nothing is kept and the
  model is told to give them; a forget is refused (`store.NOT_THEIRS`,
  `docs/adr/2026-10-30-who-may-change-memory.md`), and a session first pinned for such work,
  a Subagent's of it among them, isn't offered forget or `users_word`
  (`memory.WRITE_ONLY_SCHEMA`, registered as `for_others`; `run_kind.pinned_for_the_user`).
  A run Atlas wakes in the user's chat keeps the chat's pinned tools for the prompt cache, and
  is refused a forget there. Only a `"full"` run changes a Rolodex page
  outside a reading; the others' page changes are refused (`LeaveRolodexNote` instead).
  `context.run` is the run a decision reads (`store.run_kind.Run`): its trigger and its root's,
  whose work it is (`started_by`), whether the user's own words started it, its root's session,
  whether it is a Subagent's and of which type, its toolset, and whether the call carries out a
  card the user decided. It is built from the context's own task the first time it is read, so a
  context `replace`d with another task reads that task's. The decision steps (dispatch, the
  permission gate, Auto Review's gate and reviewer, the action decision's edit and send policies
  and `run_rules`, `stacked_sales`, the sealed toolsets and financial research's fences) read it rather than the
  task's fields, its root, its origin or `reviewed_card_id`; code that needs the decided card
  itself still reads `reviewed_card_id`.
  `providers` is the `ProviderAccess` port in `atlas/tools/services.py` (the harness may not know
  integrations; the API hands it `atlas.integrations.providers.Providers`); tools reach the user's
  connections through `connected.py` (`reachable_from(context, kind)`,
  `reach_from(context, account, kind)`), which hands the run's database, providers and clock to
  `atlas.connections`
  (`docs/adr/2026-10-09-connections-in-use-are-their-own-package.md`): each connection paired
  with its provider's clients. `Reach.call(request)` runs `request(access_token)` with a token good for
  another minute (`atlas.integrations.access`: one refresh at a time per connection, across
  `atlas serve` and `atlas worker` too through `tokens.TokensLock`, a file lock beside its
  tokens, each provider's own way), and once more with a refreshed one when the provider refuses the token
  (`token_refused`: a 401, Slack's `invalid_auth` or `token_expired`); a sign-in the provider
  says is gone (`needs_reconnect`: Slack's `token_revoked`, `account_inactive`), one that can't
  be refreshed and a token still refused after a refresh mark the connection `needs_reconnect`
  with the reason, and the error names it (`priya@acme.com in Acme`) and tells the model to have
  the user reconnect. Every Slack Web API call goes through `atlas.integrations.slack.call`, whose
  `_PROBLEMS` table turns Slack's error codes into those kinds (`missing_scope` names the scope
  and says to connect the workspace again; `ratelimited` and HTTP 429 carry `Retry-After`),
  keeps Slack's error code on the error as `said`, and logs the `warning` of an answer it gave,
  never passing it on.

- Every tool takes one format
  (`docs/adr/2026-11-02-every-tool-takes-one-format.md`): named PascalCase with the verb
  first (`ReadFeed`) or one of the bare nouns `Shell`, `Read`, `Skill`, `Screenshot`, `Task`,
  `Computer`; described, saying when not to use it and what it returns; every argument described.
  The check reads the description this way: when not to use it is a sentence that
  opens "Not" ("Not for an issue's comments (ListLinearComments).") or says "not for", "don't
  use", "instead" or "prefer", naming the sibling tool to use or what this one can't do; what it
  returns is a sentence that says "returns" ("Returns the rows with their properties."), read
  from the handler, never guessed. Only descriptions taken whole that already say what
  comes back another way are excepted (`Task`, `StopSubagent`).
  A new tool is named so; renaming one registers it under its new name only, adds its old name to
  `atlas.tool_names.OLD_TOOL_NAMES` (a leaf, so the skills read it too) and names it the new way
  everywhere in the engine (toolsets, Subagent groups, effect sets, step words; a check over
  several names is an explicit name set, as `research_and_lookups.RESEARCH_SOURCES`
  is, never a prefix). `tests/tools/test_tool_format.py` checks the
  format of every registered tool, with no allow-list, that each old name reaches a registered
  tool and none is registered, and that no engine code names an old name outside the old tool names map
  (its documented exceptions are words that are also something else). Old names live only in the
  old tool names map, for what is stored: code that decides anything from a stored tool name (a card's
  payload, an Auto Review block, a permission level, a receipt, a session's history) reads it
  through `current_name`, `current_tool_call` or `old_names`. A renamed argument goes in
  `OLD_ARGUMENT_NAMES` by the tool's name now;
  dispatch, `CallDynamicTool`, a card's run and the history sent to the model
  (`openai_transport`) all read a call's arguments as the tool takes them now. An old name keeps
  working wherever one can arrive: dispatch and
  `CallDynamicTool` (and `concrete_call`, so its step is the tool's name now), a stored
  session's pinned tools (pinned again with the names now on its next run, `frozen_prompt`), a
  skill's `requires_tools`, a card made before the rename (`invoke_reviewed`), and Auto Review,
  which tells the reviewer the tool's old names (`tool_formerly_named`) so a rule saved against
  one still matches. A tool merged into one `Update…` tool keeps, by each old name, the action
  it stands for (`OLD_TOOL_ACTIONS`: `rolodex_edit` is `UpdateRolodex` with action `edit`), which
  `current_arguments` and `current_call` add to a call by that old name, so dispatch and the
  bridge are handed the name the call used, not the name now. Tools merged into one
  tool do the same (`MacReadNotes` is `MacReadNotes` with action `read`). Stored names read as the
  tools now: a card's payload as `store.approvals` loads it (its tool and that call's arguments),
  a permission level kept under the old name of Atlas's own action (`permission_levels.permissions`
  through `connector_action_words.own_action`; an app's or MCP server's action keeps its own id,
  though it is an old tool name, as GitHub's `delete_file` is), and a recorded campaign operation (`campaign_operations.recorded`), whose
  key is made with the tool's old name so it stays the same operation. App tools no longer carry
  their app as a prefix: code that picks a tool's app reads its namespace
  (`registry.namespace_of`), and a check over several tools names them in a set.

- Merged and split tools: `WriteDocument` is `document_create` and `document_edit`
  (mode edit, or a source that isn't a skill's template with no mode, edits into a new copy;
  `document_edit` stands for mode edit); `UpdateCampaign` is `campaign_plan` and
  `campaign_manage` (action create, revise, pause, resume, stop); `UpdateSkill` is `skill_save`
  and `skill_reset` (action write or delete); `session_search` splits into `SearchPastChats`
  and `ReadTranscript`; `copy_to_cloud_computer` splits into `DownloadFile` (a drive, email or
  Slack file) and `CopyToCloudComputer`'s `from` (a file the user sent, one Atlas made, one
  already on the cloud computer), told apart by the file a call names
  (`tool_names.current_tool_call`, `SPLIT_COPY`). A call in an old tool's shape still does what that tool did (`TodoWrite`'s
  `action`/`items`, `WebFetch`'s `urls`, `RequestTakeOver`'s `purpose`). A campaign route's
  tool, a Connect card's, Take over's or a loaded skill's step and a financial source's tool
  stored under an old name read as the tool now (`campaign_types`, `connect_search`,
  `task_views`, `tasks.read_skill`, `financial_evidence`).

- `ToolOutcome` lives in `tool_outcome.py`, beside how a call's output is written and read
  (`tool_error`, `invalid_arguments`, `parse_arguments`, `already`, `outcome_of`); `registry`
  re-exports them so callers keep the same tool boundary. It carries model output, user-facing success/summary, source references
  and the exact recorded model output used only by Reruns.

- The harness uses registry facades `assemble_tools`, `capability_names`, `narrow_tools` and
  `concrete_call`, plus
  `await dispatch(name, arguments, context, offered=)`, which never raises.
  `definitions` still supplies the full direct array for legacy sessions.
  `ToolContext.tool_catalog` holds pinned permitted concrete schemas. `GetDynamicTools` reads
  only that catalog; `CallDynamicTool` validates one target (`discovery.validate_call`) and
  dispatch then runs it as if the model had called it directly, so it meets the same permission
  level, Auto Review and floor. Current configuration and action scope are checked again.
  Bridged results include typed terminal connection problems; successful bounded retries do not
  become failures.

- `register(..., needs=Account("mail"))` (or `Account(None, provider="google")`, or
  `OnTheMac("apple_notes")`) says what a tool can't work without: one of the user's connections
  doing that kind of work, or a Mac on the device line with that connector on. Discovery reads it
  (`registry.needs_of`): `GetDynamicTools` marks a tool nothing the user has serves
  `not_connected`, with the accounts or Macs that do, so the model tells the user what to connect
  instead of calling it to find out; the tool stays in the pinned catalog and its handler still
  refuses for itself. A tool that works with nothing connected though its code reaches an account
  or a Mac when there is one (`EditProspectList`, the document tools) says `needs=None`, which
  `needs_of` reads as needing nothing; `tests/tools/test_discovery_availability.py` fails for a
  tool whose module reaches an account or a Mac and that says none of the three.

- `register(..., spends_credits=True)` marks a tool a call of which can cost money or credits (a
  paid research read through `Reach.research_call`, Atlas's own paid lookups, a Clay or Apollo
  spend, Tavily's web reads); `register(..., makes_file=True)` one a call of which publishes a
  file for download. Read them with `registry.spends_credits` and `registry.makes_file`, never from
  a description. `tests/tools/test_tool_costs.py` checks both against the code that charges and
  publishes, so a new paid or file-making tool that isn't marked fails there.

- `register(..., ends_run=...)`: whether a call ends the run once the round's calls are done
  (`ToolOutcome.ends_run`), with no further model call: True for every call of the tool that
  works, or a function of the call and its result (`declarations.FinishedCall`), so each tool
  says it in its own registration and `registry._ends_run` names none (SendToUser's `end_turn` or
  widget, a reaction added with `end_turn`, a Connect card made, a recording paused, a campaign
  operation left uncertain, started or waiting). Any result marked `uncertain` ends it too.
  `proactive_result.py` delivers the owning Atlas card's words (a result, a prepared action or
  a stuck reason with its fix), after which proactive work has nothing left to say.
  `RequestTakeOver` (`cloud_computer.py`) asks the user to take over the cloud computer; Hand
  back resumes the task. `ask_to_connect.py`: in a chat only, a Connect card for a connector the
  request needs or would do clearly better with, after the answer Atlas can give without it
  (refused for one the Connectors page lacks, and for one already connected unless it names the
  `account` or `workspace` the work needs and no connection reaches that already,
  `stuck_cards.connector_refusal`, `connect_cards.reaches`; any other refusal, and an app this server can't connect, lists
  the apps that can be, by provider id; whether this server offers an app is
  `connectable_apps.offered`, the one answer the card and the search give); its task waits for an answer, which connecting it or Not now
  gives (`atlas/api/connect_cards.py`). One card per connector while it waits, as the
  reconnect guard keeps it (`reconnect_guard.py`): asking again in the same chat for the same
  connector, account and workspace within 30 minutes of a card still waiting raises none and tells
  Atlas it is up, unless the user's own words since then asked to reconnect. Asked with
  `server_url` instead of `connector` (catalog first:
  `connect_by_address.py`): a hosted catalog entry at that host is the card's server (switched off
  here, a finding with no card), one of Atlas's own apps reached through MCP at that host is its
  connector's card, and any other address must pass Add a custom connector's checks
  (`integrations.custom_mcp.endpoint`) and waits on a `custom_mcp` card carrying it, named by its
  host, which only a custom MCP connection at that address settles. For an app that connects with only a key (Instantly), the
  same call's card asks for the key in the chat and its Save connects it as the Connectors page
  does (`connect_card.save_key`); the model hears only "I connected Instantly: carry on.", never
  the key. One tool, not a second: the ask, its refusals, the waiting task and the reply are the
  Connect card's. Asked with `query` instead of `connector`, it is a
  catalog search (`connectable_apps.py`): up to 10 of the apps Atlas can connect (its connectors
  and the hosted MCP catalog), ranked by `word_ranking`: an app is found by its name, its tile's
  name, its products' names ("gmail", "outlook") or the words for the kinds of work Atlas reaches
  it for (`connectable_apps._KIND_WORDS` over `reach.products_of`: "email" or "inbox" finds Google
  and Microsoft above an email finder that only mentions email), then by its line and its
  Connectors shelf or catalog category; among equal matches the ones this server offers come
  first. Its `next` says to ask which in one question widget when the user named no service and
  several available apps fit. Each match has `id`, `name`, `about` (the tile
  line, `atlas.connector_lines`), `connected` and `available` (`yes`/`no`; one switched off for the
  profile or that this server can't connect says `reason: "not available in this build"`, never
  hidden), a hosted one with `connects_on` its Connectors tile; no card, and the run carries on
  (`ends_run` is false for a search, and the newest-ask queries in `connect_cards` and
  `notifications` skip it, all by one definition, `store.connect_search`). `ask_user_question.py` (`AskUserQuestion`): 1 to 3 questions, each with an answer kind: a `choice` of 2 to 4 options, or
  `text` or `file` with none (a question naming no kind is a choice with options, text
  without; `questions_asked` checks the shape, and
  the API reads the questions it sends the user with it), Hermes's `clarify` without its waiting,
  so a run never holds an execution open waiting for the user. Chat accepts choice, text and file questions together. It ends the run. A chat has no AskUserQuestion: its question is a SendToUser widget (one question, 1 to 6 options with `label`, `value`, `style`; `multiSelect`, `allowCustom`, `dismissOnMoveOn`), the last call, which ends the turn; `store.question_steps` reads both, and a step stored as `ask_user`, alike, and an old `ask_user` call reads as a widget (`tool_names.ASKED_AS_A_WIDGET`) (docs/adr/2026-11-02-a-question-goes-last-and-ends-the-turn.md). Exact answers are fenced by task, question and current user direction;
  its description has Atlas give the likely answers as options
  rather than "for example: A, B or C". The asking tools' descriptions and results speak of "the
  user" (`step_words` says "the user" to the user as "you", as it does "the user"). From Compose,
  `RunAppAction` refuses an action that changes the app, spends credits or emails people, and
  `campaign_crm_contacts` refuses adding a campaign's CRM contacts, each as "Not run: …" with
  nothing changed and Atlas's chat as the way to it.

- `arguments.py` reads arguments the way the model sends them (`text` trimmed, `exact_text` as
  sent, `addresses` for a list that may come as one string, `recipients` for a To, Cc, Bcc or
  guest list, which also splits an entry joining people with "," or ";" as the floor counts
  them, `count`, `whole_number`, `flag`, `moment`: a day or time in the user's timezone); use it
  rather than reading `args` by hand. `wording.counted` words a count ("1 page",
  "3 pages").

- **Descriptions and error text for the model:** Write each tool description concisely in the
  model-facing pattern: what the tool does, what it returns, which neighbouring tool supplies any
  required IDs, what to call next, and when a safer tool fits. Aim to keep each tool's serialized
  schema (description plus parameters) under `4,000` characters (`tests/tools/test_tool_schema_hygiene.py`
  flags oversized schemas and pins chat's eager tool payload), keeping every required field and
  validation intact. Every `tool_error` message says what happened, whether to retry, and what to
  do instead so the model does not burn extra turns retrying a failing call.
