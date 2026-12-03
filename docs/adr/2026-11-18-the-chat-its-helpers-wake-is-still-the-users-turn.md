# The chat its own helpers wake is still the user's turn

Amends `2026-10-29-a-run-nobody-watches-leaves-a-login-card.md` and
`2026-11-15-a-login-cards-sign-in-fills-the-saved-login-first.md`.

A chat can't open pages itself, so a sign-in the user asks for goes through a helper: the helper
opens the sign-in page and finishes, and its report wakes the chat to fill the login. Until now
that woken run didn't count as the user's own chat, because the chat's earlier run had ended
waiting on its helper. `FillVaultLogin` refused it, and the login filled only after the user
typed "fill it" (run 2026-11-18-13-32-14-45948). The user's own chat should fill there: what
decides a fill is whose chat it is, not whether the user typed this turn.

So a run of the user's chat whose earlier runs since the user's newest words ended only on the
user's own act or on the chat's own helpers (`waits.STILL_THE_USERS_TURN`) is still their turn.
The same rule gates `UsePasswordManager`, `FillSentValue` and `EnterSignInCode`, the other steps
of the sign-in order, so the woken chat can take each of them as the turn the user started could.
What stays refused is unchanged: a routine's, Atlas's own, a Wake-up's or an event's run; a
helper filling for itself; a chat run carried on
after Atlas answered, stopped, failed, or waited on a background command or a busy provider; and
work picked up after it lost its place. A saved card still fills only on the user's Pay.

## Considered Options

- Fill only a login named in the chat's work this turn (a Vault lookup, the helper's
  instruction): rejected. Such a rule bounds a helper, which Atlas never lets fill. A fill here is already held
  to the user's chat, to one login of the Vault's, to a page on that login's sites (anywhere else
  the user's Allow decides), and to Auto Review's check against what the user asked.
- Count any wake of the chat as the user's turn: rejected for now. A sign-in
  needs only the helper's wake, since the chat opens no page itself; a background command's news
  or a busy provider's retry carries no sign-in, so counting them would loosen every fill and buy
  nothing.
