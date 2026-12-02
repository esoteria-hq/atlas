# The Screen

`screen.open` and the Screen's socket, and Screen requests and Hand back by task. Moved from `atlas/api/AGENTS.md`.

- `screen.open` answers a ticket from the user's cloud computer (4503, unavailable, without one or
  when it has no screen), and `WS /screen?ticket=…` (`screen_ws.py`, the profile's token as on
  `/ws`) relays bytes both ways to the cloud computer's own Screen socket with that ticket; it
  decides what of the user's input reaches its screen. Closed with 4503 when it won't open.
  `screen.take_over` and `screen.hand_back` give the user the cloud computer's mouse and keyboard
  and give them back (`computer.update` `rep_has_control` with `held_by` `user`, then `ready` with
  `atlas`, after the answer);
  `hand_back` with `continue_session` resumes the same waiting task after a safe handback,
  without inventing a user message. A `hand_back` naming its `ask` (the step's card key: a chat's
  `browser_ask_user` call id, a helper job's task id, or a website card the user sends
  themselves) keeps its `ending` under the chat that shows the card, the root task's session
  (`store/screen_endings.py`; a later hand back of the same ask replaces it); `screen.endings
  {session_id}` returns them (`{ask, ending}`, oldest first), so the card's settled line survives
  a reload, and `computer`: the `computer.update` the engine last told that chat
  (`SessionUpdates.told`, no broker call), on the route, holder and stage now, without its page or
  task so it never opens the Screen, or null for a chat not told since the engine started; a
  window following the chat again takes its stage from it until the next push. Each chat has one
  hand-over, Grok Bot's pending box hand-over
  (`~/code/atlas-studies/grokbot/prompts/real-system-prompt/cards/CARD-PRESSES.md:432`), a row in
  the profile (`store/screen_hand_overs.py`), so an engine restart keeps it
  (`docs/adr/2026-11-11-the-hand-over-is-kept-in-the-profile.md`): `take_over` (and a Secure Form
  done on the Screen) opens it with the task the user took the computer for, each Send it myself
  (`approval_cards.rep_sends_it`) adds its website card to its `asks`, whichever comes first, and
  `hand_back` ends it, whatever ask it names (the desktop names the newest thing that asked for
  the Screen, which may be Atlas's own Take over request), in one transaction with the endings it
  keeps. Every card in the `asks` of the hand-over it ended keeps its ending; with
  `continue_session` and no waiting task, Atlas wakes there once to check every page
  (`chat_wakes.after_sending_it_yourself`), and when the Hand back carries a waiting task on, that
  task's line tells it to check them instead (`card_wakes.sent_yourself_too`). A Hand back that
  ends no hand-over holding a card (one already ended, a race lost to another Hand back, or a card
  set aside before hand-overs were kept) wakes nothing and keeps no ending for a card sent
  yourself, so it never replaces the ending of the Hand back that did. A card the user sent themselves says where its
  hand-over stands, never "Dismissed" (`card_outcomes.sent_yourself`, worded in
  `outcome_views`): "You're sending it" while the hand-over holds it, then by the ending its Hand
  back kept, "Sent by you" (done), "Screen closed" or "Skipped"; the Hand back republishes each
  card it ended (`ApprovalDesk.restate`), so the chat changes as it happens and reads the same
  after a reload. The model's line about it stays the set-aside reason. The wake doesn't wait on the card being unheard: the Subagent's
  report usually wakes the chat first, and its Task note tells the model of the choice but not
  how the user's own send went. The sign-in and blocked hand backs need no hand-over: the task's
  own wait is theirs, and only a waiting task carries on. `screen.state {session_id}` is a chat's
  Screen for a window that opens the chat again or reconnects, which hears no `computer.update`
  from before: the cloud computer's last update for it, as `screen.endings` gives it, `holder` (`rep` from `take_over` until
  `hand_back`, from the hand-over, since an update told while the user holds it doesn't hand it
  back) with the `task_id` they took it for, `card_waiting` (a pending website card in the
  chat), and `ask` (the newest card the hand-over holds, for a reloaded window's Hand back to
  name). The last update lives in the engine's memory (`SessionUpdates`) and reads as none after
  a restart; the hand-over doesn't. The stored hand-over wins over the cloud computer's own
  holder (`/screen/control`) for `holder` here, which is never read for it: a Hand back the cloud
  computer already agrees with does nothing there. The `held_by` each `computer.update` carries
  is still the cloud computer's own, per task. `computer.presence {session_id, intent}`
  is the user about to need a chat's cloud computer (`typing` in the chat; opening the Screen only
  watches, so it is no presence): the engine wakes it early (`MachineWake.present`, the early
  wake's gate, gated by the month's hours, telling the chat's windows each stage of a start it
  sets off) only when that chat used it since the engine started, and answers what it did and
  why, Grok Bot's shape: `{action, reason}` (`PresenceAction`, `PresenceReason`, declared in
  `atlas/computer_lifecycle.py`): `none` (`awake`, `unused`, or `too_soon`: a report less than a
  minute ago asked already), `in_flight` or `woken` with the start's stage, `refused`
  (`out_of_hours`, `unavailable`). Within that minute the broker isn't asked again, but a refusal
  (the last answer's, or the one a start it set off ended in) is said again rather than
  `too_soon` (`docs/adr/2026-11-10-the-cloud-computers-state-is-the-engines.md`).

Screen requests may name task_id; foreign/deleted task selections refuse before control changes.
Hand back returns the selected task and a typed continuation receipt: not requested, not waiting,
queued or refused. Queued is admission, not proof that a run started or a fresh page was read.
Task views expose the exact completed human request with sign-in/verification/manual purpose.

An admitted Screen handback records the actual control-return action in the task's authenticated
directions, atomically with continuation. The next Task note asks for fresh page/app inspection
and does not claim sign-in or completion. It adds no invented user chat message.
