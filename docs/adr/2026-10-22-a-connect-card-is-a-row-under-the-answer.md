# A Connect card is a row under the answer

Atlas now offers to connect an app whenever it would do the request clearly better, not only when
the request can't be done without it, so the Connect card is an offer at the end of an answer far
more often than a blocker. As a stuck card in the one card frame it read "Stuck", sat under the
step line above the answer, carried a Grow/Save/Answer line and had the weight of an approval card.
It becomes one row under the reply's words: the app's mark, Atlas's words for why, Connect and a
quiet Not now. Settled, the row says which account and workspace answered it (or that the app
isn't connected), so a wrong account shows in the chat. This is the one card that leaves the card
frame (`.scratch/card-system/spec.md` decision 14 put it there).

The engine also guarantees the answer above it: the card ends the run, and a model sometimes asks
for it with no words (3 of 6 live runs on 2026-10-22, and still 1 in 4 with the tool reworded), so
a run that ends on a Connect card with no text makes one more call without tools asking for the
answer (`loop.run_turns`, `prompt_text.ANSWER_BEFORE_THE_CARD`).

## Considered Options

- Keep the card frame, fix its words (no "Stuck", a title saying what the user gets): rejected,
  because a full card for a one-line offer stays heavier than the answer it follows.
- A Connect card only for an app not yet connected: rejected the same day. An app connected to
  the wrong account or workspace (a user's Linear) left Atlas only words. A card may now name the
  account or workspace the work needs, for an app already connected; only a connection whose
  address, workspace or CRM account (or the account's email domain, for an app with no
  workspace) matches it in full answers the card, never a part of a name (a resource's own read is not
  checked: per app, and the next run reads it anyway), and one that misses it is shown in the row,
  which asks again while the task waits.
- Make the answer-first rule a prompt rule only: rejected, because rewording the tool left one
  empty answer in four.
