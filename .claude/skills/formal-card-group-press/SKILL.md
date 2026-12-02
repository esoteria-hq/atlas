---
name: formal-card-group-press
description: "Check a change to how a card group's press wakes its chat against the TLA+ model in formal/card_group_press. Use when `scripts/formal.py covers` names card group code, when changing group_presses.py, approval.decide_all, or how the approval desk decides, dismisses, carries out or retries a card, or when asked whether a press can wake twice, early, or never."
---

# The card group press model

`formal/card_group_press/CardGroupPress.tla` describes a card group's one press
(`docs/adr/2026-11-09-one-card-for-many-approvals.md`): `approval.decide_all` decides the cards,
`GroupPresses` holds each card's outcome, and the chat is woken once when the last card settles.
TLC checks every order of those steps for 3 cards, 2 presses, a Try again per card, a restart and
Forget everything.

The properties, in the user's words:

- **WakesOnce**: a press wakes the chat at most once, and Atlas is told each outcome at most once.
- **NeverEarly**: a press finishes only once every card it decided has an outcome.
- **NothingLost**: every outcome that wakes the chat reaches it: told, still held by a press that
  can finish, or heard as news after a restart forgot its press. A card decided alone wakes the
  chat as it settles. Nothing is owed to a chat Forget everything deleted.
- **NoPressHeldForever**: a press waiting in the engine's memory waits on a card that can still
  settle, Forget everything or not.

## Does the change touch it

`covers.json` lists the code the model describes. `scripts/formal.py covers` (in `python-static`
and the pre-push check) fails when any of it changed since `covers.json`'s `sync` commit. A
change elsewhere that makes a card settle, wake or go again through a new path touches it too:
read the model's actions below and decide.

## Run it

```
uv run python scripts/formal.py check card_group_press
```

It installs the pinned Java and TLC the first time, checks the model, then applies each break in
`breaks.json` and expects TLC to report the property it names. Any other result fails.

## Read a violation

TLC prints the shortest trace to the bad state. Retell it to the user as steps in the code's
words, one line each, with what changed after each. Each action is one of these:

| Action | Code |
|---|---|
| `BeginPress`, `Decide`, `Leave`, `EndPress` | `card_decisions.decide_all`: the press starts, `desk.decide` and `pressed(card.id)`, a `CardLeft`, the `finally` that ends `pressing` |
| `Pressed` | `pressed(card.id)` after a `desk.decide` that awaited (only in the pausing break) |
| `DecideAlone` | `approval.decide` on one card, a typed "send it", or `allow_alike` letting go cards alike |
| `Settle(c, TRUE)` | `GroupPresses.settled` from `dismiss` (a Deny) or `_execute` (sent, failed, or unknown once looked for) |
| `Settle(c, FALSE)` | `_ended_quietly`: a carrying out that broke |
| `TryAgain` | `ApprovalDesk._try_again`, which calls `GroupPresses.going_again` |
| `Restart` | the engine stops: `GroupPresses` is memory only, so every press is forgotten |
| `ForgetEverything` | Forget everything; a card still going settles, or raises `CardForgotten` and ends quietly (`_ended_quietly`), a `Settle(c, FALSE)` |

Then replay the trace against the code, step by step. If a step can't happen in the code, the
model is wrong: fix the model and say what was wrong. If every step can happen, it is a bug:
reproduce it with a test against the engine (`tests/api/test_card_groups.py` drives presses,
rate limits and Try again), fix it there, and keep the property as it is.

## Update it

When covered code changed:

1. Read the change against the actions above. Formatting, names and logging change nothing:
   go to step 4.
2. Change the model so each action again matches its code. What the code does without an
   `await` between is one action; don't split it or merge it.
3. Change a property only when the promise changed on purpose, and say where (the ADR, the
   commit). Add a break for any new check the code makes.
4. `scripts/formal.py check card_group_press`, commit the code, then
   `scripts/formal.py covers --update`, which rehashes the covered code and moves `sync` to HEAD,
   and commit the record on its own, so `sync` names a commit on the branch. Move it only after
   the model describes the code at HEAD.

For drift across many commits, use `/maintain-formal-verification-skill`.

## What it leaves out

- Two presses deciding at once: `decide_all` never awaits, so one finishes before the next
  starts. The pausing break shows what happens if `desk.decide` ever awaits.
- What the wake says (`chat_wakes`, `card_wakes`) and whether a chat's running turn hears it as
  news instead; the model counts a wake, not its words.
- That a restart's news reaches the next turn: the model assumes it, as the ADR says.
