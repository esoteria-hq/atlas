# atlas/tools/ and atlas/approvals/

The rules every change to a tool keeps, then a map: one line per topic, naming the file that holds
its detail. Read the rules before you touch any tool, and open the topic's file before you change
that topic.

## How a card is decided

`AGENTS.md` at the repo root ("When a card comes, and when it doesn't") is the rule for when a
card comes. These are the rest:

- The action decision (`atlas/tools/action_decision/`,
  `docs/adr/2026-11-05-one-action-decision-answers-two-questions.md`) is the one place whether a
  call runs, waits on a card, is refused or asks is decided. Dispatch asks it once and acts on the
  answer; `_dispatch_concrete` holds no rule of its own, and between the answer and the call it
  only parks a run of Atlas's own work behind other work on the Open item or thread the bound
  call names (`docs/adr/2026-11-15-one-run-per-open-item.md`).
- The user decides a pending card by a click, or a spoken "approve" through Compose in Atlas's
  window. A click-only card (money or credits, an "Add rule?" card) takes only a click, and the
  engine refuses a spoken approve on it. A spoken approve or dismiss acts only on a lit card (lit
  as the user arrived, opened by them, or drafted by that Compose press), and the first three
  spoken approvals of each kind ask to confirm; clicks and typed yeses are never confirmed or
  counted (`approvals/spoken_approval.py`,
  `docs/adr/2026-11-16-a-spoken-yes-needs-a-lit-card-and-first-three-confirmation.md`). In the capsule, a spoken approve or dismiss decides only
  the card that press drafted: on the card "what needs me?" brings up, the desktop refuses both
  ("This one needs a click."), the card stays as it was, and only a click or a spoken "not now"
  decides it.
- A card raised in a chat stays in that chat and follows Grok Bot's card workflow: a draft's Send,
  or a decision on a held action, wakes Atlas there to reply through SendToUser (a wake that ends
  on words alone is reminded once, `atlas/harness/undelivered_reply.py`; a card group's one press
  wakes it once, when every card the press decided has its outcome, `atlas/api/group_presses.py`). A held
  action holds the chat's turn and is cancelled by the user's next message
  (`docs/adr/2026-10-30-chat-cards-follow-grok-bots-card-workflow.md`).
- Ask only for a missing blocking decision or permission, after permitted retrieval and
  unaffected preparation.
- For a sign-in, type a password or code the user sent in this chat privately on its site
  (`FillSentValue`; the engine finds it in their words first and masks it after), else fill a
  login saved in the Vault by its fill references (`FillVaultLogin`; the model never sees a value;
  on a website the login isn't saved for, the user's click allows it first), else ask for the
  values in a Secure Form (`RequestUserForm`; they go straight into the page), else give the user
  Take over and resume only after explicit Hand back. Keep credentials
  private. How each fills: `docs/guides/tools/vault.md`, `docs/guides/tools/secure-form.md`.

These rules in full, with the floor and Auto Review as this guide first held them:
`docs/guides/tools/action-decision.md`.

## Writing a handler

- A tool is `registry.register(...)` at the bottom of its module, and needs no import: start
  imports every module in `atlas/tools/`. Its handler is `handler(args, context) -> str`, run on
  the event loop: async when it waits on the network, so other sessions go on meanwhile. It returns
  a JSON string, and a JSON object with `"error"` when it failed; the step's one line is that
  error or the result's `"message"`.
- A call reaches its run only through `ToolContext` (`tool_context`). Add a field there when a tool
  needs more of the run. `context.offered` names the tools the session was offered, so a result
  never points at a tool the session lacks.
- Reach the user's connections through `connected.py` and `atlas.connections`, never a provider's
  client, and never ask which provider an account is: each connection carries its provider's
  clients, and a new operation is a method on its kind's protocol there, written once per
  provider. `Reach.call` runs once more with a refreshed token when the provider refuses one, and
  marks a sign-in that is gone, can't be refreshed or is still refused `needs_reconnect`; every
  Slack Web API call goes through `atlas.integrations.slack.call`, whose `_PROBLEMS` turns Slack's
  error codes into those kinds.
- Read arguments with `arguments.py` (`text`, `exact_text`, `count`, `flag`, `moment` in the
  user's timezone), not from `args` by hand.
- The web tools and the browser label every result holding a page's text, a picture's answer or
  tab titles (`untrusted.FROM_THE_WEB`), and `Read`, `SearchFiles` and `EditFile` every result
  holding a file's words (`FROM_OTHERS`).
- A result that carries a credential passes through `text_security.redact` before it is kept or
  sent.
- A tool that makes a card for the user returns `proposes(ProposedCard(card.id), result)`. Which
  card a call proposed is that typed value, never read from its result's words.
- Every provider retry rechecks the task's ownership and authority. A send cut off midway is
  uncertain: it pauses the task for reconciliation and is never repeated automatically. A result
  for an action that waits or is uncertain never claims it is done.
- `check_fn` answers "is this configured?" (credentials present). Per-run state stays out of it.
- The pattern source is Hermes: `tools/AGENTS.md`, `tools/registry.py`, `toolsets.py`.

## Declaring a tool

A tool's facts are declared where it registers, and code reads them from the registry
(`registry.effects`, `registry.spends_credits`, `registry.needs_of`) or the run's kind
(`context.run.kind`), never from a tool's name, its description or a result's words. A check over
several tools names them in an explicit set, never by a prefix.

## A new tool's checklist

In order. Each step says what fails when it is skipped, or "no check" where only review holds it.
Each field in full: `docs/guides/tools/tool-declaration.md`. Why a new tool is a file and a line in
its Subagent group: `docs/adr/2026-11-14-tools-are-found-by-folder.md`.

1. A module in `atlas/tools/` itself. A tool file in a subfolder, or a second tool registering a
   taken name, stops the start (`tests/tools/test_tools_found_by_folder.py`).
2. A name in PascalCase, or one of `Shell`, `Read`, `Skill`, `Screenshot`, `Task`, `Computer`; a
   description saying when not to use it and what it returns; every argument described
   (`tests/tools/test_tool_format.py`). The verb first (`ReadFeed`): no check.
3. `namespace=`: `atlas`, its app's (`slack`, `google`, …), `research` or `atlas-data`. Type
   checking fails a missing or unknown one.
4. `step=`: a `step_verbs.Verb` and what it acts on. Type checking fails an unknown verb or none.
5. `effects=Effects(...)`, the gates a call goes through (`Effects()` only reads). `register`
   refuses `review="card"` with no `card=`.
6. `needs=Account(...)` or `OnTheMac(...)` for a tool that reaches an account or a Mac
   (`tests/tools/test_discovery_availability.py`). With an `Account`, `row=` on its Connectors page
   (`row=None` for no action of its own; `register` refuses a tool with no `row=`), and `target=`
   when the call's account isn't the one its arguments name (`NAMED_ACCOUNT`, the default).
7. A send whose draft card Drafts off skips: `drafts=Drafts(card=..., called=...)` with its row.
   The floor keeps its card for more than 10 people, an email entry that isn't one address,
   attachments, private file links (with a scheme or none, and shortened links), a campaign's
   footer or a whole-channel mention (`floor.send_clear`). A tool taking `body` beside
   `attachments` writes a message, so dispatch refuses a call whose words say a file goes with it
   when none does (`attachment_claims.py`), before any card or draft.
8. A tool that makes a card: `Effects(makes_card=True)` gives it the `heading` input, and in work
   the user's own words didn't start the `quiet` input that brings its card with no ring
   (`card_arrival`), unless the floor keeps its every card (`floor.kept_effect`); neither reaches the handler (`tests/tools/test_card_heading_input.py`).
   A run that isn't Atlas's own work (a routine's run, a check finishing the user's request) is
   offered no `quiet` at all, PublishResultCard's and AskUserQuestion's own included
   (`frozen_prompt.on_the_line`). A tool that reaches people says
   `action_words.REACHES_PEOPLE` of its card; DraftExternalMessage and the direct sends say
   `action_words.SENT_DIRECTLY`, the accepted campaign quote exception included: no check.
9. `spends_credits=True` for a call that can cost money or credits, `makes_file=True` for one that
   publishes a file (`tests/tools/test_tool_costs.py`). A research, enrichment or campaign tool
   that can spend the user's credits says `action_words.USES_CREDITS`: no check.
10. `ends_run` and `waits_on` for a call that ends the run on the user (`register` refuses
    `waits_on` on a tool that never ends it); `in_a_run=` for how the loop counts the call.
    `open_items=` for a tool whose call names an Open item by id (reads, cites, writes it, or
    joins or withdraws a card of it): dispatch holds the item for Atlas's own work and parks the
    run while other work is at work on it (`store.open_item_runs.touch`): no check that a tool
    naming one declares it. `in_thread=` for a tool whose call acts in a conversation (a reply
    drafted, sent or saved in an email or Slack thread), named as that app's change names its
    thread: dispatch holds it the same way once the call is bound to its account; no check.
11. A toolset in `atlas/tools/toolsets.py` names it, or no run is offered it; its description names
    only tools that toolset offers: no check (`docs/guides/tools/toolsets.md`).
12. A group in `atlas/tools/subagent_types.py`: `_WORK` for executor and knowledgeWork, else the
    group whose reason withholds it (`tests/tools/test_subagent_manifests.py`).
13. Task words in `discovery_tools._TASK_WORDS` when a request would miss it;
    `tests/tools/test_tool_search.py` holds the requests that must find their tool in the first
    three: no check that a new tool is among them.

A rename registers the new name only, adds the old one to `atlas.tool_names.OLD_TOOL_NAMES` and
names it the new way everywhere in the engine: no check.

## Words the model and the user read

- A result's `message` (or `error`) is shown beside its step, less any sentence naming a tool, a
  field or the LLM wiki (`shown_summary`). Put instructions for the model in such a sentence, and
  say where the user acts in the app's words ("on the Connectors page").
- Every word the model reads (descriptions, parameter descriptions, results and errors) calls the
  person Atlas works for "the user" (`tests/harness/test_the_user_in_model_words.py` checks the
  definitions). Write "the user", never "they" or "their", which the step can't turn into "you".

## Map

Each topic's detail, moved from this guide unchanged. A tool's topic is the file its module or
GLOSSARY word names: `rg -l '<name>' docs/guides/tools`, by the tool's name or its module's, finds
it. A tool found by neither has no detail beyond its module's docstring.

- `docs/guides/tools/action-decision.md`: the action decision and cards: the card rules in full,
  card headings, a Subagent's cards, typed proposals, sends that go now, a typed "send it",
  requested actions and credits, receipts.
- `docs/guides/tools/auto-review.md`: permission levels, how a call finds its account, Auto Review
  and the "Add rule?" card.
- `docs/guides/tools/tool-declaration.md`: registering a tool: the handler, `Effects`, run counts,
  step words, results, `ToolContext`, the one format and old names, `ToolOutcome`, `needs`,
  credits, `ends_run` (with Connect cards and AskUserQuestion), arguments.
- `docs/guides/tools/toolsets.md`: namespaces, GetDynamicTools and CallDynamicTool, the tools sent
  with every request, the word search, the capability line, run kinds and toolsets.
- `docs/guides/tools/send-to-user.md`: SendToUser, ReadTrail, SetStatus, ReactToMessage, info cards
  and a chat's questions.
- `docs/guides/tools/subagents.md`: the Subagent tools and types, reports, the to-do list.
- `docs/guides/tools/connectors.md`: connector guides and instructions, provider clients and their
  limits, credentials in results, Google and Microsoft methods, Notion, Obsidian, Linear, Figma,
  connector status, custom MCP connectors.
- `docs/guides/tools/email.md`: searching and reading mail.
- `docs/guides/tools/slack.md`: Slack's search, reads, and changes after a send.
- `docs/guides/tools/calendar.md`: the calendar tools and meeting transcripts.
- `docs/guides/tools/app-map.md`: ReadUiMap, and how a busy provider is waited on.
- `docs/guides/tools/rolodex.md`: the Rolodex's page tools (person, company, group, deal and topic
  pages), notes, log and reading.
- `docs/guides/tools/crm.md`: EditCrmRecord.
- `docs/guides/tools/memory.md`: UpdateMemory, RecallMemory, a fact the user wrote, past chats,
  Glances.
- `docs/guides/tools/files.md`: files a tool reads or carries: message files, connected drives,
  card files, the file shape, copies, saved results, the file tools, the Notepad.
- `docs/guides/tools/published-files.md`: files Atlas makes: PublishFile, Docs, Drive files and
  follow-up changes to them.
- `docs/guides/tools/canvas.md`: Canvases, their data and pictures.
- `docs/guides/tools/mac.md`: apps and files on the user's Mac.
- `docs/guides/tools/cloud-computer.md`: the cloud computer's browser, Shell and screen tools.
- `docs/guides/tools/prospect-lists.md`: prospect lists and Clay research.
- `docs/guides/tools/sales-quote.md`: Sales quotes, mailbox renewal and Atlas's own lookups.
- `docs/guides/tools/apps-table.md`: SearchAppActions and RunAppAction, sales-only access.
- `docs/guides/tools/github.md`: GitHub's checkout and its MCP server.
- `docs/guides/tools/campaigns.md`: Instantly, campaigns, Stacked workflows, opt-outs.
- `docs/guides/tools/web-research.md`: WebSearch, WebFetch, public research, others' words.
- `docs/guides/tools/money.md`: finance apps, card purchases, financial research.
- `docs/guides/tools/routines.md`: UpdateRoutine, routine memory, briefs, routines Atlas schedules.
- `docs/guides/tools/skills.md`: Skill, UpdateSkill and RunSkillHelper.
- `docs/guides/tools/proactive-work.md`: writing first, Open items, Atlas's own cards and work,
  proactive questions, initial discovery.
- `docs/guides/tools/vault.md`: the Vault's tools, sign-ups, the sign-in order, how FillVaultLogin
  fills a login, a password manager.
- `docs/guides/tools/secure-form.md`: RequestSecret, the Secure Form, login cards, EnterSignInCode.

## Keeping this guide

A topic's detail goes in its file, never here; a new topic is a new file in `docs/guides/tools/`
with a line in the map. `scripts/check_docs.py` fails a topic file no guide names and a pointer
outside `.scratch/` to one that doesn't exist. This guide and each topic file are capped at 10,000
words (`scripts/check_changes.py`); a topic file past it splits by topic. Why a guide holds only
rules and a map: `docs/adr/2026-11-14-a-guide-holds-rules-and-a-map.md`. Where a guide's words go:
`CODING_STANDARDS.md`, Definition of done, item 4.
