# A Mac's first launch sets Atlas up on that Mac

Status: accepted (2026-12-03). Amends "Welcome keeps the sign-in and adds a skip" in
`2026-11-30-the-mac-apps-first-launch-sets-up-a-self-hosted-atlas.md`. "The sign-in stays" was
amended by `2026-12-05-welcome-has-one-key-and-onboarding-offers-the-mail.md`: Welcome has one
key, Get started, and the kept sign-in is gone.

Atlas is going public, and a person who downloads it, from the website or with the one-line
installer, runs it on their own Mac. The first launch still asked them where Atlas should work,
on this Mac or in Esoteria's cloud, after they signed in. For a downloaded Atlas that question has
one answer, and asking it adds a page that only slows the person down.

## Decision

- **No Where should Atlas work?** On a computer that can run Atlas itself (a Mac, or Linux: the
  Linux AppImage as well as a development run), Welcome's Continue with Google or Microsoft goes
  straight to Setting up Atlas on this Mac (on this computer, on Linux), as Run on this Mac
  does. The page, its cloud choice (`chooseCloud`) and the check behind it
  (`signedInWithEsoteria`) are gone.
- **The sign-in stays.** It is still kept apart from `client.json` (`esoteria-sign-in.json`), so it
  says who the user is and connects nothing; the installer writes the connection.
- **Welcome drops its cloud line.** "To use Esoteria's cloud, sign in with your work account." no
  longer holds, so Welcome says only that Atlas runs free on the Mac.
- **Windows is unchanged.** Atlas can't run there, so a sign-in connects to Esoteria's server and
  opens Atlas again, as before. (Since amended: a PC sets Atlas up on itself too,
  `2026-12-03-a-windows-pcs-first-launch-sets-atlas-up-on-that-pc.md`.)

## Considered options

- **Keep the page with On this Mac alone.** A choice of one is a page to click through.
- **Remove the sign-in from Welcome.** The developer kept it: it is where the zero-setup app
  connections of the 2026-11-30 decision will come from.

## Consequences

- A Mac or Linux first launch can no longer connect to Esoteria's cloud. A person who wants it
  signs in on a computer already set up for it, or a later setting moves Atlas between the two.
- The kept sign-in has no reader in the app until the zero-setup connections use it.
