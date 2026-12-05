# Onboarding connects nothing

Status: accepted. Amended by `2026-12-05-welcome-has-one-key-and-onboarding-offers-the-mail.md`:
on a Self-hosted Atlas whose engine signs in to Google or Microsoft through Esoteria's built-in
desktop app, onboarding offers Connect your mail and calendar after Which AI, which the user may
pass with Not now.

Signing in to Atlas asks Google or Microsoft only who the user is (`openid email profile`), and
onboarding no longer connects the mail. On a Mac or Windows it is Let Atlas in with the computer's
own permissions; at the website it asks for nothing. The mail, like every app, is connected from
Connectors, and Home's Connect email opens it there. A first Google or Microsoft connection still
signs in as the email the user signed in to Atlas with, so its account chooser is skipped.

Until Google verifies Atlas, connecting Gmail shows Google's "unverified app" warning. A required
first step put that warning in a new user's first minute, before they had seen Atlas. Now the
sign-in shows none, and the warning comes when the user chooses to connect, under Google's sheet
note on how to pass it (choose Advanced, then Go to Atlas).

## Considered options

- **Keep the mail required in onboarding** (decided 2026-11-03). Atlas does little without the
  mail, but the warning greets every new user before anything else.
- **Keep the step and add Connect later.** Fewer screens to change, but onboarding would still
  open on the warning for anyone who goes on.

## Consequences

- A new user can reach Home with no mail connected. Home already says so and offers Connect
  email, and the first look for useful work waits for the mail as it did before.
- A just-paid Atlas still being built waits on the Plan's Setting up your Atlas screen rather than
  on onboarding's Connect, and goes on to onboarding once it is ready.
