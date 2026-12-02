# A card's outcome is decided in the engine and drawn by the desktop

Status: accepted (2026-11-05).

What became of a card is decided once, in the engine, by `card_outcome(card)`
(`atlas/store/card_outcomes.py`). Its words are built in `atlas/api/outcome_views.py`, and every
card on the wire carries the result as `ApprovalCard.outcome`:

- its state: waiting, working, went, saved, expired, cancelled by a new message, denied,
  dismissed, withdrawn, failed, or can't tell;
- the word the user sees in each form, from the kind's yes word ("Booking…", "Booked", "Didn't
  book");
- its detail;
- a structured reason.

The model's line about a decided card (`harness/approval_outcomes`) is built from the same state.
The desktop draws the outcome and decides none of it.

Before this, the outcome was worked out twice: by the engine for the model, and by the desktop
for the user. The desktop did it partly by matching the engine's sentences:
`problem.includes("expired before anyone answered")`, `"new message"`, a `"Saved to "` prefix,
and "30 minutes" copied from the engine. The two sides disagreed. Instantly and app launches read
"Allowed" to the user while the model heard that the provider accepted them. The desktop also
replaced a website button's own word with "Send", and an expired card read to the model as
withdrawn by Atlas. The desktop's tests pasted the engine's sentences, and those copies drifted.

The reasons the desktop used to read out of the words are now stored as structure:

- an expiry with how long the card waited (`card_expiries.waited`);
- a cancellation by the user's new message (`card_cancellations`);
- a draft saved to a mailbox, naming the mailbox (an Outlook save had said Gmail).

The migration only adds, so the release before still runs on it.

## The wire only grows

The desktop and the server release separately, and the server can roll back
(`docs/adr/2026-10-10-desktop-updates-use-signed-packages-and-independent-releases.md`). So a new
desktop can meet a server that sends no `outcome`. `outcome` is optional and was added beside the
fields older desktops read (`status`, `problem`). For a card with no `outcome`, the desktop falls
back to the old derivation, kept in one file (`older-engine-outcome.ts`). That file is removed
once no supported server lacks the field.

## Considered options

- **Keep the outcome in the desktop and export the engine's words to it.** This would end the
  pasted sentences but keep two derivations, one for the model and one for the user, and they
  had already drifted.
- **Change the wire: replace `problem` with the outcome.** This would be cleaner, but an older
  desktop reads `problem`, and the release rule lets the two meet.

## Consequences

- The desktop's fake engine builds outcomes as the engine does. A file of real wire cards
  (`tests/api/card_outcome_examples.json`, written from the engine) is checked against both the
  fake and the older-engine fallback, so neither can drift.
- The engine's word tables reach the desktop through the generated contract (`YES_FORMS`,
  `CARD_REFUSALS`, `KIND_FACTS`, beside `HELD_ACTIONS`). No desktop source or test types an engine
  sentence.
- Home's results read Trail records, not cards. They carry their card's yes word
  (`TrailRecord.yes_word`) but not the whole outcome.
