# A draft ends with its card and is never redone

Status: accepted (2026-11-11). Amends
[Every card Atlas brings ends on time](2026-11-05-every-card-atlas-brings-ends-on-time.md): the
hourly tidy-up no longer redoes a card that holds a waiting draft, and a draft ends with its card
however the card went.

A draft on Needs you is one the user can still usefully send. Two rules make that hold for the
drafts of Atlas's own work:

- **A draft ends with its card.** The card already ends at its moment, its item's deadline or the
  end of the user's working day, and its draft went with it only when the card's own end stopped
  the work that made the draft. Now withdrawing a card, for whatever reason, lets go of every
  draft of its own work at once, however that work ended (stopped long before, or done). The
  withdraw stops the card's waiting work first, so ending its draft never wakes that work. Every
  five minutes, beside the card endings, code also ends any approval card of Atlas's own work
  still waiting though the work that made it was stopped (a card that never showed, or what
  earlier releases left), as Atlas's own dismissal with "Its work stopped, so this ended with it.
  Nothing was sent or done." Such a card can never go, whatever its kind: a draft, a held action,
  a money card or a sign-in. So old profiles need no separate repair, and running the pass twice
  changes nothing. A draft the user brought back is of work that wasn't stopped, so the
  pass leaves it.
- **A card holding a waiting draft is never redone.** The tidy-up's `StartWakeUp` for such a card
  is refused. Grok Bot never redrafts unasked: a discarded draft is "a decline and don't redraft
  unasked" (`~/code/grok-re/system-prompt/cards/CARD-PRESSES.md:617`). The refusal and the
  tidy-up's prompt say what to do instead. If what the draft offers has passed or no longer
  holds, the tidy-up withdraws the card saying why. If its source changed what the draft says (a
  new price in the CRM, a moved meeting), the tidy-up withdraws the card saying what changed and
  starts a Wake-up for its item afresh, whose new card brings a corrected draft. Otherwise it
  leaves the card to its end time. A draft about a new email on its thread still replaces the
  waiting one through its own Wake-up
  ([One reply card waits per thread](2026-10-25-one-reply-card-waits-per-thread.md)).

Code can't tell a re-date from a real change: the live tidy-up that re-dated Olivia's reply named
her Gmail thread and the calendar as its sources, as a real change would. So the line between
them is the model's judgment, set out in its prompt, and code only refuses the one-step redo. A
corrected draft therefore takes two steps the user can see: the old card withdrawn saying what
changed, then the new card.

Grok Bot's drafts don't expire ("Widget, draft card: No expiry found",
`~/code/grok-re/system-prompt/cards/CARD-STATES-AND-RELIABILITY.md:324`). The user chose otherwise
for Atlas's own work: a draft ends once its moment has passed, as every other card does. A chat's
drafts keep Grok Bot's rule and never expire.

Why: on the live profile `jordanatlas` (2026-11-11) a draft to Phil about a policy renewal had
waited 342 hours. The policy lapsed on 31 October, and the tidy-up withdrew the card on
7 November, but the card's work had been stopped on 30 October. The withdraw let go only of work
it stopped itself, so the draft stayed on Needs you. A reply to Olivia was redrafted every hour
on 9 November: each tidy-up found its first offered time "17 minutes away", started a Wake-up,
and the new card replaced the old one with fresh times, a new card each time at the top of
Needs you.

## Considered options

- **Update the waiting draft in place** with the new times, keeping its place and id. Rejected for
  now: the redo belongs to a new run with its own card and review, and moving its draft onto the
  old card's work crosses both. Leaving the draft to end at its moment is simpler, and the
  Open item's next check brings a new one only with news.
- **Let the redo through when it names a changed source.** Rejected: the re-dating tidy-up named
  its sources too, so code would let the re-date through.
- **A one-time migration that dismisses the stranded drafts.** Rejected: SQL would bypass the
  approval desk, which tells the open apps and lets go of what the card held, and it would miss
  the next draft stranded by a path nobody has found yet.
- **Give each draft its own expiry time.** Rejected: the card already has its moment, deadline
  and end of day, and the draft belongs to the card.

## Consequences

A draft the tidy-up would have re-dated now waits until its card's end time or until the tidy-up
withdraws it. A draft offering times leaves when its first time passes only if its run set the
card's `useful_until` to that time. Otherwise it leaves at the end of the day. Atlas's own
mailbox draft, if it saved one, stays in the user's mailbox as before.
