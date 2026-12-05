# Welcome has one key, and onboarding offers the mail

Status: accepted (2026-12-05). Amends "The sign-in stays" in
`2026-12-03-a-macs-first-launch-sets-atlas-up-on-that-mac.md` and
`2026-11-05-onboarding-connects-nothing.md`.

Where Atlas can run on the computer (a Mac, a Windows PC or Linux), Welcome showed three keys that
did the same thing: Run on this Mac, Continue with Google and Continue with Microsoft. The two
sign-ins went through Esoteria's server, connected no mail, and kept a key that nothing read
(`esoteria-sign-in.json`). Users read Continue with Google as connecting Gmail, and then Home
asked them to connect their email. The developer approved this design on 2026-12-05.

## Decision

- **Welcome has one key, Get started**, focused, which sets Atlas up on this computer as Run on
  this Mac did. The line under the heading says Atlas runs on the user's computer, and the line
  under the key that it's free on their Claude or ChatGPT plan, or an AI key. No sign-in shows
  there. Where Atlas can't run on the computer, Welcome keeps Continue with Google and Microsoft
  as before.
- **The kept sign-in is gone.** With nothing writing or reading it, `esoteria-sign-in.ts`, its
  stored value and the verify fault that stood in for it are deleted. A browser sign-in saves to
  `client.json`, as on the hosted path.
- **Onboarding offers one connection.** On a Self-hosted Atlas whose engine signs in to Google or
  Microsoft through Esoteria's built-in desktop app
  (`2026-12-04-a-self-hosted-atlas-connects-google-and-microsoft-through-esoterias-built-in-app.md`),
  Connect your mail and calendar follows Which AI and comes before Let Atlas in (on Linux, before
  Home). Each row's Connect starts the sign-in Connectors uses, straight to the provider and back
  to this computer. A connected row says Connected and as whom. Where no built-in app signs in (a
  fork's build, or Esoteria's server) a provider not yet connected has no row, as Connect would
  first need the user's own app, whose setup belongs to Connectors.
- **A connected provider always has its row.** Google or Microsoft already connected, through the
  built-in app or the user's own, shows as Connected with its account, so a user who set up their
  own app sees their mail is in place. The step shows while any provider has a row, and is skipped
  when none has.
- **Nothing is kept for the step.** Not now and Next both go on. Onboarding reads its steps from
  the engine, as Which AI does (`app/onboarding/steps.ts`). A window reopened before onboarding
  finishes offers the step again, and finishing onboarding is already kept.

## Considered options

- **Keep the sign-in for later zero-setup connections** (the 2026-12-03 reason to keep it). The
  built-in desktop app gives those connections with no Esoteria account, so the sign-in no longer
  leads anywhere.
- **Make Continue with Google connect Gmail.** One press would do both, but the user would sign in
  before Atlas is set up and before it has an AI, and Google's unverified-app warning would be the
  first thing they see.
- **Show the step only where a built-in app signs in.** A user who connected Google through their
  own app, on a build without Esoteria's, would never see that onboarding knows their mail is
  connected, and the rule would turn on how the mail was connected, which the user can't see.
- **Remember a skipped step.** It saves one screen only when the window closes between that step
  and the end of onboarding, at the cost of a stored value with an owner.

## Consequences

- The unverified-app warning `2026-11-05-onboarding-connects-nothing.md` kept out of the first
  minute can now show in onboarding, but only after the user presses Connect.
- Home still offers Connect email while no mailbox is connected, so Not now loses nothing.
- An `esoteria-sign-in.json` written by an earlier build stays in the profile, unread.
