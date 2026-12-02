# A run nobody watches leaves a login card

Amended by `2026-11-15-a-login-cards-sign-in-fills-the-saved-login-first.md`: the card's sign-in
work fills the login the Vault holds for the site first, once the user's Continue puts them there.
Amended by `2026-11-18-the-chat-its-helpers-wake-is-still-the-users-turn.md`: the user's chat its
own helper's report wakes is still their turn, so it fills the saved login.

A routine's run, Atlas's own work or an event's run sometimes meets a site whose sign-in has run
out. Until now Atlas's own work could show the Secure Form, which ended the run until the user
answered it on Approvals, and any of these runs could hand over the Screen the same way. The user
decided (October 29, 2026) that each run is its own session. A run stuck on a login does the rest
of its work and then leaves the login as a card on Approvals. It doesn't pause, and nothing checks
sign-ins when the routine is set up. Grok Bot has the same rule: a routine run can't fill a saved
login, card or other secret, because secure form filling needs the user.

So these runs no longer have `request_user_form`. Their `browser_ask_user` refuses a sign-in, and
`browser_fill` refuses any call outside the user's own chat, in code and before a value leaves the
Vault. Instead, `leave_login_card` keeps one card per routine and site. A later run while that card
is open reuses it. After the user's Dismiss no other card is left for a day, or until the routine
changes; work stopped any other way isn't a Dismiss. The card's own work is a small sign-in run:
the browser, the Secure Form and the Screen, and no Vault. It waits on the card until the user's
Continue, then opens the sign-in page and asks for the login on the card, so the form's targets
come from the page as it is when the user is there. The user's Submit or Hand back carries it on to press the
site's own sign-in button and check. Once the page shows the user signed in it says so
(`report_signed_in`), and only a run that said so takes the card off Approvals as it finishes;
saved sign-ins let the routine's next run in. Dismissing the card's Secure Form is the card's
Dismiss.

## Considered Options

- Pause the run on the Secure Form, as before: rejected. One expired login held back everything
  else the run could do, and a routine that runs hourly piled up paused runs.
- An engine-made form, with no model run, filled into a page the engine opens again on Submit:
  rejected, because a form's targets come from one snapshot. Pressing the site's own sign-in
  button after the fill also needs someone to read the page, and multi-step sign-ins (email, then
  password, then a code) don't fit one fixed form.
- Take over only, with Hand back trusted as "signed in": rejected as the only path. The spec gives
  the user the Secure Form on the card too, and a model reading the page after Hand back is what
  tells signed in from not.
- Fill a Vault login unattended: rejected. A password must never be used while nobody is there to
  see what it signs in to.
