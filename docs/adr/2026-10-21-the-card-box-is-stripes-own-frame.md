# The card box is Stripe's own frame

Billing moves into Atlas's own Settings › Billing, as Claude's does: the rep cancels, keeps their
plan and reads invoices there, with no trip to Stripe's customer portal. Changing the card is the
one step that takes a card number, so it uses Stripe's Payment Element: Stripe's own frame on
Atlas's page, holding the number so it reaches Stripe and never Atlas's server. This reverses
"Stripe stays the only page a card is typed on" (`.scratch/signup-and-billing/spec.md`) for that
one box. The website's security policy names Stripe's script and frame hosts only when a
publishable key is set in `gateway.json`, and only Atlas in the browser loads Stripe's script, from
the website bridge; the Mac app's window keeps its policy and opens the website's Billing at the
card step instead, because Stripe's script needs a secure web page and must not run inside the app.
With no publishable key, Update card opens Stripe's own card page as before.

## Considered Options

- Keep every billing step on Stripe's customer portal: rejected, because the rep leaves Atlas for
  every change, which is what the user asked to end.
- Stripe's card page for the card only, everything else in Atlas: kept as the fallback where no
  publishable key is set, but rejected as the design, since it still leaves Atlas for one step.
- Load Stripe's script in the Mac app's window too: rejected, because it opens the app's policy to
  a third party's code and Stripe needs a secure web page the app's window isn't.
