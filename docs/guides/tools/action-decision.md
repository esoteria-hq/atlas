# The action decision and cards

How a call is decided and how its card is made, kept and carried out: the card rules in full, card headings, a Subagent's cards, typed card proposals, sends that go now, a typed "send it", requested actions and credits, receipts and writes reviewed on a card. Moved from `atlas/tools/AGENTS.md`, which keeps the rules every tool change needs.

## Cards: the full rules

These are the rules for when a card comes, and the rest of how a card is decided.
The user's request authorizes ordinary work. Permitted research, navigation and private
preparation proceed directly. Supported requested reversible edits to notes/files, CRM,
shared documents, issues and private calendar entries execute within checked scope. Anything
else that changes something follows the user's Auto Review rules, the account's permission
level and Auto Review, which blocks only what nobody asked for and turns a block into a card:
an email or Slack message gets its draft card unless the user said not to show it, a rule
covers it or the account has Drafts off; a text keeps its card unless the user allowed that
recipient or turned on Text anyone without asking (one person, iMessage, words alone; see the
2026-11-03 amendment in `docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md`).
The floor is the one fixed rule, in code: money and
purchases (Approve plus the user's passkey; a Link purchase is approved in Link), destructive
deletes (not on the cloud computer, Atlas's own workspace, where a delete is Auto Reviewed
like `rm`), access changes, and sends to many people or carrying an attachment or a private-file
link keep their card or refusal. Unknown generic effects remain conservative. The user decides a
pending card by a click, or a spoken "approve" through Compose in Atlas's window; a
click-only card (money or credits, an "Add rule?" card) takes only a click, and the engine
refuses a spoken approve on it. In the capsule, a spoken approve or dismiss decides only the
card that press drafted: on the card "what needs me?" brings up, the desktop refuses both ("This
one needs a click."), the card stays as it was, and only a click or a spoken "not now" decides
it. A card raised in a chat stays in that chat:
a draft's Send, or a decision on a held action, wakes Atlas there to reply
through SendToUser (a wake that ends on words alone is reminded once, `harness/undelivered_reply.py`;
a card group's one press wakes it once, when every card the press decided has its outcome,
`api/group_presses.py`); a held action holds the chat's turn and is cancelled by the user's next message
(`docs/adr/2026-10-30-chat-cards-follow-one-card-workflow.md`). Ask only for a missing
blocking decision or permission after permitted retrieval and unaffected preparation. For sign-ins, fill a
login saved in the Vault by its fill references (`FillVaultLogin`; the model never sees a value;
on a website the login isn't saved for, the user's click allows it first), else ask for the values in a Secure Form (`RequestUserForm`; they go straight into the page),
else give the user Take over and resume only after explicit Hand back; keep credentials private.

Current task/approval/computer behavior is defined by `docs/specs/2026-10-10-atlas-task-runtime.md`
and `.scratch/cloud-computer-reliability/spec.md`. The controlling action policy is
`docs/specs/2026-10-15-requested-work-autonomy.md`: supported requested reversible edits run
within checked scope, as do permitted research/navigation and private preparation. Other
effects follow the user's Auto Review rules, the account's permission level
(`permission_gate.py`) and Auto Review (`auto_review_gate.py`, `action_decision/sends.py`); a block becomes
the action's card. The floor (`action_decision/floor.py`, `atlas/approvals/spend_approval.py`) keeps money,
destructive deletes, access changes and wide or file-carrying sends on their card or refusal
whatever a rule says; unknown effects stay conservative. Connected research credits may execute
within scope. See `docs/adr/2026-10-15-requests-authorize-ordinary-work.md` and
`docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md`. Protected login requires
explicit Take over and Hand back. Durable tasks and general subagents operate independently of a
Device. Routine configuration and execution delivery also follow
`docs/specs/2026-10-11-routine-chat-and-results.md`: user-accepted configuration and durable
routine results/questions on Approvals.

- A tool that makes a card the user decides declares it (`Effects.makes_card`, or ends in
  `_api_call`, or is a write the user reviews, `review="card"`): `definitions` offers it a `heading` input (`tool_effects.HEADING`, the card's first
  line), dispatch takes `heading` out before the handler sees it, and once the call made its
  cards `tools.card_headings.give_heading` keeps it on each as `store.card_headings.checked`
  allows against the card and the chat
  (`docs/adr/2026-10-14-card-headings-are-written-by-atlas-and-checked.md`).
  `tests/tools/test_card_heading_input.py` fails when a module that makes a card has no tool
  that takes one.

- A card a Subagent proposes never waits for the user as its own: every proposed card passes the
  action decision when it is made (`actions.apply_proposed`, `action_decision.when_a_card_is_made`),
  whose rule for a Subagent's run is written once (`action_decision.run_rules`: `drafts_only`,
  `sends_its_own`, `withheld`). Three cards do wait for the user in its root's chat: the Auto
  Review card of a call of its own whose review failed or that it retried asking for approval
  (`auto_review_gate._card`, `payload.in_run`: Allow wakes it to make that call again), the app
  permission card of a userComputerUse Subagent's first use of an app (`mac_app_permission`),
  and a computerUse Subagent's website send the floor keeps (`WaitsInParentChat`). A Round's
  Subagents bring none (`run_rules.brings_no_card`). Supported ordinary edits go at once under
  narrowed inherited scope (`action_decision.edits`); other eligible sales effects (a CRM change, an app's free change)
  run through Stacked verification. Its sends, launches and spends (`email.send`,
  `instantly.send`, `app.launch`, `credits.spend`) never do (their `KindFacts.kept_from_subagents`,
  `atlas.card_kinds`, read by `stacked_sales.eligible`): Subagents draft and Atlas sends.
  An effect requiring user review is withdrawn and reported as an exact draft to the parent.
  Withdrawal dismisses it, decided by nobody, and
  releases what it held (a parked page, a spend request); `card_lists.proposed_by` never
  publishes a Subagent's dismissed card. The Subagent gets its exact draft with `not_run: true`.

- A call that only prepares the card the user decides always runs. Every card tool takes
  `heading` (`added_fields.offered_parameters`). A call waits on its card when it must be reviewed
  (`ToolContext.review_required`: the action is on Needs approval, or a website input presses a
  button reading as a send, `action_context`), read only through `action_decision.levels`
  (`waits_on_its_card`; `needs_approval` for the level itself) by the edit and send policies,
  `stacked_sales.decide`, `any_product`'s direct edits, `apps_api`'s record names, `custom_mcp`'s
  card and `tool_effects.held_for_review`,
  which holds a tool whose effect depends on what it does (`review="mixed"`) on its card. Reads never
  ask. There is no `review_first` and no review group (retired,
  `.scratch/approvals-auto-review/issues/08`): a user who asks to see an edit first is shown it in
  the reply. Outbound communication, launches and enrollment retain their specific action cards in the
  parent; no Stacked execution exception sends them. Subagents are not offered `AskUserQuestion`
  (`docs/adr/2026-10-14-subagents-report-to-the-agent-that-assigned-them.md`) or `RequestTakeOver`:
  a computerUse Subagent reports a human step blocked and the run that started it hands the user
  the screen (`docs/adr/2026-11-19-the-chat-hands-the-user-the-screen.md`).

- The action decision (`action_decision/`;
  `docs/adr/2026-11-05-one-action-decision-answers-two-questions.md`)
  is the one place whether a call runs, waits on a card, is refused or asks is decided. It
  answers two questions with one `decision.Decision` type, sharing its rule tables (`run_rules`
  for the run's kind, read from `ToolContext.run`; `levels` for Needs approval; `floor`; the send
  policy `sends`; the edit policy `edits`), and asks the reviewer through its port. Its first
  question decides each call before it runs:
  `before_a_call.decide_call` applies its rules in order (financial research's fence, the
  campaign boundary, a write-up that may not change the CRM (`write_up_crm`: a brief run given no
  EditCrmRecord, the write-up's switch off or a rewrite, has its CRM change actions through
  RunAppAction refused too, and any write-up run a CRM change naming someone whose change already
  waits on the user's card, `write_up_crm.waiting_people`), a coding job's folder
  (`coding_job_folders`), a money app reached in the hourly round's work or work it started that the user hasn't made theirs
  (`unasked_money`: any tool declaring `Account("finance")` and `OpenUrl` on a money app's site;
  `docs/adr/2026-11-18-the-round-never-reads-money-apps.md`), the permission level with `denied` and `locked`, the Mac app permission, a
  repeat, the scope check on live evidence, held for review or Needs approval, and Auto Review
  as it runs under the floor's command checks) and answers one `decision.Decision`: `RunsNow`
  (the context its handler runs in, bound to its account with its target and evidence, and what
  let it go), `Held` (its review prepares its card), `WaitsOnCard` (an Auto Review, floor or Mac
  app card, which one), `Repeats`, `Refused` (today's error category) or `LeftToCheck` (a Round).
  Dispatch asks it once and acts on the answer; `_dispatch_concrete` holds no rule. The floor
  (`floor`), the scope check (`scope`) and the level gate's install point (`levels`) live in
  it. Its rules are tested at its interface with in-memory SQLite and the scripted reviewer
  (`tests/tools/test_before_a_call.py`).

- The action decision's second question, when a call's card is made
  (`when_a_card_is_made.decide_card`, asked through the run's desk, `actions.apply_proposed`, on
  the card the handler or its review proposed): the card is this step's and its task still owns the run;
  work the user's own words didn't start (`Run.users_words`) doesn't propose again a reply the user
  dismissed or saved to their mailbox's Drafts (`dismissed_repeats.repeats`, which says which as
  `card_outcomes` reads the earlier card: the same account, thread and people, answering the same
  email, however long ago; a newer email on the thread is news, a new email with no thread is
  never held, and Atlas withdrawing a card is no decision of the user's): it is `Refused`, told
  that the user dismissed it or that it waits in their Drafts (`dismissed_before`), and
  forgotten unseen (`Withdraws(unseen=True)`, so not even Action updates lists it) before anything
  could let it go, Drafts off and an Allow rule included; nor does it make again a send it already
  made, for every kind that reaches people with a card (`send_repeats.repeats`: the same kind and
  account, the same people or place, thread and words, answering the same message, as Atlas
  proposed it or as it went, still waiting or gone in the last day; a failed or dismissed one is
  no repeat; a held tool action compares its tool and arguments; what a reply answers is the
  newest message from someone else, never the user's own, for an email by its id, for a text as
  the Mac reads the conversation (`answers`; the card still shows `replying_to`, empty once the
  user answered), for a top-level Slack message in a DM the newest Atlas was told of there by its
  own Slack time, `observations.newest_slack_message`, and for a channel post nothing; the user's
  Run now repeats nothing, and a run of a routine never repeats a send another run of the same
  routine made, whoever made it and whatever started the run; a run whose routine is gone is
  compared like any work): it answers
  `Repeats` naming that card and its status (`tool_outcome.already_sent`, which the step keeps)
  and is forgotten unseen, kept on that card as not made again (`store.sends_not_made_again`,
  which its row in What Atlas did says), so a second run's text, Slack DM or invite neither goes
  again nor waits on a second card; it goes at
  once (`at_once`: the send policy `sends.goes_now` for a card reaching people, else the edit
  policy `edits.waits`, then `auto_review_gate.as_its_card_runs`) under the task's authority; a
  Round's work brings no card (`run_rules.brings_no_card`, its root's kind, `Run.root_kind`: its Subagents'
  cards go back as their drafts, and none waits in the Round's session); a computerUse Subagent's website send waits in its parent's chat or goes
  back to its report; Stacked execution (`stacked_sales.decide`); a Subagent's card goes back as
  its draft; any other waits for the user. It answers one `CardDecision`: `GoesNow` (what let it
  go, the guard its receipt runs under), `WaitsOnCard` (its own card, or an Auto Review card
  `holding` it), `AsksInChat` (`CHAT_ASKS`), `WaitsInParentChat`, `Withheld`, `Repeats`, `LeftToCheck`
  (`run_rules.ROUND`, the one wording a Round's call and card are told; a Round's Subagent, which
  keeps no Open items, is told `ROUND_SUBAGENT` to report it), `Refused` or `Stacked`.
  Auto Review's check answers in the same types (`_checked`, `_card`, `_kept` return a
  `decision.Review`), and so does the Mac app permission. One executor applies it
  (`carry_out`): approve, keep what let it go and carry it out through its receipt
  (`receipt_execution`), withdraw a card taken back (releasing what it held, Stacked's refusal
  too), or move a website send to the parent's chat. A call left waiting on a card has its result
  start with `card`: "“{the card's summary}” is now a card in the chat (id: {its id})." (on
  Needs you for a card outside a chat), the words for a card its tool made
  (`card_claims.now_a_card`).
  A Connect card's result says the same (`AskToConnect`: "Connecting {app} is now a card in the
  chat (id: …)"; a drive file's reconnect card: "Reconnecting {app} …"). The typed "send it"
  (`typed_yes.said_to_send`) asks `at_once`, and `action_review.prepare` asks `edits.waits`.
  Tested at its interface in `tests/tools/test_when_a_card_is_made.py`.

- Which card a call proposed is a typed value, never read from its result's words
  (`proposed_cards`): a tool that makes a card for the user returns its result through
  `proposes(ProposedCard(card.id), result)`, and the typed "send it" through
  `proposes(TypedYes(card.id), result)`. Dispatch keeps what the handler (or a held call's
  `prepare_review`) proposes inside `capture_proposal` and, for a call in a task, hands it to the
  run's desk, a port on the context (`ToolContext.card_desk`, `CardDesk.apply`;
  `registry._with_its_card`). The registry never imports what applies it: carrying a card out
  reaches approvals, connections and integrations, which the harness, reaching tools through the
  registry, must not import (`pyproject.toml`, "The harness knows nothing about triggers, HTTP or
  external services"). The desk's adapters apply it with `actions.apply_proposed`: `decide_card`,
  then `carry_out`, with a typed "send it" decided as the user's typed yes instead, then the
  step settled (one reply card per thread when the card was left waiting, `WaitsOnCard`; the
  Rolodex's followers told; sends that went at once looked for). The adapters are the API's
  (`api.proposed_cards.DeskCards`) and the tests' recording desk (`tests/fakes/recording_desk.py`);
  a run with none refuses a call that proposes a card ("No requested-action executor is
  connected."). Code that asks a proposing function for a card that isn't the call's (a made
  file's save card, `drive_files`) captures it itself. Tested at dispatch in
  `tests/tools/test_dispatch_proposed_cards.py`.

- A card reaching people goes now only as `action_decision.sends.goes_now` decides (ticket 05).
  An email, Slack message or text is split in two (harness v2 ticket 08):
  DraftExternalMessage (`external_messages`, `platform` email, slack or imessage, each with its
  direct send's own fields) leaves its draft card waiting, and SendEmail, SendSlackMessage
  and SendIMessage (`sends.direct_sends`) make the same card and send it now; with Drafts off
  on the account (email and Slack) every send is one. In work Atlas started itself (`Run.atlas_own`),
  an email or Slack draft whose every recipient the user's Allow automatically rules name goes now
  too (`send_rules.covered`: the sentence `send_rules.send_rule` writes, which a draft card's Allow
  these recipients and a Lessons offer's yes save, for exactly those people or for each person
  alone; a Slack rule only for the conversation its card went to, `send_rules.conversation`: a
  channel's id, or a DM's people's member ids, open or not), as
  its direct send would: on Auto-review through Auto Review told nobody asked, which reads the
  recipients the card reaches; on Always allow with no review. It shows as a Result. A Wake-up is never an ask
  to send, so without this the user's rule would change nothing for Atlas's own drafts. A chat's
  draft keeps its card: there the draft card is what the user asked to see, and a send a rule
  covers is the model's direct send
  (`docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md`, Amended 2026-11-20). A send whose draft card Drafts off skips
  declares that card with its row (`register(drafts=Drafts(card="email.send", called="email"))`):
  its row offers Drafts off, `sends.draft_sends` and the Task note's drafts-off line read it. A draft card going now is reviewed as its
  direct send, whichever tool made it, so its block and Allow are kept under that name. An
  invitation telling guests, a Linear or Figma comment and a website send have no draft step and
  go whenever Auto Review can check them. Each waits on its card instead under Needs approval
  (`review_required`; a website send's own `review_required` from `action_context` is ignored),
  the floor (`floor.send_clear` for email, Slack and texts: more than 10 people, attachments, private
  file links, a campaign's footer, a whole-channel mention; `site_send_clear` for a website send,
  whose button mustn't pay, buy, book, delete, cancel or change access, matched by stem ("Start
  subscription", "Make a donation"; a button that pays, `store.site_buttons`, also takes the passkey); `clear_of_floor` for the rest), and in a
  Subagent or a round, short of Always allow, which skips the review, but not in a chat that
  has read outside content (`sends.skips_review`, `outside_content.read`: work the user's own
  words didn't start, or a chat whose whole history holds a result of a tool whose results are
  others' words),
  where the reviewer checks the send first
  (`docs/adr/2026-12-04-always-allow-sends-after-outside-content-are-reviewed.md`). With no
  reviewer in the run the review fails, so the card waits too. Such a card is itself what the user gets
  (`auto_review_gate._kept`, `sends.reaches_people`), never an Auto Review card, with the
  reason kept on the block (`auto_review_blocks.carded`), waiting at the block itself whether or
  not Atlas retries: the model is told the draft waits on its card (`DRAFT_WAITS`), and a retry
  with `request_approval` finds that card (`action_reviews.repeat`), never a second one. One
  exception, in the user's own chat turn: an email, Slack message or text the reviewer blocked for
  the message itself (`send_concern` `the_message`) gets no card the first time, and Atlas asks
  the user instead (`auto_review_gate._asked_in_the_chat`, `CHAT_ASKS`;
  docs/adr/2026-11-03-a-chat-send-blocked-for-its-message-asks-the-user.md). Deny on any card a
  block made or kept holds the action refused until the user's next message.

- A later typed "Send it" while a draft card waits counts as pressing Send (`typed_yes`): a
  direct send (SendEmail, SendSlackMessage, SendIMessage) whose payload is exactly a draft card's
  waiting in the same chat (a new email or a reply) goes through Auto Review as any send now (`goes_now`
  first, so the floor, Needs approval, a Subagent and a round keep the card for the click); a
  block leaves that card waiting with the reason, and allowed, the step proposes it as the
  typed yes (`proposed_cards.TypedYes`), which the run's card desk decides as the user's typed
  yes (`decided_by` `typed`, `api/proposed_cards.py`), carried out as any yes is. A click-only card refuses a typed yes as it does a spoken one.
  It needs the user's latest direction in that chat to be typed and to come after the draft:
  each direction keeps whether it was typed or spoken (`task_directions.Direction.input_kind`,
  set at the API from `on_screen`, Compose, and a question answer's `by`), and one kept before
  that (an old row, an old snapshot, a routine's request) counts as spoken. So speech forwarded
  into a chat, and a turn that drafts and then sends, never stand for the click. A direct send
  that differs from a draft waiting in that chat and account is refused and shown as a draft for
  review (`sends.changed_draft_needs_review`), unless an Allow rule, Always allow or Drafts off
  lets it go; with no draft waiting, it keeps its ordinary rules. A typed yes is never confirmed
  or counted as a spoken one is
  (`docs/adr/2026-11-16-a-spoken-yes-needs-a-lit-card-and-first-three-confirmation.md`).

- Every yes the user gives a card (a click, a spoken approve, a card group's one press, a typed
  "send it", an Auto Review card's Allow, a Try again) is carried out by the approval desk
  (`ApprovalDesk._execute`), in the background, outside any run, and a Deny goes through its
  `dismiss`; Stacked's cards and a call an Allow rule, permission level or Auto Review lets go
  are carried out inside the run's own step. So the desk keeps how a press ended in the proposing
  run's Trace (`api/card_press_traces.py`, each time it publishes the card): a step named for the
  card's kind, its payload as carried out, how it ended (sent, the provider's refusal, the user's
  no, expired, cancelled) from its decision until then, one per execution
  (`docs/guides/harness/traces.md`).

- Every tool that reaches people (calendar invitations, sharing through the Google and
  Microsoft calls, SendCampaignMessage, LaunchCampaign, LaunchInstantlyCampaign) says
  `action_words.REACHES_PEOPLE` of its card; DraftExternalMessage and the direct sends say theirs
  (`action_words.SENT_DIRECTLY`), the accepted campaign quote
  exception included; research, enrichment and campaign tools that can spend the user's credits
  say `action_words.USES_CREDITS`.

- Requested actions pass the gate before acting (`request_scope.check`, code: the task still
  owns its run), then prepare their exact receipt payload through `actions.py`. The action decision
  when a card is made (`action_decision.when_a_card_is_made`, `carry_out`) executes known
  reversible writes (excluding comments sent to people, replacements and trash), CRM/Notes
  edits and private calendar creation/update through existing durable executors. Internal
  receipts are kept through `store.requested_actions` and hidden from approval lists and history;
  they do not invent a pressed or spoken user decision. Each keeps what let it go, as
  `auto_review_gate.as_its_card_runs` answers it (`Allowed`): the first Allow automatically rule
  the reviewer applied, Auto Review, the action's Always allow, or the request with nothing
  checking it; What Atlas did and Home's Results say that, never the user's yes. Needs approval, outbound and
  protected effects retain their applicable action-specific card or refusal. Unknown generic
  effects remain conservative.
  The action decision checks every call `tool_effects.scope_checked` names (its tool declares
  `scope_checked`, or the call isn't one its `only_reads` names); a tool whose calls change
  something only sometimes asks `registry.within_scope(name, args, context)`
  (`action_decision.scope`) for those calls alone (`RunAppAction`'s changes), which answers the
  context with the task's authority guard, or why not. It never decides whether the call waits
  on a card.
  Every provider retry rechecks execution ownership and authority. A send cut off mid-way is
  uncertain, pauses the durable task for reconciliation and is never automatically repeated.
  Pending cards use the decision API. Scoped connected research/credit effects may execute
  after exact-effect verification; sends, sharing and protected commitments wait for the
  applicable card decision. Both retain
  their outcome afterward. `approvals.propose` and
  `propose_on_device` also work out the card's worth (`approvals.card_worth`: the people it
  reaches, an email's To/Cc/Bcc, an invite's guests, a text's person or a CRM change's record,
  and their largest open deal from the Rolodex, never the model's figure); a tool whose payload
  doesn't name who it reaches passes their addresses as `reaching=` (`SendSlackMessage`: a DM's or
  group DM's people, from `slack_sends.proposed`, never kept). Browser actions check a fresh live target
  and its evidence digest at dispatch. A drag checks both its source and destination together;
  changing either requires a fresh observation. Protected login belongs to explicit Take over/Hand back.

- Requested connected research/lookup/enrichment credit use can execute after scoped
  authorization. Campaign launches, enrollment into sending sequences, outbound messages and
  any finance change wait for their exact review decision
  (`docs/adr/2026-10-11-spending-credits-and-launching-a-campaign-still-wait-for-the-rep.md`,
  `docs/adr/2026-10-10-a-campaigns-launch-approval-covers-its-record-keeping.md`): their tools
  call `approvals.propose(database, session_id=, tool_call_id=, reach=, kind=, payload=,
  summary=, now=)`, propose it (`proposed_cards`) and tell the model the card is waiting and
  nothing was spent or sent; the action decision leaves those reviewed effects pending, and they run only on the
  applicable Approve decision. Research credit use outside checked scope retains review or
  refusal. A
  `credits.spend` card (`approvals.cost_cards`: the app, what it does as its payload's `work`,
  the list, `count` of at most `most`, `credits_each`, the estimate, the balance, and `left_out`:
  how many rows of people the user left out `store.prospects.drop_left_out` dropped from the list
  as it was proposed) whose only edit is the count, the estimate worked out again, refused over a
  balance the app gave (`cost_cards.warnings` says so on the card). Approve drops anyone left
  out since from the rows it covers (the outcome says how many), then does the work once, without
  the model: for `apollo.emails` Apollo's bulk match ten rows a call (`connections.apollo_emails`,
  by Apollo person id only: a row without one isn't asked about, and an email goes only on the row
  whose person Apollo says it is), each ten's emails and Apollo's word on them (`not_found` when
  it matched nobody) written onto the rows as they come back, with the whole person each match
  gives over what people search left (`store.prospects.write_emails`: the real last name,
  LinkedIn, place, company web address), then the card's `outcome` (its words, the credits spent as Apollo
  reported them, else "about" the balance's drop, and the balance after); for `clay.research`
  `approvals.clay_research`, under `prospects_research.py` in `docs/guides/tools/prospect-lists.md`; for `app.action`
  `approvals.app_spends`, under `apps_api.py` in `docs/guides/tools/apps-table.md`. A Sales quote (`sales.quote`,
  `approvals.sales_quotes`, under `sales_quote.py` in `docs/guides/tools/sales-quote.md`) acts in no connection of the user's:
  its Approve (Pay and start, a click only, refused while the Atlas balance doesn't cover it)
  sets its maximum aside and is done at once, then buys its Atlas mailboxes, if it has any
  (`approvals.mailbox_orders`), and its receipt follows when its task ends; a renewal quote's
  (Pay and renew, `approvals.mailbox_renewals.pay`) charges the months and moves the mailboxes'
  end on in the same write, and its receipt follows at the next look. Starting an Atlas
  campaign emailing people waits for them too: an `instantly.send` card
  (`approvals.launch_cards`, under `instantly_launch.py` in `docs/guides/tools/campaigns.md`); so does starting a campaign or
  sequence in an app of the apps table, or adding people to one that is sending: an `app.launch`
  card (`approvals.app_launches`, under `apps_api.py` in `docs/guides/tools/apps-table.md`). Apollo refusing
  (running out of credits among it) fails the card in its words with what was done so far; a
  call cut off, or failing on Apollo's side (a 5xx, `errors.may_have_done`), ends it `unknown`,
  saying to check Credit usage in Apollo's settings. The payload is exactly what the card shows
  and what goes out. `approvals` executes through `atlas.connections` and `integrations` after
  Approve, never the model, each kind as its entry in `approvals.carrying` says (where it goes,
  what it says cut off or disconnected, what it lets go of when dismissed, how its edits are
  checked: one `Carrying` per kind, a kind with none failing type checking), and each kind's `KindFacts.editable` (`atlas.card_kinds`) is what the
  user may change on it
  (`approvals.edited` checks each change; on an email, Slack or text card `files`, which of its
  card files stay, `docs/guides/tools/files.md`); `approvals.revising` keeps a change the user asked for
  in words (the model rewrites only `revising.revisable`'s fields, never who a card reaches) as
  that edit on the still-pending card, with the version before for Undo. Every such change (in
  words, its Undo, an edit approved with the card, a Quote card's months) renames the card with
  it: `approvals.card_summaries.following` puts the new subject, recipients, title or time in the
  old one's place in the stored `summary` (a CRM or Quote card's is made again), so the card,
  `approval.list` and the chat's card never name an older draft. A
  send cut off mid-way ends `unknown` with where to check (its kind's `unknown` in `approvals.carrying`: the Sent
  folder, the conversation in Slack), never tried again blindly; so does one whose carrying out
  raises unexpectedly (`approvals.interrupted`, at once, not at the next start), and the Atlas
  card whose work prepared it becomes stuck saying so (`store/stuck_cards.py`). An email, a Slack
  message with words or a calendar change is a checked send (`approvals.checked_sends`): an email
  or new meeting carries its card stamp, the card's id (the Message-ID and the neutral `X-Ref`
  header at Gmail, an extended property at Outlook, the Google event id, Outlook's
  `transactionId`); a Slack message goes out as exactly its words and is found as the user's own
  message in its conversation (its thread) around the try, saying those words as Slack gives them
  back (`slack_sends.find_posted`, `slack_text.same_words`); a calendar update, cancel or answer
  is read back and compared with what the card asked and with the meeting as it stood before the
  card's first try (`connections.calendar.read_back`, kept in `checked_tries`). So Atlas looks in
  Sent, in the Slack conversation or on the calendar first and settles the card itself;
  meanwhile the card says Atlas is checking (`checked_tries.checking`), nobody is asked and its
  Atlas card isn't stuck, and the user is asked only when the provider can't say or the meeting
  was changed some other way (someone else changed it, or it is gone after an update). Files
  shared with no words leave nothing to find and are still asked about.
  A send settles not sent, and a Try again sends, only once the last try could no longer land
  and still be missing from a look (`checked_sends.LANDS_WITHIN` after it ended, plus an email
  provider's `sent_lags_by`: Gmail's search two minutes, Outlook's Outbox eight, but not after a
  try the provider refused outright, `checked_tries.refused`) and a look since found nothing, and
  never over a meeting someone changed since
  (`docs/adr/2026-10-26-a-card-stamps-what-it-sends-and-atlas-looks-before-asking.md`).

## Exact action review

`receipt_execution.py` dispatches an approved exact receipt through the original task guard,
shared by requested reversible edits and scoped sales preparation. Callers retain their own
eligibility, approval transaction and failure policy; the shared dispatcher owns connector/device
selection and guarded execution, and never decides whether a user's review is required.

A write reviewed on a card (`Effects.review`) prepares exact connector and device receipts using `tool.action`; existing
dedicated email/calendar/CRM/message/paid effects stay typed. The action decision executes supported
ordinary writes within scope and hides their receipts from review UI; Needs approval,
outbound and protected effects retain their pending action cards. `action_review.prepare` pins
a connector account and stores the entire call, which a pending review card shows as its tool
declares (`register(..., card=...)`, `action_cards.ActionCard`: the app, a plain heading,
labelled lines with before → after where it changes something, and its yes word, such as
Comment or Create issue); any argument no line names still gets its own line, and
`tests/tools/test_action_cards.py` fails a reviewed write that declares none (it finds every
write whose handler reaches `action_review.propose`). The ids a call names read as the names the
same work read them by (`store/read_names.py`, kept as the card's `names` beside the exact call:
a Linear issue's identifier, a team's name, a Notion page's title, a launch's sequence); an id
the work never read is looked up once when a card that waits for the user is proposed, through
the same connection (`tools/card_names.py`: Linear's `reference`, Notion's page `title`,
Figma's read of the file and its frame; an apps-table change's record by the app's own free read
of its kind, "lead_id" or Update-Lead's "id" by Get-Lead (`card_names.app_records`); a
launch's `LaunchAction.named_by` read, Smartlead's `getCampaign` and Hunter's `Get-Sequence`, the
same read a sending check makes), and a failed lookup leaves the id. A launch card's sequence line names it, so no raw id
line shows. The apps table and
Instantly share `action_cards.catalogue_card` (the action's name as words, its verb as the yes;
an action named by its API path, as HubSpot's are, reads as the app's own description of it,
"Create a contact in HubSpot", which is also its card's summary);
Linear, Notion, Obsidian and Figma declare theirs through `action_cards.AppCards` (the app's name
and the arguments quiet on each of its cards, said once);
only a raw Google or Microsoft request keeps the raw request card, with Run;
`invoke_reviewed` accepts only the exact sending receipt, never a
model-provided bypass. GitHub publication freezes the export before proposing and publishes that
snapshot after review; its card shows the repository, branch and each file the push adds,
changes or removes (`github_work.changes`, against the branch's tree), never the snapshot. Mixed
browser/native/terminal/skill operations run once Auto Review lets them (`docs/guides/tools/auto-review.md`), except a
website input whose live evidence says it presses a send, which gets its card (code, not a model);
a browser commit that sends goes through `ProposeElementClick`, which parks the reviewed form.
`store.action_reviews` binds cards to user directions, rejects replay and revocation, and carries
settled outcomes into fresh task context; a replay is the same effect, however its card is worded
(`CARD_WORDING`: `heading`, and a retired `review_first` a chat that offered it may still send). Across tasks, chats and wakes, `SendEmail` refuses a
second waiting card for the same new email (the same account and people under the same subject,
Re: and case aside), naming the card that waits; a newer reply on a thread instead replaces the
one waiting there unless it is the user's (`api/one_reply.py`). Unknown effects use task
reconciliation without retry.
Its `review_sources` guard also rejects an event-derived draft after a distinct newer verified
observation of its exact originating resource. A fresh payload requires a fresh review; private
preparation and duplicate or unrelated deliveries do not create blanket approval requirements.
The task's source snapshot predates context/model preparation, so late-created cards also reject
changes observed during that preparation. Helpers inherit it; owning execution continuations
share source identities. Re-reading actual current event context can refresh a task for a new
draft, but never clears an older card's invalidation.
