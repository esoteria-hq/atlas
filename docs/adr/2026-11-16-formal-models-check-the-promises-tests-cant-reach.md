# Formal models check the promises tests can't reach

Status: accepted (2026-11-16).

Some of Atlas's promises hold only if events never arrive in a bad order: a card group's press
wakes its chat once, and only after every card has its outcome; a request key runs once through
retries and reconnects. Others hold for every input: no setting lets a payment, a permanent
delete or an access change go without a card. A test checks the cases someone wrote down. A
**formal model** checks them all: a TLA+ model, which TLC checks in every order within its
bounds, or a Lean proof, which holds for every input. Atlas keeps them in `formal/`, one folder
per model.

Grok Bot does the same: "TLA+ models of major flows (notifications across devices), Lean proofs
of some algorithms (their list virtualization), and property-based testing of the UI with
Bombadil" (`~/code/atlas-studies/grokbot/DUNE.md:175-177`, from Lauren Tan's talk "All Code Is
Slop (Except Mine)"). Atlas already runs Bombadil (`explore.yml`).

Each model folder holds the model (`<Model>.tla` with its bounds in `<Model>.cfg`, or
`<Model>.lean`), and two records `scripts/formal.py` reads:

- **Breaks** (`breaks.json`): edits to the model, each the way the code could break, with the
  property TLC must then report violated, or the theorem whose proof must then fail. A model
  whose breaks no longer fail proves nothing, so `scripts/formal.py check` runs each one after
  the model passes.
- **Covers** (`covers.json`): the files and functions the model describes, a hash of each, and
  the commit it was last confirmed against. When covered code changes, `python-static` and the
  pre-push check fail until the model is brought in line (`/maintain-formal-verification-skill`)
  and the record is refreshed (`scripts/formal.py covers --update`).

A Lean proof covers its model, not the Python. So a Lean model also prints a **table**
(`table.json`): its answer for representative cases under every setting, which a Python test
runs the real code on and must match, and which `scripts/formal.py check` holds to what the
model prints.

TLC, the Java it runs on, and Lean are pinned by URL and checksum in `scripts/formal.py`, which
installs them into `~/.cache/atlas-formal`, so the Mac and CI run the same versions with nothing
installed by hand. CI's `formal` job runs `scripts/check formal` when a model or `scripts/formal.py`
changes (`scripts/ci_changes.py`). Each model has a project skill that says how to run it, read a
violation and update it (the first: `.claude/skills/formal-card-group-press/`; the socket's two
share `.claude/skills/formal-chat-socket/`).

The first model, `formal/card_group_press`, found that a card tried again while its press still
waited was never reported to the chat: the press kept the card's first outcome. That is fixed
(`GroupPresses.going_again`). The first proof, `formal/action_floor`, found that the edit policy
took a write that changes access (Share a file) or puts a list into a campaign for an ordinary
edit, so on the user's request only Auto Review stood between it and no card; the share kept its
card only because its tool isn't scope checked. `edits.ordinary` now excludes both.

Grok Bot's first model is its notifications across devices; Atlas's match is the socket between a
window and the engine, in two models. `formal/chat_events` found that a card's events and a title,
which reach every socket of the profile, could reach a window that had just reconnected before its
catch-up did: the window moved its cursor past them and then dropped the events the drop had
missed as seen. A window now holds an event that comes ahead of its cursor until the ones before
it arrive (`FollowedSessions`), as Grok Bot's applies only the next one
(`~/code/atlas-studies/grokbot/DUNE.md:127-129`). `formal/request_keys` found that a press sent
on a socket the window gave up on can reach the engine after the new socket asked about it, so
"not received" let the key go and a press again ran it a second time. The window now keeps the
key (`RequestKeys.unreceived`). A chat message had the same fault under its own id: sent again
after "didn't reach Atlas", it went under a new one. A message and a correction now go under their
intent's key too, and a step the engine says it never had (`NeverReceived`) keeps it.

The lifecycles declared in `atlas/store/lifecycles.py` and its siblings got a model per subsystem
(2026-11-18), each with its skill and a user-flow chart (`formal/FLOWS.md`, drawn by
`/statechart`). `formal/task_runs` and `formal/money` found nothing: the user's Stop holds through
a late run end, a restart and a card decided later, and a purchase is paid only on a yes of the
user's and never again blind. Five found bugs, each now fixed with a test that replays its trace:

- `formal/campaigns`: an email or launch approved before a Pause or Stop still went out once its
  turn in the provider's pace came, since the campaign was checked only before the wait. A paced
  request is checked again after it (`errors.still_allowed`).
- `formal/chat_cards`: a card decided during the chat turn's last model call never woke Atlas, a
  send settled after a restart was never told, and two looks could tell one outcome twice. A turn
  that ends with an outcome it missed now wakes the chat (`ApprovalDesk.turn_ended`), the start-up
  look wakes it, and a wake tells only an outcome Atlas hasn't heard.
- `formal/sign_ins`: a Secure Form's answer finishing after its awaits carried on work the user had
  stopped, or answered a later card. `sign_in_answers.carry_on` reads again that the work still
  waits on that card.
- `formal/routines`: a Resume pressed while a Pause waited on the cloud computer left the routine
  shown on with its runs held for good, and Try again on an earlier stopped run started it beside
  a later one. A Pause now writes everything before it waits, and a run waits while another of its
  routine's runs is at work (`routines.blocked`).
- `formal/wake_ups`: a Next check that came due while a check ran was cleared, a check's run was
  stopped by the Next check it set itself, and a deleted chat's Comeback check was lost to a
  restart in the middle of the delete. `next_checks` keeps a check written since its row fired and
  lets its own run carry on past it, and the next engine hands such a check back
  (`comebacks.hand_back_left`).

## Considered options

- **Run TLC on every change to covered code.** Rejected: the model doesn't read the code, so a
  rerun after a code change checks the same model and passes. The covers record makes the change
  reach a person or agent who reads the model against the code instead.
- **Trace validation** (log the real code's steps and have TLC check each is a step of the model).
  Not now: it ties the model to the code mechanically, but needs logging in the engine and a
  trace format. The covers record and the breaks are the cheaper first step.
- **A Lean proof checked against the Python by a test alone.** Rejected: a table only the test
  reads could drift from the model unseen; `check` regenerates it from the model each time.
- **Mathlib.** Not needed: the proofs are case splits closed by `simp` and `bv_decide`, which
  ship with Lean.
- **Java from `actions/setup-java` in CI.** Rejected: the Mac would run another version, and a
  model that passes in one place should pass in the other.

## Consequences

- A change to covered code (for the press: `group_presses.py`, `decide_all`, and the desk's
  decide, dismiss, carrying out and Try again) fails the static checks until someone confirms the
  model still describes it. Most such changes need only `covers --update` after reading the model.
- The first `scripts/formal.py check` on a machine downloads about 50 MB (Java and TLC) and 570
  MB of Lean, 2.8 GB unpacked; unpacking Lean needs `zstd`. CI caches Java and TLC and fetches
  Lean each run.
- A model passing covers only its bounds and what it describes; each model's skill says what it
  leaves out.
