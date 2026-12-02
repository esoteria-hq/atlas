# The engine sends each chat's turn state

Status: accepted (2026-11-10).

The desktop used to work out whether a chat's turn was at work, stopping or waiting from loose
flags (the chat store's `running`, each reply's `status`, the composer's own `stopping`, the job's
task reads), which could disagree: a run held on an approval card showed the moving orb and the
Stop key, and a refused Stop could leave the key stuck. Now the engine says it, Grok Bot's way
(`GrokBotAgentLiveState`, `~/code/grok-re/static/wire-schema.txt:6629-6646`): one `turn.state` per
chat, a state from one declared set (`atlas/api/contracts/turns.py`: idle with how the turn ended,
working, stopping, held, or waiting on the user for an answer, a card, a check of whether an action
went, a sign-in or Hand back), the turn's id (its task), when it was built and how long a client
keeps it. The engine builds it from what it already stores (`atlas/api/turn_states.py`: the run
going, the user's Stop, the task's status and wait, the held actions' cards waiting) and keeps no
copy of it. It sends it when it changes (a run starts or ends, a card is raised or decided, a Stop
is taken or refused), again every 30 seconds while the turn is at work, and afresh after each
`session.resume` and `session.events.since` answer. The desktop's composer, Stop key, Status line
and replies read it alone (`desktop/src/renderer/store/turns.ts`), and a turn at work it hears
nothing more of within `fresh_for` (90 seconds, Grok Bot's) goes back to idle, Grok Bot's
staleness timer, so a quiet engine never leaves a chat stuck.

`turn.state` is a snapshot, so it travels as a profile event does: unnumbered, never kept for
replay, and sent only to the clients following the chat. In a client's outbox it sits outside the
events' bound, and a newer one for the same chat takes the place of one not yet written, so a slow
client never falls behind on turn states and never sees an old one after a new one.

## Considered options

- **A numbered session event.** It would be replayed in order with the rest, but every replayed
  copy but the last is stale, each takes a place in the replay buffer and the outbox, and a
  reconnect needs a fresh one anyway.
- **Store the turn state on the task.** One more column every writer of a task's status would have
  to keep in step, the very drift the declared lifecycles removed
  (`2026-11-10-every-lifecycle-is-declared-once.md`).
- **Leave it to the desktop's task reads.** A read every second while a turn works, still blind to
  a held action's card inside a run.

## Consequences

- An older desktop ignores `turn.state`. A desktop facing an older engine hears none for a chat and
  reads its turn as before: a reply streaming or the job working is at work, Forget everything's
  hold is held, a cloud effect awaiting reconciliation waits on the user's check (`fallbackTurn`).
- A turn that answered and left a held action's card waiting reads waiting on that card until the
  user decides it; a question the run asked stands over its cards.
- Clients that test the event stream (`tests/api/rpc.py`) skip turn states unless they ask for
  them (`Rpc(socket, turn_states=True)`).
