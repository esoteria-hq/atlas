# atlas/tools/ and atlas/approvals/

The rules every change to a tool keeps, then a map: one line per topic, naming the file that holds
its detail. Read the rules before you touch any tool, and open the topic's file before you change
that topic.

## How a card is decided

When a card comes is `docs/guides/tools/action-decision.md` ("Cards: the full rules"). These are
the rules every tool change keeps:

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
- A card raised in a chat stays in that chat: a draft's Send,
  or a decision on a held action, wakes Atlas there to reply through SendToUser (a wake that ends
  on words alone is reminded once, `atlas/harness/undelivered_reply.py`; a card group's one press
  wakes it once, when every card the press decided has its outcome, `atlas/api/group_presses.py`). A held
  action holds the chat's turn and is cancelled by the user's next message
  (`docs/adr/2026-10-30-chat-cards-follow-one-card-workflow.md`).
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

- A handler runs on the event loop: async when it waits on the network, so other sessions go on
  meanwhile.
- Reach the user's connections through `connected.py` and `atlas.connections`, never a provider's
  client, and never ask which provider an account is: each connection carries its provider's
  clients, and a new operation is a method on its kind's protocol there, written once per
  provider.
- Read arguments with `arguments.py` (`text`, `exact_text`, `count`, `flag`, `moment` in the
  user's timezone), not from `args` by hand.
- Every result of a tool whose results hold words others wrote is labelled `untrusted` in its
  `atlas_source` by the evidence wrapper (`registry.from_others`, `tests/tools/test_others_words.py`):
  every app's, the web's and the computers' tools by their namespace, an Atlas tool that reads
  others' words by `register(from_others=True)`. The same declaration decides whether a chat has
  read outside content, which brings an Always allow send to Auto Review (`outside_content`).
  The web tools and the browser also label a page's text (`untrusted.FROM_THE_WEB`).
- Every provider retry rechecks the task's ownership and authority. A send cut off midway is
  uncertain: it pauses the task for reconciliation and is never repeated automatically. A result
  for an action that waits or is uncertain never claims it is done.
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

1. The verb first in its name (`ReadFeed`): no check.
2. `target=` when the call's account isn't the one its arguments name (`NAMED_ACCOUNT`, the
   default): no check.
3. A tool taking `body` beside `attachments` writes a message, so dispatch refuses a call whose
   words say a file goes with it when none does (`attachment_claims.py`), before any card or
   draft.
4. A tool that makes a card: `Effects(makes_card=True)` gives it the `heading` input, and in work
   the user's own words didn't start the `quiet` input that brings its card with no ring
   (`card_arrival`), unless the floor keeps its every card (`floor.kept_effect`); neither reaches
   the handler (`tests/tools/test_card_heading_input.py`). A run that isn't Atlas's own work (a
   routine's run, a check finishing the user's request) is offered no `quiet` at all,
   PublishResultCard's and AskUserQuestion's own included (`frozen_prompt.on_the_line`).
5. An Atlas tool whose results hold words others wrote (a file, a message, a Subagent's report,
   bought data) says `from_others=True`: no check that a new one does.
6. `open_items=` for a tool whose call names an Open item by id (reads, cites, writes it, or
   joins or withdraws a card of it): dispatch holds the item for Atlas's own work and parks the
   run while other work is at work on it (`store.open_item_runs.touch`): no check that a tool
   naming one declares it. `in_thread=` for a tool whose call acts in a conversation (a reply
   drafted, sent or saved in an email or Slack thread), named as that app's change names its
   thread: dispatch holds it the same way once the call is bound to its account; no check.
7. Its description names only tools each toolset that lists it offers: no check
   (`docs/guides/tools/toolsets.md`).
8. Task words in `discovery_tools._TASK_WORDS` when a request would miss it;
   `tests/tools/test_tool_search.py` holds the requests that must find their tool in the first
   three: no check that a new tool is among them.

## Words the model and the user read

- Put instructions for the model in a result's sentence that names a tool or a field, which the
  step beside it leaves out, and say where the user acts in the app's words ("on the Connectors
  page").
- Write "the user", never "they" or "their", which the step can't turn into "you".

## Map

Each topic's detail, moved from this guide unchanged. A tool's topic is the file its module
names: `rg -l '<name>' docs/guides/tools`, by the tool's name or its module's, finds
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

Why a guide holds only rules and a map: `docs/adr/2026-11-14-a-guide-holds-rules-and-a-map.md`.
Where a guide's words go: the message `scripts/check_changes.py` gives a guide over its limit.
