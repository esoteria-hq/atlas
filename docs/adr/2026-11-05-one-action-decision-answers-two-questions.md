# One action decision answers two questions about every call

Status: accepted (2026-11-05); built by `.scratch/action-decision/`.

Whether a call runs, waits on a card, is refused or asks the user is decided in one module,
`atlas/tools/action_decision/`. It answers two questions, and each answer is one value of one
type (`decision.Decision`):

- **Before a call runs** (`before_a_call.decide_call`): the campaign boundary, the permission
  level with a denial and the chat turn's lock, the Mac app permission, a repeat, the scope check
  on live evidence, held for review or Needs approval, and Auto Review as the call runs under the
  floor's command checks. It answers `RunsNow` (with what let it go), `Held`, `WaitsOnCard`,
  `Repeats`, `Refused` or `LeftToCheck`.
- **When a call's card is made** (`when_a_card_is_made.decide_card`): the card is this step's and
  its task still owns the run; work the user's words didn't start proposes no reply they dismissed
  and no send it already made, waiting or gone in the last day (`send_repeats`); it goes at once
  (the send policy, `sends`, else the edit policy, `edits`, then Auto Review as its card runs); a
  Round brings no card; a computerUse Subagent's website send; Stacked execution; a Subagent's
  draft; else it waits for the user. It answers `GoesNow`, `WaitsOnCard`, `AsksInChat`,
  `WaitsInParentChat`, `Withheld`, `LeftToCheck`, `Repeats`, `Refused` or `Stacked`.

One executor applies the card question's answer (`carry_out`): it approves, keeps what let the
card go and carries it out through its receipt, withdraws a card taken back, or moves a website
send to the parent's chat. Dispatch, the typed "send it" and the Stacked path all ask the module;
none decides for itself.

Before this, one call's fate took about 15 steps across 12 modules and three entry points. Its
state travelled in seven `ToolContext` fields copied with `replace()`, and each step checked them
again. The Subagent rule was written in six places, the Round rule in three with two wordings,
and Needs approval was read in nine. Most of those modules had no direct tests: the decisions
were tested only through the full engine, with the reviewer faked by matching its prompt's text.

## Why two questions, not one

The rules for a send read the card's payload: a Slack channel's member count, a text's chat, the
words on a website's button. That payload exists only once the handler (or `prepare_review`) has
made the card. So the decision can't be made once, before the call. It is asked twice, by one
module with one type, and both questions share its rule tables (`run_rules`, `levels`, `floor`).

## The floor stays in code; the reviewer is a port

The floor (`floor.py`, moved in unchanged) and the send and edit policies are tables and pure
functions inside the module, as
`2026-10-29-auto-review-checks-actions-under-a-code-floor.md` requires. The reviewer stays a
model, behind a port (`tool_context.AutoReviewer`) with two adapters: the model
(`harness.auto_review_runs.RunReviews`) and a scripted reviewer for the module's tests
(`tests/fakes/scripted_reviewer.py`). "No reviewer" has one meaning: every review fails, so a
checked call waits on the user's card and never runs unchecked (`tool_context.no_reviewer`). The
reviewer's prompt and verdict rules (`auto_review.py`, `auto_review_answer.py`) stay where they
were.

## No executor loop

Dispatch used to find the string `"approval_id"` in a tool's output and call an executor the API
injected, so the call went tools to API to tools. Now a handler says which card it proposed as a
typed value (`proposed_cards.proposes(ProposedCard(card.id), result)`), and dispatch hands it to
the run's card desk (`ToolContext.card_desk`, `CardDesk.apply`). The desk decides and carries it
out with `actions.apply_proposed`, then settles the step (one reply card per thread, the
Rolodex's followers, sends looked for). Carrying a card out reaches approvals, connections and
integrations, which the harness must not import (`pyproject.toml`), so the registry imports none
of it: the desk is a port with two adapters, the API's (`api.proposed_cards.DeskCards`) and the
tests' (`tests/fakes/recording_desk.py`). `prepare_review` stays the one injected hook: it has
one adapter (`action_review.prepare`), and None is a real state, a run the API didn't start.

## The run a decision reads

Every step reads one value for the run, `run_kind.Run` (in the store, built once from the task
and its root, read as `ToolContext.run`): who started it (`started_by`, `users_words`), where
(`session`, `in_chat`, `in_compose`), whether it is a Round or a Round's work (`round`,
`in_a_round`), whether it is a Subagent and of which type, and whether it carries out a card the
user decided. It replaced the reads of the task's trigger, toolset, parent and type, its root's
origin and session, and the reviewed card's id spread across the steps. It is the small part of
candidate 04 (run kind) the decision needs; candidate 04's toolsets and prompt are not in it.

## What the rules say, as decided while building it

- An action set to Always allow goes with no review, so no Auto Review rule is checked for it,
  Ask first included. Only the reviewer applies the user's rules, and Grok Bot's Always allow is
  the same; only a team admin's Ask first overrides it there, and Atlas has no admins.
- A Round brings no card, and neither does work a Round started: its Subagents' Auto Review cards
  and website sends are left to the item's check too (`run_rules.brings_no_card` reads
  `in_a_round`).
- A card the decision takes back is withdrawn one way: dismissed while still pending, releasing
  what it held. Stacked's refusal no longer only dismisses.
- "This can't be undone" names only what is: a delete for good, a replace, a cancelled event. A
  move to the Trash, a send, a spend or an effect the floor can't name keeps its card without
  that line.
- A send goes once (`send_repeats`): a day covers two of Atlas's own runs reacting to the same
  thing (a Wake-up and its redelivery, a check after a Wake-up) without a send kind having to say
  what "the same" means, and lets the same words go again tomorrow. What is lost: within that day,
  work Atlas started that truly means to send the same words to the same people again, answering
  nothing new, is told it is already done; the user's own request and their Run now still send
  it, and so does each run of a routine, whoever made it and whatever started the run, since a
  routine sending its message again is what it is for.

## Considered options

- **One decision before the call.** It can't read the payload a send's rules need.
- **Keep the steps where they were and add tests to each.** The rules would stay written several
  times, and the state would still travel in context fields.
- **Move the reviewer's rules into code** (apply Ask first in code). Left for later: the rules
  are sentences, and the 2026-10-29 ADR keeps them with the reviewer.

## Consequences

- Tests of a rule go through `decide_call` or `decide_card` with in-memory SQLite and the
  scripted reviewer (`tests/tools/test_before_a_call.py`, `test_when_a_card_is_made.py`,
  `test_auto_review_gate.py`, `test_dispatch_proposed_cards.py`, `test_scope_check.py`). The
  full-engine tests keep one per entry point and outcome family.
- `requested_work.py` and `sends_now.py` became the module's edit and send policies (`edits`,
  `sends`). `actions.execute_proposed`, `api/app._requested_executor`,
  `ToolContext.execute_requested` and `review_checks`, and the `"approval_id"` sniff are gone.
- Auto Review's card and block are still made inside its check (`auto_review_gate._checked`),
  not by the executor: the block's id is what the card is made from, and both questions share
  the check.
