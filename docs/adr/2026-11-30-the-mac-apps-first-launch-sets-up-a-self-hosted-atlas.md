# The Mac app's first launch sets up a self-hosted Atlas

Status: accepted (2026-11-30, ESO-613). Where should Atlas work? and its cloud choice were removed
by `2026-12-03-a-macs-first-launch-sets-atlas-up-on-that-mac.md`: a sign-in now sets Atlas up
on this Mac too.

A person who downloads the Atlas Mac app should get Atlas running on their own Mac, on their own
Claude or ChatGPT plan, without opening Terminal. Step 1
(`docs/adr/2026-11-29-a-self-hosted-atlas-installs-with-one-command.md`) made the one-line
installer that a program can run. This is step 2: the app runs it. Step 3 is a download page. The
developer approved the five screens on 2026-11-30 (the Design artifact "Atlas first launch").

## Decision

- **Welcome keeps the sign-in and adds a skip.** On a Mac, Welcome offers Continue with Google or
  Microsoft and "Skip, and run Atlas on this Mac". Both go on to "Where should Atlas work?": On this
  Mac, or In Esoteria's cloud. After a skip only On this Mac is open, with Sign in back to Welcome.
  Choosing the cloud is the hosted path as it was: the app connects and opens again.
- **A first launch's Esoteria sign-in is kept apart from `client.json`.** It goes to
  `esoteria-sign-in.json` in the profile, and only says who the user is. Choosing the cloud writes
  `client.json` from it; choosing this Mac leaves `client.json` to the installer. A sign-in never
  overwrites a self-hosted `client.json`: its key is kept apart there too
  (`desktop/src/main/self-hosting/esoteria-sign-in.ts`). Signing in again to Esoteria's server
  still replaces the key in `client.json`, and Windows keeps today's path. The kept sign-in is
  where zero-setup app connections will come from later.
- **The app carries the installer.** The packaged app holds `scripts/install.sh` from its own
  commit in its resources and runs it with `--no-app --machine`, in the user's login environment
  with a full PATH (an app opened from the Dock gets launchd's short one) and the app's
  `ATLAS_HOME`. Its step lines become the checklist; its exit code becomes plain words with Try
  again. Exit 3 on a Mac (no Apple command line tools, so no git) offers to ask macOS for them.
  Once it is done, Next opens Atlas again, since main makes its own lines to the engine as it
  starts. While it runs, an update waits, and quitting stops it. Later (2026-12-04): the signed
  app also gives it the IDs of Esoteria's desktop apps from its build, which it keeps for the
  engine (`docs/adr/2026-12-04-the-signed-mac-app-carries-esoterias-desktop-app-ids.md`).
- **The installer fetches the code from its own default source.** The app passes no `--ref`: its
  release commit is this repository's, which the public source may not hold. A developer's
  unpackaged run can name another source in `ATLAS_INSTALL_FROM`; a user's app never reads it.
- **Which AI comes first in onboarding, from the engine's own state.** On a Self-hosted Atlas whose
  engine says `needs-key`, onboarding asks "Which AI should Atlas use?" before Let Atlas in: the
  Claude plan, the ChatGPT plan, or a key, through Settings › Model's own methods
  (`model_key.use_subscription`, `model_key.save`). It goes on once the engine has an AI. Nothing
  is stored to say the step was done.
- **The plans' programs are their vendors' own, installed at a pinned version.** Each row says
  whether Claude Code or Codex is on this Mac and signed in, as the program itself says
  (`claude auth status --json`, `codex login status`). Atlas never reads their sign-in files. A
  missing one is installed from its vendor's own build, checked by SHA-256 before any of it runs,
  with no npm or Homebrew. Claude Code 2.1.332 (the version the Claude subscription was proven on)
  is installed by its own `claude install` step, as its installer does. Codex 0.172.0 (the
  engine's `KNOWN_GOOD`, which a test holds equal) goes to `~/.local/bin/codex`, as its installer
  puts it. Then the program's own sign-in opens the browser, and "Use my … plan" waits for it.
- **Mac only for "On this Mac".** The installer runs on a Mac or Linux. The desktop ships for Mac
  and Windows, so a Linux desktop (development and verify runs) shows the same screens. Windows
  keeps today's Welcome.

## Considered options

- **Download a pinned copy of the installer, checked by hash.** It would need a hash per release
  anyway, which is bundling with more steps. It also needs the network and a public source before
  the first step, and the source is private.
- **Let the sign-in write `client.json` as before.** The installer keeps a `client.json` that
  points at Esoteria (step 1's rule), so the app would stay on Esoteria's server after setting up
  this Mac.
- **A stored "AI chosen" flag.** It could disagree with the engine, for example after a reinstall
  that kept the profile. The engine's `needs-key` already says whether Atlas has an AI.
- **Run each vendor's `install.sh` through `curl | sh`.** Their scripts change without notice, so
  nothing in Atlas would pin what runs. The builds they fetch carry sums Atlas can pin instead.
- **Bundle Claude Code and Codex.** Claude Code is Anthropic's proprietary program, and both are
  hundreds of megabytes most users never need
  (`docs/adr/2026-11-07-the-users-claude-code-is-installed-on-first-use.md`).

## Consequences

- **The engine's version is the source's, not the app's.** The app updates itself; the engine
  doesn't. An update path for the engine is still open (since closed:
  `docs/adr/2026-12-01-an-updated-mac-app-updates-the-self-hosted-atlas-it-runs-on.md`).
- **The kept sign-in gives the gateway a Device key that sits unused** on a computer that chose
  this Mac.
- **The approved Where screen's "You can change this later in Settings" was left out:** no
  setting moves Atlas between this Mac and the cloud yet.
- **Driven on Linux in a systemd container, not yet on a Mac.** The real installer, the real
  Codex download and sign-in page, and a chat on the Claude plan ran there. launchd, Gatekeeper
  and Apple's command line tools are the Mac's to show.
