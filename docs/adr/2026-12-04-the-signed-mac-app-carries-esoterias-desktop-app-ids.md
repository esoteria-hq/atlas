# The signed Mac app carries Esoteria's desktop app IDs

Status: accepted (2026-12-04). Amended by
`docs/adr/2026-12-05-the-app-hands-a-sign-ins-return-on-to-atlas-on-another-computer.md`: the app
also offers the IDs to the Self-hosted Atlas it connects to, so an Atlas installed by the one-line
command or on Linux gets them too.

A Self-hosted Atlas connects Google and Microsoft through the user's own app
(`docs/adr/2026-11-30-a-self-hosted-atlas-connects-apps-through-the-users-own-app.md`): a few
minutes in each vendor's console before Connect works. Esoteria has desktop-type apps with both
vendors, whose sign-in returns to a loopback address, so a user who downloads the Mac app could
press Connect, then Allow, and be connected. Their IDs can't go in this repository: Google's API
terms say developer credentials may not be embedded in open-source projects
(developers.google.com/terms, 4(b)(1)).

## Decision

- **The IDs live in GitHub secrets and only the signed build carries them.** The release
  workflow's Build signed packages step passes `GOOGLE_DESKTOP_CLIENT_ID`,
  `GOOGLE_DESKTOP_CLIENT_SECRET` and `MS_DESKTOP_CLIENT_ID` from secrets of the same names.
  `scripts/package-desktop.mjs` writes those it is given to a resource, `esoteria-apps.json`
  (`scripts/esoteria-apps.mjs`). A developer's or a fork's build has none and ships `{}`. An ID
  holding anything but letters, digits and `._~-` stops the build, naming the secret without
  showing it.
- **The app hands them to the installer it runs, and to nothing else.** Main reads the resource
  and adds each ID present to the installer's environment, not the plans' programs', and never
  logs one (`desktop/src/main/self-hosting/esoteria-apps.ts`). An unpackaged run reads the file
  where packaging writes it, `desktop/dist/identity/`, if a developer's build made one.
- **The installer keeps them in the profile's `keys.env`, where the engine reads its secrets.**
  Each name given replaces its earlier line; every other line, the Vault key above all, stays
  byte for byte, and a name not given keeps its line. The file stays 0600 and is replaced whole.
  The LaunchAgent's shell sources `keys.env`, so the installer leaves out an ID a shell would read
  as code. A first launch and every rerun after an app update
  (`docs/adr/2026-12-01-an-updated-mac-app-updates-the-self-hosted-atlas-it-runs-on.md`) end with
  the engine's restart, which picks them up.
- **What the engine does with them is its own.** It reads the three names from its environment
  (`atlas.config.secret`); with none, a user connects through their own app as before.

## Considered options

- **The IDs in the source, as most desktop apps ship them.** Google's terms forbid it for an
  open-source project, and every fork would then sign in as Esoteria.
- **The engine fetches the IDs from Esoteria's server.** A Self-hosted Atlas makes no call to
  Esoteria today, and a user who never signed in to Esoteria has nothing to fetch with.
- **The app passes them to the installer as flags.** Any process on the Mac can read another's
  flags (`ps`); the environment reaches only the installer and what it starts.

## Consequences

- **The IDs aren't secret from a user.** Anyone can read them from the signed app's resources or
  their `keys.env`. Google and Microsoft treat a desktop app's client as public; what the terms ask
  is that the project not publish them.
- **Which vendor gets one click is set by which secrets exist.** The developer chose on
  2026-12-04 to set both now: Google's 100-user cap, shared with hosted Atlas until Google
  verifies Esoteria's app, is acceptable meanwhile. Unsetting a secret needs no code change.
- **The Windows build carries the same resource,** unused: Windows runs no installer.
- **A user who installs with the one-line command, or builds from source, gets no IDs** and
  connects through their own app.
- **Not yet proven on a signed build.** Packaging runs only on a Mac or Windows, so the tests
  cover the resource writer, the app's hand-off and the installer apart.
- **The Mac build alone carries them.** The release's Linux AppImages run no signing step and no
  secret reaches their build (`tests/scripts/test_desktop_release_workflow.py`), so the IDs are
  passed only where `matrix.platform` is `darwin`; a Linux Atlas connects through the user's own
  app until that is decided otherwise.

**Amended 2026-12-05: the app also offers the IDs to the Atlas it connects to**
(`docs/adr/2026-12-05-the-app-hands-a-sign-ins-return-on-to-atlas-on-another-computer.md`).
Three lines above no longer hold:

- "The app hands them to the installer it runs, and to nothing else": main also offers them, over
  its own socket, to the Self-hosted Atlas the app connects to, on this computer or another, and
  that Atlas keeps them in its `keys.env`.
- "A user who installs with the one-line command … gets no IDs": once the signed Mac app has
  connected to that Atlas, it has them and connects in one click. One who builds from source and
  never connects the signed Mac app still gets none.
- "A Linux Atlas connects through the user's own app": a Linux engine the signed Mac app connects
  to gets the IDs the same way. The Linux app itself still carries none.
