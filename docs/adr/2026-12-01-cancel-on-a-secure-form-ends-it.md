# Cancel on a Secure Form ends it

Status: accepted (2026-12-01, ESO-687). Amends `2026-11-02-cards-take-grok-bots-layout-in-atlas-look.md`
(its Consequences line on the Secure Form).

The Secure Form's panel had Cancel and Submit, and Cancel only closed the panel: the form stayed
Open, its row stayed `waiting`, and the work kept waiting on an answer the user had already given.
The 2026-11-02 decision took the form's no away and left the user to decline by saying so in the
chat. Users press Cancel to decline, so the work never heard their no.

## Decision

Cancel in the panel is the user's no. It sends `secure_form.dismiss`: the form settles
`declined`, and Atlas carries on knowing they declined and that it shouldn't ask again now, in the
chat's run or as the work's next direction. The card reads Cancelled. It no longer reads Dismissed,
because Cancel is the key the user pressed. An uncertain form's Cancel does the same. The engine
already tells Atlas to read the page again before going on.

Escape and a click outside the panel only close it, and the form keeps waiting, so a stray click
never declines a sign-in. The form still offers no Do it on the screen, and writing in the chat
still ends a waiting form as before.

## Considered Options

- **Escape and a click outside cancel too.** Rejected: closing a dialog by accident would decline
  a sign-in the user meant to finish.
- **Keep the word Dismissed.** Rejected: the user pressed Cancel, and the card should say what
  they did.

## Consequences

- Cancel on a login card's Secure Form is that card's Dismiss (`store.login_cards`): no new login
  card for that routine and site comes for a day, or until the routine changes. Before, nothing in
  the app could reach that Dismiss.
- An inline form (no secret field) still has no Cancel: the user declines it by saying so in the
  chat.
- No engine change: `secure_form.dismiss` and its carrying on are as they were, and the sign-ins
  model already holds Dismiss as one of the user's answers (`formal/sign_ins`).
