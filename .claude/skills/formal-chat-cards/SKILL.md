---
name: formal-chat-cards
description: "Check a change to how one chat card (a draft, or a held action's approval card) is decided, carried out, tried again and told to Atlas against the TLA+ model in formal/chat_cards. Use when `scripts/formal.py covers` names chat card code, when changing ApprovalDesk's decide, typed_yes, dismiss, _execute, _try_again, _look_again, carry_on or turn_ended, chat_wakes, failed_cards, checked_sends' looks, approvals.settle_interrupted, settle_unknown or unheard, or how a turn takes card outcomes or ends (conversation_notes, loop._turns, Agent._task_events), or when asked whether a card can send twice, go after a Deny, or leave Atlas untold."
---

# The chat cards model

`formal/chat_cards/ChatCards.tla` describes one card in a chat
(`docs/adr/2026-10-30-chat-cards-follow-grok-bots-card-workflow.md`): an email draft (a checked
send) or a held action. The user's Send, Allow once, a typed "send it", Deny, Discard or Try
again; Atlas setting it aside (an expiry, Stop, the user's next message on a held action);
`ApprovalDesk._execute` carrying it out, the provider's answer, the look for a send that ended
unknown, the user's answer to "Did this go through?"; the chat's turns hearing the outcome; a
restart; Forget everything. TLC checks every order of those steps for one card of each kind, three
yeses, two messages from the user and two restarts. A card group's one press is
`formal/card_group_press` (`/formal-card-group-press`), not this model.

The properties, in the user's words:

- **SentAtMostOnce**: the email or the held action reaches people at most once. A double click,
  a typed "send it" racing a click, a Try again after a send that may have gone, or a restart
  never repeats it.
- **NothingGoesWithoutYes**: nothing goes without the user's yes, and a card that reads waiting
  or set aside (Deny, Discard, the user's next message, an expiry, Stop) has no try under way and
  none that may still land.
- **ToldOnce**: Atlas is told each outcome of the card at most once, by a wake or as news.
- **WokenWithItsOutcome**: once nothing is under way in the chat, Atlas knows every outcome that
  should wake it: a draft that went or failed, a held action the user decided. A turn still
  going reads it before its next model call; otherwise a wake tells it.

## What the model found, now fixed

The first version of this model, on the code as it was, failed WokenWithItsOutcome and ToldOnce.
All three are fixed, and each has a test.

1. **A card decided during the turn's last model call was never told.** `chat_wakes.wake` left
   an outcome to a turn still going, but `conversation_notes.write` writes news only before a
   model call, so a turn on its last call ended without it. A send told as unknown and then
   found sent was lost too: `settle_unknown` kept `reported_at`. Now a run's end
   (`Agent._task_events`, right after `task_endings.finished`, no await between) calls
   `ApprovalDesk.turn_ended`, which wakes the chat with any waking outcome no turn heard
   (`approvals.unheard`, less the cards a group's press holds), and `settle_unknown` clears
   `reported_at`. Test: `tests/api/test_chat_card_wakes.py`,
   `test_a_send_that_settles_during_the_turns_last_call_still_wakes_atlas`.
2. **A send settled after a restart was never told.** `_recover_send` looked, settled and
   published the card but never woke the chat. It now calls `_wake(looked)` as `_execute` does.
   Test: `tests/api/test_stamped_sends.py`,
   `test_a_send_found_after_the_engine_starts_again_wakes_atlas_in_its_chat`.
3. **Two looks woke twice.** After a restart, the start-up look and a Try again's `_execute`
   look could both end in `_wake` for the same outcome. `chat_wakes.wake` now tells only an
   outcome Atlas hasn't heard (`approvals.unheard`). Test:
   `tests/api/test_chat_wake_tells_once.py`.

## Does the change touch it

`covers.json` lists the code the model describes. `scripts/formal.py covers` (in `python-static`
and the pre-push check) fails when any of it changed since `covers.json`'s `sync` commit. A
change elsewhere that moves an approval card's status, wakes a chat, or tells the model a card's
outcome through a new path touches it too: read the actions below and decide.

## Run it

```
uv run python scripts/formal.py check chat_cards
```

It installs the pinned Java and TLC the first time, checks the model (a few seconds), then
applies each break in `breaks.json` and expects TLC to report the property it names.

## Read a violation

TLC prints the shortest trace to the bad state. Retell it to the user as its steps in order,
one line each, named after the function or event below, with the card and the chat after each in
plain words (the card's status, whether a try is under way or may still land, whether Atlas has
heard). To read it as a chart, or show it to someone who decides, use `/statechart` on the model
with `formal/chat_cards/flow/`'s config and view (`flow/README.md`). Each action is one of these:

| Action | Code |
|---|---|
| `UserSends` | `ApprovalDesk.decide` (Send, Allow once, Always allow): `approvals.approve`, `cards.start_sending` fenced on `pending`, `_execute` spawned |
| `UserTypesSendIt` | `ApprovalDesk.typed_yes`, from the turn reading the user's "send it" |
| `UserDenies` | `ApprovalDesk.dismiss` with `by`: Discard or Deny, then `_wake(card)` |
| `UserEdits` | an edit to the waiting draft (`cards.revise`, `change_waiting`) |
| `AtlasSetsItAside` | `ApprovalDesk.dismiss` with `by=None`: `chat_approvals.expire`, `withdraw_task`, a newer draft |
| `BringBack` | `ApprovalDesk.bring_back`, `cards.undismiss` |
| `TryAgain` | `ApprovalDesk._try_again`, `failed_cards.try_again` (clears `reported_at`) |
| `UserAnswers` | "Did this go through?": `action_reviews.resolve`, then `chat_wakes.after_did_it_go` |
| `LooksFirst`, `Tries` | `checked_sends.before_trying`: an email tried before is looked for once its last try can no longer land; found, `cards.finish("sent")`; else the try goes (`checked_tries.tried`) |
| `NothingToTry` | `action_reviews.check` refusing a card whose task Forget everything deleted |
| `ProviderAnswers` | the provider's answer: `carrying.finish` (`returned_cards.turn_back`, `cards.wait_again`), `cards.finish` fenced on `sending`, then `_execute`'s `_wake(done)` (not for unknown) |
| `LooksForIt` | `_execute`'s `_look_again` (`checked_sends.settle_by_looking`, `cards.settle_unknown`), then `_wake(looked)` |
| `RecoversIt` | at start, `ApprovalDesk.carry_on`'s `_recover_send`: the same look, then `_wake(looked)` |
| `Lands`, `NeverLands` | a try in the air lands at the provider, or `checked_sends.LANDS_WITHIN` passes |
| `UserWrites` | `task_admission.take_in_message`: `chat_approvals.cancel_waiting`, then the turn takes outcomes (`approvals.take_outcomes`); during a turn, a correction |
| `TurnCalls` | `conversation_notes.write` before a model call: `take_outcomes` as news |
| `TurnEnds` | `loop._turns` ends on a reply with no tool calls (`task_endings.finished`), then, with no await between, `Agent`'s `turn_ended` (`ApprovalDesk.turn_ended`) wakes the chat with a waking outcome no turn heard |
| `Restart` | the engine stops (`OneOffTasks.aclose` cancels `_execute`) and starts: `approvals.settle_interrupted`, `carry_on` |
| `ForgetEverything` | Forget everything deletes the chat and the card |

A wake inside an action is `chat_wakes.wake`: for an outcome Atlas hasn't heard
(`approvals.unheard`), with no turn going, it starts one (`_admit`: `approvals.heard`,
`own_turn`); with a turn going it does nothing, and that turn hears it before its next call or
wakes the chat as it ends.

Then replay the trace against the code, step by step. If a step can't happen in the code, the
model is wrong: fix the model and say what was wrong. If every step can happen, it is a bug:
reproduce it with a test against the engine (`tests/api/test_chat_card_wakes.py`,
`tests/api/test_chat_approval_cards.py`, `tests/api/test_approval_cards_broken.py` and
`tests/api/test_stamped_sends.py` drive these paths), fix it there, and keep the property as it
is.

## Update it

When covered code changed:

1. Read the change against the actions above. Formatting, names and logging change nothing:
   go to step 4.
2. Change the model so each action again matches its code. What the code does without an
   `await` between is one action; don't split it or merge it.
3. Change a property only when the promise changed on purpose, and say where (the ADR, the
   commit). Add a break for any new check the code makes.
4. `scripts/formal.py check chat_cards`, commit the code, then `scripts/formal.py covers
   --update`, which rehashes every model's covered code and moves each `sync` to HEAD, and
   commit the record on its own, so `sync` names a commit on the branch. Move it only after the
   model describes the code at HEAD.

For drift across many commits, use `/maintain-formal-verification-skill`.

## What it leaves out

- A card group's press (`formal/card_group_press`), and that `turn_ended` leaves alone a card a
  press still holds, which keeps a press from waking its chat early. Auto Review's held card
  (`_carry_out_held`), and the cards whose Allow has their own run make the call again
  (`retried_in_its_run`), which wake nothing.
- Payments, "Add rule?" cards, website sends and their Do it myself, Save to Drafts, Always
  allow next time, Not now, and a click-only or passkey check (`formal/action_floor`).
- Which version of the card the decision binds (`expected_revision`): an edit only keeps the
  card waiting here.
- How long things take. A try that may still land does so or stops being able to, in any order
  with the rest; a look for an email waits until no try is in the air. The user answers "Did
  this go through?" truly, once any try a restart cut off has landed or never will.
- A held action's failed try went nowhere and is never in the air (the provider said no); only
  an email's failed or unknown try can land late.
- A look that settles a card a task waits on (`step_reconciliation.resolve_step`,
  `continue_task`), and the Task note's own list of the turn's cards: the model tells Atlas of a
  card only through a wake and `take_outcomes`.
- A correction is read on the turn's next model call; the model doesn't take a card's outcome
  with the correction's own words.
