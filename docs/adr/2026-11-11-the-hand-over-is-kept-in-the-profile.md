# The hand-over is kept in the profile

Each chat's hand-over (who holds its cloud computer from Take over until Hand back, for which
task, and the website cards the user chose to send themselves) is a row in the profile's
database (`store.screen_hand_overs`), not engine memory. In memory, an engine restart (a deploy,
a crash) while the user held the Screen lost both: after a reload the Screen offered no Hand
back, and a Hand back woke nothing, so the page they sent was never checked. Grok Bot keeps its
pending hand-over on its server too, in the agent's live state (`box_handoff_request_id`,
`~/code/atlas-studies/grokbot/changelog/trace-D.md:82`).

The chat has one hand-over at a time, as Grok Bot's agent has one pending hand-over. Send it
myself on a second card before the Hand back adds that card to it, and the one Hand back that
ends it has Atlas check them all once and keeps each card's ending, as a card group's one press
wakes Atlas once (`docs/adr/2026-11-09-one-card-for-many-approvals.md`). That Hand back may name
something else that asked for the Screen meanwhile (Atlas's own Take over request): it ends the
hand-over all the same, and when it carries that waiting task on, the task is told to check the
pages instead of a second turn starting beside it.

## Considered Options

- **Ask the cloud computer who holds it** (`/screen/control`) on each `screen.state`. The cloud
  computer already keeps its holder on its own disk (`control.json`), so after an engine restart
  alone the two agree; it cannot say what the Hand back should wake, and asking it on every chat
  open adds a round trip. Rejected: the stored hand-over wins. When the cloud computer says Atlas
  holds it but the row says the user does (the computer was replaced, or the engine stopped
  after the computer's hand-back and before the row went), the Screen offers Hand back and
  pressing it is harmless there: its hand-back does nothing to a computer Atlas already holds.
  The other way round needs the engine to stop between the computer's take-over and the row's
  write, a window this keeps rather than undo a row on a failed call; the user's next Take over
  writes the row.
