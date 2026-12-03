# Words about a card need a card

Amends [Atlas talks only through SendToUser](2026-11-02-atlas-talks-only-through-send-to-user.md)
and [Atlas's cards are written by Atlas and checked by the engine](2026-10-15-atlas-cards-are-written-by-atlas-and-checked-by-the-engine.md).

Atlas told the user things about its own work that weren't true. A chat said "the card's below"
for a Slack post when no card was made (E102). A Wake-up's result card said a Linear comment
"posts when you approve", with no comment card behind it (D2, trace aeb792ff…). A chat said
nothing went out this month while What Atlas did listed three emails (D1, trace 44573907…). Atlas
had no tool to read that page.

Atlas's cards are made by the tool that proposes them, not listed by the message, so a message's
words can claim a card that no tool made. Atlas checks those words
(`atlas/tools/card_claims.py`):

- **A chat message.** `SendToUser` refuses words that point at a card, such as a card or button
  below or above, "connecting Gmail below", "here's a card you can edit", "I've put it up as a
  card", "your draft card", "when you approve" or "waiting for your approval", unless a call of the
  current turn made a card or one of the chat's approval or Connect cards still waits on the user.
  The refusal names the tool that would make the card. Nothing is sent, so the model either makes
  the card first or says the actual state. Words about cards in general pass ("a draft card is how
  Atlas shows you an email before it goes", the answer to "what's a draft card?"), and so do honest
  words about a card that couldn't be made ("it can't sit as a card yet", "I'll set it up as a card
  once email is connected").
- **A result card of Atlas's own work.** `PublishResultCard` refuses the same words unless an
  approval card or a question of that work waits. That is the check it already made the other way
  round: a result may not say nothing waits while an approval waits.

The first patterns missed a chat that said "Connecting Gmail below so the draft can go up as a
card you can edit and send" before any card was asked for, and no card followed (trace ab13fc49,
2026-11-07). They also refused any message naming a "draft card", so an answer explaining what a
draft card is could not be sent. The patterns now look for words that place a card (below, above,
here, up) or say Atlas has put one up, and leave the bare name of a kind of card alone.

The check is there because the model made exactly that claim with no card behind it.

## Two mechanisms

Atlas now has two checks on what a message says about cards, for two kinds of card:

- **Info cards show by id**
  ([Info cards show by id](2026-11-07-info-cards-show-by-id.md)). A tool that found a story gives
  its card an id, `SendToUser` lists it, and a send whose words restate a listed card is refused.
  The card exists because the tool made it, so nothing has to check a claim about it.
- **Draft, approval and Connect cards are made by the tool that proposes them.** Nothing lists
  them by id, so a message can claim one that no tool made. The check refuses that claim unless a call of the turn made a card or one still waits. A
  send that lists info cards skips it, because it does show cards.

The verified-state line was already in `SendToUser`'s description: "Say
'done' only once the end state is verified; otherwise name the actual state (drafted, sent,
waiting, blocked)". This change doesn't touch it.

The chat also gets `ReadTrail` (`atlas/tools/trail_read.py`). It reads What Atlas did for a period
of days: what went out, to whom, on whose say-so and whether it went with no card. So "what did
you send?" is answered from the record. It reads the records the page lists (`store.trail_kept`, which the page now reads too). What Atlas
learned stays RecallMemory's.

## Considered options

- **A `cards` field on SendToUser with tool-given ids.** Rejected for draft,
  approval and Connect cards. Atlas's desktop already shows each of them under the call that made
  it, so listing ids would change nothing the user sees. The words would still need checking,
  because the false claims were in the words. Info cards do show by id now
  ([Info cards show by id](2026-11-07-info-cards-show-by-id.md)): their data comes from the tool
  that found it, not from the model.
- **Only the prompt.** Rejected. The rule against saying what isn't so is already in the prompt,
  and the model broke it anyway.

## Amended 2026-11-13: nothing is said about a card that holds the turn

While a launch's approval card waited, a chat sent "The job for your sales onboarding site is set
up and waits on your OK to run" and then "The job's still waiting on your approval card", in the
turn that raised it (ticket 33, Mac run 2026-11-12-19-49-46-84518). The held call's own result had
told it to: "If you mention this work before they answer, say it waits on the user's card".
An approval or money card holds the turn until it is answered, so nothing should be said beside
it. So
`SendToUser` now refuses words that point at a card while an approval or money card the turn
raised still waits (`card_claims.holds_the_turn`, the same turn lock that stops new effects), and
the held call's result, the Auto Review card's and the lock's no longer ask for such a message.
A draft or Connect card the turn made still lets such words go: a draft lets the turn carry on
(`2026-10-30-chat-cards-follow-one-card-workflow.md`).

The same holds for words the run ends on without `SendToUser`, which the harness sends for it when
the turn has been quiet. A live run refused "approve it on your Mac and I'll pick it up from
there", and the run then ended on "Ending my turn here, the card carries the ask.", which was
delivered under the waiting card (run 2026-11-12-21-41-51-87752, case 1). The refused send was a
step that sent nothing, so the turn counted as quiet again. Now, while an approval or money card
the turn raised waits, nothing the run ends on is sent for it, whatever else the turn did: a
refused send, a read after the card, or the undelivered-reply reminder. The answer on the card
wakes the run. The engine's stall notice still goes.
