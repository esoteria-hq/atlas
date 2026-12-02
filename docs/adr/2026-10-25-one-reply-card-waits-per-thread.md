# One reply card waits per thread

In the competitor study's live run (`.scratch/competitor-study-2026-10-24`, cards D-13 and D-132)
one email got five reply cards and one call three different sets of proposed times, from
different runs (the first pass, a chat, a round). Approving two would have sent contradictory
answers to a real person. The prompt already asked Atlas to join an existing card, and nothing in
code stopped a second one; each run saw only its own cards.

So the engine keeps one reply card waiting per email thread or Slack thread in each account. Once
a step's reply card stays for the user (a Subagent's draft or a round's withdrawn card never
counts), the reply still waiting on that thread is withdrawn, decided by nobody, saying "Replaced
by a newer reply Atlas drafted on the same thread.", and the step's result names it. The one
exception is a waiting reply that is the user's: one they changed (reworded at their word), or
one they have open in its editor now. It stays, and the newer one is withdrawn instead, the step
answering with the user's version. A step that made a card,
and every read of an email thread, also hears the cards still waiting and the open Open items
about that thread and its people, as plain facts. Atlas's own Gmail or Outlook draft in a thread
is kept to one the same way, updated rather than saved again while it is still as Atlas left it;
a draft the user changed since is theirs, so nothing is saved over it and the step says so. A
step's reply cards are all decided before any is withdrawn, so a step whose replies meet the
user's changed reply on one thread still replaces the older reply on another. Which thread a card
replies in is said in one place (`store/card_threads.py`), so Slack threads get the same facts as
email threads.

Words typed in a card's editor live only in the app until the user presses its key, so the engine
can't see them. The app tells it instead (`approval.editing`, no click): while a card has edits
open in it (its editor, or files taken off), the app holds it as the user's for 60 seconds at a
time and says again at a third of that; closing the editor lets go, and a hold the app stops
renewing (it quit, the computer slept) lapses by itself. The engine keeps the holds in memory, by
card and editor: they say what is on the user's screen now, and after a restart the app's next
renewal holds the card again.

## Considered Options

- A decision object keyed by thread or open question, every card and draft reading from it:
  deferred. It would also keep answers consistent across different recipients, but touches the
  card store, Wake-ups and chat at once.
- Refuse the newer reply while one waits: rejected. The newer run usually knows more (a later
  email, the user's latest words), so the older card is the stale one.
- Group sibling cards on Approvals for the user to pick: rejected. The user still compares
  drafts Atlas should not have made twice.
- A prompt rule only: rejected; the prompt already said it and it failed live.
- Save the editor's words onto the card as the user types: rejected. Every keystroke would
  rewrite what the card would send (half-typed addresses included), reach every client, and pass
  the edit checks meant for a finished edit; and an editor opened but not yet typed in would
  still be replaced.
- Hold a card for as long as the socket that opened its editor stays connected: rejected. The
  socket drops and reconnects (sleep, the network, an engine restart) while the editor stays
  open, so every reconnect would have to say each open editor again; a renewed lease does that by
  itself, and lapses once the app is gone.

## Consequences

A card can leave Approvals without the user deciding it; like any withdrawn card it did nothing,
so What Atlas did doesn't list it, and its run hears it as dismissed with the reason. Two answers
to the same person in different threads, or a new email that starts a conversation (Find a
time's offer), are not replaced; each run hears of the other through the facts instead.
