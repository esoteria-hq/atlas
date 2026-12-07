---
name: formal-sign-ins
description: "Check a change to how Atlas waits on the user at a sign-in against the TLA+ model in formal/sign_ins. Use when `scripts/formal.py covers` names it, or when asked whether the user's Stop, answer or typed password can be undone, misapplied or typed twice."
disable-model-invocation: true
---

# The sign-ins model

`formal/sign_ins/SignIns.tla` describes Atlas blocked on the user at a sign-in (AGENTS.md, "A
card", item 5). The run ends on an ask and its task waits: a Secure Form (`RequestUserForm`), a
Connect card, or the Screen (`RequestTakeOver`). The user's Submit, Dismiss, Do it on the screen,
connect, Not now, Hand back, next message or Stop then races the engine: Submit awaits the cloud
computer twice, Do it on the screen once, and a restart forgets what lives in memory. TLC checks
every order of those steps for one task, in a chat or in a login card's own sign-in work, two cards
asked one after the other, and one restart (about 13,000 states: a few seconds, about 20 with
its breaks).

The properties, in the user's words:

- **StopStaysStopped**: once the user presses Stop, no answer, connect or Hand back carries the
  work on. Only their own Continue does (not modelled).
- **AnswersOnlyItsCard**: the user's answer on a sign-in card carries the work on only while the
  work still waits on that card: never after a Stop, never as the answer to a later card, never
  into a wait on their Hand back while they hold the Screen.
- **ValueGoesInOnce**: a value the user typed into a Secure Form goes into the page at most once,
  through a restart or a second Submit, and never after they stopped the work.

## What it found, now fixed

The model's first run found that an answer finishing after Submit's awaits could carry on work
that no longer waited on its card. `sign_in_answers.carry_on` trusted the check `_waiting` made
before the cloud computer's fill:

1. A login card's sign-in work waits on its Secure Form (`RunAsks`).
2. The user presses Submit: `begin_submission`, and the fill goes to the cloud computer (`Submit`).
3. The fill answers (`FillAnswers`); `await computer.release` is under way.
4. The user presses Stop on the card: the task is `stopped` (`Stop`).
5. Submit settles the form `filled` and calls `carry_on`, whose background path called
   `tasks.continue_task`, which takes stopped work (that is the user's Continue) and clears
   `stop_requested`: the work ran again (`Released`), and with a field missed it could type the
   held value after the Stop (`Remap`).

In a chat the same gap let an earlier form's Submit resume work that waited on a later card (the
user wrote while the fill ran, and the run asked again), and `saved_logins.allow` had the same
shape. `carry_on` now takes the card's `tool_call_id` and reads `waiting_on` again before carrying
on; work that no longer waits on the card takes nothing (`CarryOn(k)` starts with
`IF ~WaitingOn(k) THEN Done(k)`). `tests/api/test_sign_in_answers.py` holds all three paths
against the engine, and the breaks "a late answer revives stopped work" and "a late answer
answers a later card" show the model needs the check on both of `carry_on`'s paths.

## Does the change touch it

`formal/sign_ins/covers.json` lists the code the model describes, with a hash of each and the
`sync` commit it was last confirmed against. `scripts/formal.py covers` (in `python-static` and
the pre-push check) fails when any of it changed since `sync`. A change elsewhere also touches it
when it adds a way to answer a sign-in card, to resume or stop a waiting task, to type a value the
user gave, or an `await` inside one of the answers: read the actions below and decide.

## Run it

```
uv run python scripts/formal.py check sign_ins
```

It installs the pinned Java and TLC the first time, checks the model, then applies each break in
`breaks.json` and expects TLC to report the property it names. Any other result fails.

## Read a violation

TLC prints the shortest trace to the bad state. Retell it to the user as steps in the code's
words, one line each, with what changed after each (the task's status and wait, each card's state,
whether an answer is under way, what was typed). Each action is one of these:

| Action | Code |
|---|---|
| `RunAsks(kind)` | the run ends on `RequestUserForm` (`secure_forms.ask`), `ask_to_connect` (`connect_cards.ask`, chat only) or `RequestTakeOver`; the task waits `answer` or `sign-in` (`ends_run`, `waits_on`) |
| `RunEnds` | the run finishes, a saved login filled by `FillVaultLogin` or none needed; the chat's `_once_done` drops held values |
| `Submit(k)` | `api.secure_forms.submit` up to the fill: `_answering`, `_waiting` (`sign_in_answers.waiting_on`), `secure_forms.begin_submission`, `secure_form_fills.fill` sent |
| `FillAnswers(k, o)` | the private fill answers: typed, missed (`_hold` keeps the value for `REMAP_WINDOW`), lost (`NoAnswer`, the claim stays), refused (`CloudComputerError`, `submission_refused`) |
| `Released(k)` | after `await computer.release`: `secure_forms.settle` as filled, then `_carry_on` |
| `Dismiss(k)` | `api.secure_forms.dismiss`: `_waiting`, settle declined, `_carry_on` |
| `TooLate(k)` | `_waiting` finds the work no longer waits: the form settles `ended` and the answer is refused |
| `OnScreen(k)`, `TakenOver(k)` | `api.secure_forms._on_screen` before and after `await computer.take_over`: `screen_hand_overs.taken`, settle `on_screen`, `tasks.pause` to `sign-in` (fenced on owner and epoch) |
| `CarryOn(k)` (inside the two above) | `sign_in_answers.carry_on`: `waiting_on` read again (work no longer waiting on the card takes nothing); a chat with no run going resumes through `task_admission.resume_answer`; otherwise `task_directions.add_authority` and `tasks.continue_task`; `done` drops held values when nothing took the answer |
| `TakeOver`, `HandBack` | `api.screen_control.take_over`, and a Take over whose answer was lost once `user_holds`, asked a few times a second apart, finds the user holding (the same for a Secure Form's Do it on the screen); `hand_back`: `screen_hand_overs.handed_back`, then `continue_task` for work waiting `sign-in` and not stopped, after `await computer.hand_back` when the user holds the Screen (`_user_holds`), else in one step with no call (a Skip on a step they never took); on Atlas's Chrome also `hand_back_closed_windows`, after `await computer.closed_by_the_user` (Atlas holds it, with no Take over or Hand back of that chat's under way as the engine asked or begun since), while the hand-over still holds; both end in `_handed_back` |
| `ConnectAnswered(k, how)` | `connect_cards.carry_on_connected` or `not_now`: `connect_cards.settle`, then `reply` and `_resume` when `current_request` still finds the work on the card |
| `UserWrites` | `ws._start_run` and `task_admission.take_in_message`: `secure_forms.end_waiting` (forms not being answered end), `resume_with_message` |
| `Claim` | `tasks.claim` from the recovery loop (`api.task_recovery`) |
| `Stop` | `tasks.stop` (`task.stop`) |
| `Remap(k)` | `RemapSecureFormFields` (`secure_form.secure_form_remap`, gated on the form's chat), `secure_form_fills.remap` popping the value |
| `WindowPasses(k)`, `Upkeep` | the `REMAP_WINDOW` timer's `drop`; `secure_form_fills.drop_ended` in each upkeep pass (`api.own_work`) |
| `Restart` | the engine stops: `_ANSWERING` and `_HELD` are memory; `submission_started_at` and the hand-over are kept in the profile; running work is claimed again |

To show the user a violation as a chart, read `.claude/skills/statechart/SKILL.md` and follow it on the model with
`formal/sign_ins/flow/Flow.cfg` and `view.ts`; `formal/sign_ins/flow/README.md` has the command
that draws the committed chart.

Then replay the trace against the code, step by step. If a step can't happen in the code, the
model is wrong: fix the model and say what was wrong. If every step can happen, it is a bug:
reproduce it with a test against the engine (`tests/api/test_ws_secure_form.py` drives Submit
with `fake_cloud_computer.private_fill_hold` holding the fill, login cards' sign-in work, and Hand
back), report it, and keep the property as it is.

## Update it

When covered code changed:

1. Read the change against the actions above. Formatting, names, words and logging change
   nothing: go to step 4.
2. Change the model so each action again matches its code. What the code does between two
   `await`s is one action; don't split it or merge it. A new `await` inside an answer splits its
   action in two, with the check before it and the writes after.
3. Change a property only when the promise changed on purpose, and say where (the ADR, the
   commit). Add a break for any new check the code makes.
4. `uv run python scripts/formal.py check sign_ins`, commit the code, then
   `uv run python scripts/formal.py covers --update`, which rehashes the covered code of every
   model and moves `sync` to HEAD, and commit `formal/sign_ins/covers.json` on its own, so `sync`
   names a commit on the branch. Move it only after the model describes the code at HEAD; keep
   other models' records as they were unless you checked them too.

For drift across many commits, read `.claude/skills/maintain-formal-verification-skill/SKILL.md` and follow it.

## What it leaves out

- The Secret request (`api.secret_requests`): its Submit and Dismiss check the card and carry on
  in one transaction with no await, so they can't race this way. The saved login's Allow
  (`saved_logins.allow`) has Submit's shape and shares `carry_on`; it isn't modelled separately.
- A second task in the chat. After a Stop the user's message starts new work, whose run sends a
  later Submit down `carry_on`'s background path; the model follows one task. `waiting_on` refuses
  the stopped task there too.
- Whose browser the fill, Do it on the screen and Hand back work in: on Atlas's Chrome a chat's
  message may browse in an earlier message's Chrome (`tasks.browser_owner`,
  `docs/adr/2026-12-07-a-chats-next-message-carries-on-in-its-chrome.md`), and a Hand back naming
  that Chrome's task carries on the chat's newest message that browses there; the model's one
  task stands for both.
- Which fields a form has and which of them a fill misses: one value per form stands for all.
  Origins, the page's own sign-in button, the Vault's save, and the masking of values.
- A helper waiting on the user's Hand back under the work the user stops: their Stop of the work
  above it leaves it, and that work, waiting (`held_hand_overs`, `tasks.stop`'s
  `keeping_hand_overs`), and their Hand back carries it on. The model's Stop is a Stop of the
  task that asked, which ends its wait.
- Forget everything, a task that fails, the user's Continue after a Stop, and two windows
  pressing at once (`_ANSWERING` is checked and set with no await between, so the second press
  is refused).
- That a lost fill's value is really on the page: a lost answer counts as typed.
