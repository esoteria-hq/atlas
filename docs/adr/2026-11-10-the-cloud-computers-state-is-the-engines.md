# The cloud computer's state is the engine's

Status: accepted (2026-11-10). Follows [Every lifecycle is declared once](2026-11-10-every-lifecycle-is-declared-once.md)
and [The cloud computer publishes its wire as data](2026-11-05-the-cloud-computer-publishes-its-wire-as-data.md).

Who holds a task's mouse and keyboard, and what stage the cloud computer is at, are the engine's to
say. The engine pushes both in every `computer.update` to every window that follows the computer.
The desktop shows what it is told, and reports one thing back: that the user is typing.

## Decision

- **Every change of control reaches every session on the task.** Take over and Hand back were
  already engine requests whose answers name the holder (`ControlState`). The engine now tells every
  session on that task, not only the one that asked, and never a session on another task
  (`SessionUpdates.control_moved`, `holder_learnt`). A deleted task is Atlas's again
  (`SessionUpdates.forgotten`), as the cloud computer drops its holder with the task's folder.
- **Two hand-offs start on the cloud computer and report in their answer.** A demonstration
  starting gives the task to the user inside `/screen/teaching/start`. Its admission must refuse a
  task the user already holds, so a private sign-in is never recorded, which rules out the engine
  taking over first. A recording pauses mid-way, in a job the engine doesn't run, when a frame can't be
  taken safely. Atlas must stop at once, before any round trip. So both answers carry
  `control` (`TeachingCapture.control`, `CaptureResult.control`). The engine reads it from each
  teaching answer and each recording status check, every 0.5 s while a recording runs
  (`atlas/integrations/cloud_computer_recordings.py`).
- **Closing a task's browser doesn't take control** (`Control.retire`). Stop, delete and recovery
  close a task's browser through `Browsers.forget`, which used to take control for the user to drain
  Atlas's input, and saved that. So a task stopped while the machine slept, or during recovery,
  came back held by the user with no one told. While it closed, the Screen's viewer could also type
  into it. Retiring stops input under way at its next check, refuses new input and waits for what
  began, and leaves the holder as it was. Only the paths above move control.
- **The lifecycle is one declared set, stamped on every update.** `atlas/computer_lifecycle.py`
  declares `ComputerLifecycle` (sleeping, starting, recovering, updating, ready, out_of_hours,
  unavailable). The machine broker's answers, its client's `Waking`, the wake loop and the wire
  contract all read it, and `ComputerState` is that set plus `waiting_for_turn` and
  `rep_has_control`. `SessionUpdates` keeps the stage the newest word said: the broker's, or
  ready once the cloud computer answered work. It stamps the stage on every update as `lifecycle`,
  and a change reaches every session told before, the broker's own sleeps among them
  (`MachineWake.follow`, `SessionUpdates.heard`). The broker's own records stay as they are.
- **Typing is the one presence report.** While the user types in a chat whose cloud computer has
  worked for it, the desktop sends `computer.presence {session_id, intent: "typing"}`, at most once
  a minute. Only real typing counts: an edit that leaves nothing in the message box, clearing it
  among them, sends nothing. The engine wakes the computer early through the existing early wake
  (`MachineWake.present`, the gate `wake_soon` uses). That wake respects the month's hours, does
  nothing while the computer is known awake, and tells the chat's session (and every session told
  before) each stage of a start it sets off, read from the broker's status until it ends. A
  machine put to sleep idle boots still holding that sleep until a wake releases it, and the
  status says sleeping meanwhile, so this wake releases its own start with one more wake
  (2026-11-11, ticket 22). A status read while a wake of the engine's follows a start says that
  start's stage instead of sleeping, so it never wakes the machine itself. The engine wakes only for a chat that used the computer since it started. Opening a chat, focusing
  the window or the message box, and opening the Screen (Show included) only watch and never wake
  it (`docs/guides/desktop/screen.md`; `desktop/tests/renderer/screen-presence.test.tsx`).
- **The answer says what the engine did, and why** (Grok Bot's `intent_action` and
  `intent_reason`, `~/code/atlas-studies/grokbot/changelog/trace-D.md:124-129`), declared once as
  `PresenceAction` and `PresenceReason` in `atlas/computer_lifecycle.py` and read from what the
  gate did: `none` when the computer is awake already (`awake`: known awake, the broker answering
  ready, or no broker at all), the chat never used it (`unused`), or a report less than a minute
  ago asked the broker already (`too_soon`, a report's lifetime, Grok Bot's 60 s for typing;
  within it a refusal, the last answer's or the one a start it set off ended in, is said again
  rather than hidden behind `too_soon`);
  `in_flight` while an early wake it set off is still following its start, or the broker answers
  a start a step's wake had already set off; `woken` when this report set a start off; `refused`
  when the month's hours are used (`out_of_hours`) or it can't be woken (`unavailable`: no cloud
  computer, usage or pricing unknown, the broker refusing or breaking). `in_flight` and `woken`
  name the stage (`starting`, `recovering`, `updating`). It replaced a `waking` boolean that said
  true whenever the engine asked, even when the gate then woke nothing; no desktop read it.

## Why

Grok Bot's computer never takes control by itself. A hand-off is a request its server holds in the
chat's live state (`box_handoff_request_id`, `box_handoff_instruction`,
`~/code/grok-re/static/wire-schema.txt:6637-6638`), and it ends by its own call with a trigger
(`EndGrokBotBoxHandoffRequest {agent_id, request_id, trigger}`, `wire-schema.txt:4390-4398`). That
state is pushed to every window on the chat stream (`~/code/atlas-studies/grokbot/changelog/trace-D.md:82`).
Its computer has one run state, `SandBoxRunState {ABSENT, HIBERNATED, STARTING, RUNNING}`, carried in
`GrokBotBoxState` (`wire-schema.txt:6838-6846`; `~/code/atlas-studies/grokbot/COMPUTER.md:115-118`).
Its server decides sleep. The app only reports presence intents (typing among them, lasting 60 s),
and the server answers whether it prethaws (`changelog/trace-D.md:124-129`).

In Atlas the cloud computer took control by itself in three places, and the engine heard only at the
next Screen open (`.scratch/state-machines/issues/08-who-holds-the-screen.md`, Comments). The
stages were spread over the broker's records, the service's sleep hold and its recovery phase, and
each layer spelled the list again. Only the window whose work woke the machine heard it start.

## Considered options

- **The cloud computer stops taking control and the engine asks first, everywhere.** It suits Take
  over and Hand back, which already work that way. A demonstration's admission must check and take
  the task in one step. A recording's pause happens in the service's own job, where waiting for the
  engine would let Atlas keep acting. So those two report in the answer instead.
- **The cloud computer pushes holder changes on a stream the engine reads.** No such stream exists
  between them. The engine already reads every answer, so the answer carries it.
- **The engine asks `/screen/control` after any call that might have moved control.** That is one
  more round trip per call, and it relies on each caller remembering to ask. The answer can't be
  forgotten.
- **Fewer stages, Grok Bot's four.** Recovering and updating, out of hours and unavailable each show
  the user different words, so the set keeps them. The desktop reads it whole rather than in
  copied groups.
- **Presence from opening the Screen too.** Opening it only watches, by an earlier decision. A look
  at a sleeping computer shouldn't spend its hours.

## Consequences

- Every window on the same cloud computer sees the same stage. A machine waking for one chat shows
  "Starting…" in another chat that used it, and so does an early wake (a run starting, the
  user typing). A sleep the broker decides alone (idle, or at the month's hours) is seen as it
  happens (2026-11-11, `.scratch/state-machines/issues/22-sleep-seen-retries-money-checks.md`):
  the engine keeps one `follow` asked of the broker for as long as it runs, the broker answers it
  once the stop its watch decided has gone through, with the stage a status read then gives
  (sleeping, or out of hours with the reason a wake would give; a read says the same of a stop
  still under way, hibernation included), and the engine tells every session told before and
  forgets the computer was awake, so the next step's wake goes sleeping, then starting. Each
  answer carries a stamp the next ask names, so a stage decided between two asks, while the
  line was down or while the engine restarted, is answered at once; it stands until the
  profile's next wake or status read. The broker holds one follow per profile, the newest, and
  drops one whose engine hangs up. No poll of AWS or of the broker: the one ask waits, as Grok
  Bot's server pushes its computer's run state on the live state it streams
  (`~/code/grok-re/static/wire-schema.txt:6629-6646`, `6838-6846`). A stop the broker makes to
  heal a silent machine is not told.
- A new path on the cloud computer that moves the holder must say it in its answer, or go through
  Take over and Hand back. A browser that closes retires its control.
- Typing presence spends machine hours on a guess: a user who types and never sends wakes a
  sleeping computer, which then runs until the broker's idle sleep (today's rules, unchanged). The
  month's hours still cap it. To turn it off, have `screen_control.presence` answer `none` without
  asking `MachineWake.present`, or remove the `screen?.present("typing")` line in `Composer.tsx`. A
  setting would be a later change.
- A presence answer is for logs and later use: today's desktop sends the report and ignores the
  answer, and an older desktop that ignored `waking` ignores the new fields the same way. The
  words the user sees still come from `computer.update`.
- A change to the stages changes `atlas/computer_lifecycle.py`, regenerates the desktop's types,
  and fails `tests/integrations/test_cloud_computer_lifecycle.py` until the wire names the same set.
