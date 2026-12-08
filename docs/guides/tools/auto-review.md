# Permission levels and Auto Review

Each account's permission level and how a call finds its account, Auto Review (which tools it checks, Allow once, blocks and receipts) and the "Add rule?" card. Moved from `atlas/tools/AGENTS.md`.

- Each connected account's action carries the user's permission level.
  An action is an operation, not a tool:
  `connector_actions` lists an account's rows from the rows Atlas's tools declare where they
  register (`register(row=(label, effect))`, `registry.row_of`: required of every tool that
  `needs` an `Account`, which fails as it registers without one; `row=None` for the generic app
  tools and campaign machinery, no action of their own), in the page's order
  (`connector_actions._PAGE_ORDER`), the app's own actions
  (sorted by `how_it_runs`) and a custom MCP server's tools. Which accounts and action a call is,
  its tool's target finds (`register(target=...)`, `call_targets`; `connector_actions.call_actions`
  asks it): a `Target` whose search the handler shares (Slack's destination,
  `slack_send.DESTINATION`; a Slack change's message or workspace, `slack_changes.MESSAGE` and
  `STATUS`; the Rolodex record's CRM link, `crm_change.RECORD`; the checkout's account,
  `github.CHECKOUT`; the Instantly workspace, `instantly.CHOSEN_WORKSPACE`; the finance app's
  accounts, `finance.ACCOUNTS`), RunAppAction's app and connection
  (`app_connections.AppCall`), a draft card's direct send (`external_messages._AsItsSend`), a purchase's account chosen as it runs
  (`NO_ACCOUNT_YET`), else the account its arguments name (`NAMED_ACCOUNT`, the default for a
  tool with a row; `NamedAccount(first)` where the handler takes the first of several). The
  gate finds it once; a call bound to one account (`ToolContext.action_connection_id`) keeps
  what was found there (`ToolContext.target`: the account's id and the search's other findings,
  never its `Reach`, which carries the guards of the context that made it), and the handler takes
  that (`Target.of`, its `Reach` made from its own context) instead of searching again, so the
  level, the card's account (Auto Review's account line) and the account acted through are one.
  RunAppAction, a custom MCP server's call and the named-account tools still search in their
  handlers, within the bound account (`connected.acting`, `reach_from`). Source files retain the
  run's full authorized connection scope. Purchases check the chosen payment method's account
  before making a spend request or card. Reads spanning accounts exclude each account whose
  action is Off independently (never bound: the handler searches the accounts left); enabled
  accounts remain usable.
  The action decision applies it first, before a call runs (`action_decision.before_a_call`,
  through the gate `permission_gate.apply_level` installs in `action_decision.levels`): Off
  refuses saying the user switched it off; Needs approval sets `review_required`, and a tool that makes no card of
  its own goes to `prepare_review`; Always allow sets `permission_level`, and `edits.waits`
  then runs any card `floor.clear_of_floor` allows, with no review but for a send in a chat that
  has read outside content, which meets Auto Review first (`sends.skips_review`); Auto-review leaves the call to Auto Review
  (below). A row that only reads, or keeps a private draft (effect `drafts`: Save drafts), has
  its toggle alone, and so does one whose tool declares `Effects(always_asks=True)` (a money app's Buy and pay
  and Make changes), every card of which the floor keeps: its row says Always asks you. The floor keeps
  drafts, money and credits, deletes, a raw request's own card (`google.request`,
  `microsoft.request`), campaigns and anything telling more than 10 people on their cards
  whatever the level. A Google or Microsoft method that is an ordinary edit within the request's
  scope (a file made or edited, mail organized, nothing deleted:
  `action_decision.edits.ordinary`) is not a raw request's card: `RunGoogleMethod` /
  `RunMicrosoftMethod` carry it out at once as requested work, on Auto-review through Auto
  Review and on Always allow with no review; Needs approval keeps its raw request card. `store.permission_levels.drafts_off` is what the send
  tools read for Drafts off (`action_decision.sends`).

- Auto Review checks a call
  that would run with no card, after the floor and the level, only on Auto-review (or no account's
  action). It is always on: there is no switch. Which tools: each declares it
  (`Effects.auto_review`; `auto_review_calls` describes them: the tools whose own
  run changes something, checked by the action decision right before the handler,
  `auto_review_gate.as_it_runs`: clicks, typing and uploads on the cloud computer, every page
  its browser opens (`OpenUrl`: each navigation is reviewed; Allow once reaches
  only the same site), every
  `Shell` command and `RunSkillHelper` helper there, with the
  command, its folder and its surface `isolated_box` in the proposed call (`_command`; a
  helper's script as its one bounded executable definition, its inner command never reviewed
  again; `AwaitShell` and a command on the user's own computer are never reviewed), a
  routine or trigger saved, a saved routine
  resumed or run now (`UpdateRoutine` create/update/resume/run; get, pause and reversible delete
  are not reviewed; an update, resume or run shows the reviewer the routine as saved and what the
  call changes), a standing check added (`UpdateStandingChecks` add, with its provenance),
  `UpdateSkill`, a Vault save or edit that writes an entry's "When to use" line (the Vault
  hint review); and the writes Atlas carries out at once through a card (Mac files, Mac Notes and
  Obsidian notes among them), checked
  in `when_a_card_is_made.at_once` once `edits.waits` lets it run, `as_its_card_runs`). An `RunAppAction`
  change on Auto-review that is clear of the floor (a known effect: a custom MCP tool's inspected
  `change`, an app action that doesn't wait on the user's exact click) runs at once only through
  Auto Review, in the user's own work outside Compose; anything else keeps its card. Never reads, search,
  a page fetched apart from the browser (`WebFetch`), memory,
  Atlas's own notes, drafts, a card the user decides, or a Subagent started or steered (`Task`,
  `MessageSubagent`: each action the Subagent then takes goes through the same decision it would in the chat,
  `docs/adr/2026-12-07-a-subagents-start-and-new-direction-go-without-auto-review.md`). Every checked tool takes the retry
  fields (`request_approval`, `block_reason`), added in `added_fields.offered_parameters` and stripped before
  the handler (`ToolContext.dispatched` carries the call and whether it asks). The reviewer is the
  run's, a port (`ToolContext.auto_review`, `tool_context.AutoReviewer`, which states what it is
  asked and answers) with two adapters: the model (`harness.auto_review_runs.RunReviews`) and,
  for decision tests, a scripted reviewer (`tests/fakes/scripted_reviewer.py`). No reviewer is
  one rule (`tool_context.no_reviewer`): every review fails, so a checked call waits on the
  user's card and never runs unchecked. BLOCK answers the model the
  reason plus a reminder (a card made for it is deleted unseen); the exact same call retried
  with `request_approval` makes the `auto_review.action` card without reviewing again (it holds
  that card, `payload.holds`, when there was one); a changed argument is reviewed again; a failed
  review makes the card at once, saying what failed (`tool_context.ReviewFailure`, kept as
  `failure` in the block's verdict, the card's payload and the review's Trace entry: the reviewer's
  15 s ran out or the model was too slow, the model busy, its free calls for the day used up, the
  free week's allowance used up, the model not set up, or failing otherwise, an answer that isn't
  a verdict, or no reviewer in the run), which the card words after "Auto Review couldn't check
  this one." (`auto_review_views._WHY_FAILED`; no reviewer, which the user can't act on, and a
  card kept before say that line alone), and so does a block by the user's own Ask first rule
  (`paused_by_rule`: there is no safer path to look for,
  `docs/adr/2026-11-29-an-ask-first-rules-block-makes-its-card-at-once.md`) and a blocked
  `browser_*`/`computer_*` input (computer
  actions raise their card on their own): the model is told it waits on the user's card
  (`COMPUTER_WAITS`), and a retry anyway finds that card (`action_reviews.repeat`), never a second.
  A Subagent's card waits in its root's chat, bound to the Subagent's task and holding no card
  (`payload.in_run`, `auto_review_blocks.RETRIED_IN_ITS_RUN_KEY`): Allow wakes the Subagent to make that exact
  call again, which passes review once (`use_allowance`), and only the Subagent hears it; a
  Subagent's send (Atlas sends what it drafts) and a round's work (its Subagents' included) make no card and are told so. Allow
  once (or Always allow) on an Auto Review card lasts the turn: the root task's later calls
  of the same tool, account and effect pass with no review until the user's next message in its
  chat (`auto_review_blocks.allowed_this_turn`; a background task's turn ends with its work); a
  `browser_*`/`computer_*` input also needs the same site, the registrable domain of the page its
  live evidence names (`auto_review_calls.site_of`), and with no site known (a native app) it is
  reviewed. The card says so under its keys (`AutoReviewCard.tsx`), and
  the task's other Auto Review cards of that kind still waiting are allowed with it
  (`api/auto_review_cards.allow_alike`); a draft card's Send allows that message alone, and the
  floor still holds for every call. A call the user denied on its card is refused
  (`category: "denied"`) until their next message. Blocks and
  what the user did are `store.auto_review_blocks`, beside the review's Trace entry
  (`review_id`); Settings counts both (`store.auto_review_numbers`, `auto_review.numbers`).
  `as_it_runs` answers what let a call go (`reviewed_calls.LetGo`: Auto Review, a rule, the
  user's Allow on that call's card, or Allow once earlier in the turn), and dispatch keeps the
  call's receipt once it ran (`tools.reviewed_receipts`, `store.reviewed_calls`); a card's action
  an earlier Allow once let go is `allowed_once` in `requested_actions`, never `asked`.

## "Add rule?" cards

`ProposeRuleChange` (`auto_review_rules.py`), defined up front in chat and Compose only (a rule comes
from the user's own words, never a routine, event, round or Subagent), reads the user's Auto Review
rules (`action: read`, each with its `rule_id`) or offers one change on a `rule.change` card
(`atlas/approvals/rule_changes.py`, ProposeRuleChange): add a sentence to Allow
automatically or Ask first, update one, or remove one, by its `rule_id`. It never writes the rules;
the user's click on the card saves the change (`approvals.execute`), and the card is click-only.
A call that made a card ends the turn, and the model writes nothing about the card (the run is told to
"send no message describing the card"): the user's Add rule or Not now (the card's `no_word`)
wakes Atlas in the chat to confirm in a line (`api/chat_wakes.py`,
`harness/card_wakes.after_rule_change`; ADR `2026-10-30-chat-cards-follow-one-card-workflow.md`,
amended 2026-11-03). A sentence already in its list, an update that changes nothing, a `rule_id`
the user doesn't have, or an add (or a move) into a list already holding 20 makes no card (the
last two list the rules, and a full list asks which one to remove or reword); a
list that filled up before the click fails the card saying so. The chat's prompt
(`chat_sections.STANDING_RULES`) says when to offer one: a lasting rule about what Atlas may do
without asking, not a one-off ("send this one", "just handle it").
