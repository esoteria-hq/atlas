# A login card's sign-in fills the saved login first

Amended by `2026-11-18-the-chat-its-helpers-wake-is-still-the-users-turn.md`: the user's chat its
own helper's report wakes fills the saved login too.

A login card's own sign-in work used to have no Vault: it always asked the user to type the login
into its Secure Form, even when the Vault held one for that site. A routine's sign-in usually runs
out because the site's session ended, not because the password changed, so the user typed a
password Atlas already held. Grok Bot's routine run can't fill a saved login either, but it wakes
the main chat, which signs in with the saved Vault login first and asks the user only when that
fails (its `CHECK_VAULT_LOGINS` line and the sign-in skill's order).

So the card's sign-in work now has `ListVaultEntries` and `FillVaultLogin`, and tries the saved
login before the Secure Form. This keeps the rule of
`docs/adr/2026-10-29-a-run-nobody-watches-leaves-a-login-card.md` that a password is never used
while nobody is there to see what it signs in to. The card's work starts only at the user's
Continue on the card. That press is now kept as the work's direction (`login_cards.CONTINUED`),
and `FillVaultLogin` fills in that work only after it (`users_chat.user_is_there`). It also stops
filling once a run of the work ended other than on the user's own act. A page that isn't on the
login's sites gets nothing typed and the model is told to ask with the Secure Form: no "Also use
… on …?" row is asked there, since that row lives in a chat.

## Considered Options

- Keep the Secure Form only: rejected. The user typed a login the Vault held, every time a
  routine's session ran out.
- Fill from the Vault in the routine's own run: rejected, as before. Nobody is there.
- Trust any run of the sign-in toolset: rejected. Nothing but the toolset would show that the user
  started it, so a recorded press is the proof.
