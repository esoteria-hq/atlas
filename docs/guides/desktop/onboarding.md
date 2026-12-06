# Onboarding

Onboarding, its permissions, Let Atlas back in, Welcome to Atlas and a Mac's first launch. Moved from `desktop/AGENTS.md`.

- Onboarding (`app/onboarding/`, `docs/adr/2026-11-05-onboarding-connects-nothing.md`): signing
  in to Atlas asks Google or Microsoft only who the user is, and onboarding connects nothing but,
  on a Self-hosted Atlas, the mail it offers (below): the
  mail, like every app, is connected from Connectors (Home offers the account the user signed in with, or Connect email opens it), where a first
  Google or Microsoft connection signs in as the email the user signed in with (`lib/login-hint.ts`,
  `login_hint`) and Google's sheet says how to pass its unverified-app warning. Until this computer
  finished it, a Mac or Windows window opens on Let Atlas in (each permission asked by the user's
  own press, read again on focus and every few seconds). Linux has no helper and so nothing to
  ask: as at the website, onboarding finishes by itself (`window.atlas.onboarding.finish`, as Open
  Atlas does) and the window lands on Home, after Which AI when the engine has none. On a Mac `grant-rows.ts`'s
  `onboardingRows` gives two lists: the four that talking to Atlas needs, which hold Open Atlas
  until allowed (one this Mac can't read never does): Microphone, Accessibility, Input Monitoring
  and Screen Recording (Compose's picture of the window); then, under "Add now or later", Your
  calls (meeting audio, a recorded call's other side, and calls in the browser, Automation of
  System Events and each running browser, asked one after the other and allowed once both are)
  and Your files (Files' folders, macOS's own prompt for each), neither holding Open Atlas. Full
  Disk Access (iMessage, Commands) is asked where each is switched on, never here. Each row is
  one short line with the user's own keys, a green tick and ✓ Allowed once allowed; the foot
  counts the needed ones ("2 of 4 allowed"); Glances is on already and not asked
  (`docs/adr/2026-11-06-onboarding-asks-for-every-mac-permission.md`,
  `docs/adr/2026-11-13-onboarding-asks-for-folders-and-requires-four.md`). Settings › This Mac
  and Let Atlas back in list every permission on its own (`rowsFor`). Open Atlas
  finishes, then Home. A row has one key and nothing under it (only Full Disk
  Access, in Settings and Let Atlas back in, says to reopen Atlas). Each Turn on that finds its
  switch off first clears Atlas's own entry from System Settings' list (`tccutil reset`, never
  for Automation; `clearStale` in `main/grants.ts`), then asks and opens its page, so a switch an
  older or differently signed Atlas left there (on in the list, off here) never has to be removed
  and added by hand; reads are fresh, so one really on is never cleared. A smoke build (Atlas
  Dev) is signed ad hoc, since macOS gives an unsigned app's switch nothing. Every
  read is a helper started for it (`atlas-helper permissions-now`, `grantsNow`), since the running
  helper keeps its first answers; once one of its switches turns on, main restarts it, so only
  Full Disk Access needs Atlas reopened. A read names the rows it reads (`grants.read(keys)`):
  only Calls in your browser asks macOS for other apps' Automation, which takes it seconds, so the
  checklist reads that row apart and no other row waits on it. Atlas never asks for a permission on its own (it once
  asked Dictate's four at every launch, over Let Atlas back in). `main/mic-ask.ts` owns every microphone read
  (`microphoneStatus()`, "unknown" on Linux, where Electron has no such call; a lint rule keeps
  `getMediaAccessStatus` there) and the microphone prompt, which shows once at a time (shared with
  meetings); a refused microphone opens its page. Let Atlas
  back in keeps each lost permission until it is back on or Not now lets it go
  (`letLostGo`). The existing key-down `secure-input` reply's `screen_recording` and a capture's
  permission denial feed this same owner through the Helper instance. A capture denial beats
  a cached allowed preflight; a successful capture or fresh permission read can restore it.
  Repeated observations do not reopen the same notice. The website asks for nothing (the browser asks
  for the microphone at its first use) and finishes straight away. While a just-paid Atlas is still
  being built (`setting-up`), a computer that hasn't finished onboarding shows it meanwhile, its
  foot saying Atlas is being set up (`useReachChanges`): the permissions need no server. Open
  Atlas pressed before Atlas is built waits on the Plan's screen, then Home; a computer that has
  finished, and the website, wait on the Plan's screen. A computer never signed in opens on Welcome to Atlas
  (`SignedOut.tsx`): where Atlas can't run on this computer, the orb, one line on what Atlas is, Continue with Google as the ink key over
  Continue with Microsoft, and a line saying signing in connects nothing, the browser going
  straight to that provider (`signIn.start(provider)`, `provider=` on `/desktop/authorize`). `landing.ts` decides where the window belongs, at launch and after Signed out. Main reads and
  asks through `main/grants.ts` over the system's ports (`systemGrantPorts` in `permissions.ts`),
  serves the window from `main/onboarding.ts` (tested through
  `createOnboarding`), keeps `~/.atlas/desktop-state.json` (`desktop-state.ts`), and arms the
  Dictate key only once onboarding finished. A Mac whose permissions macOS took away opens Let
  Atlas back in (`LetAtlasBackIn.tsx`), checked at launch and when the user comes back to the
  window. The window draws nothing until it knows where it opens, so Home never flashes first.
- A Mac's first launch (`app/first-launch/`, `main/self-hosting/`,
  `docs/adr/2026-11-30-the-mac-apps-first-launch-sets-up-a-self-hosted-atlas.md`,
  `docs/adr/2026-12-03-a-macs-first-launch-sets-atlas-up-on-that-mac.md`,
  `docs/adr/2026-12-03-a-windows-pcs-first-launch-sets-atlas-up-on-that-pc.md`,
  `docs/adr/2026-12-05-welcome-has-one-key-and-onboarding-offers-the-mail.md`): where Atlas can
  run on this computer (`runsHere`, a Mac, Linux or Windows), Welcome has one key, Get started,
  and no sign-in (its lines say Atlas runs on your Mac, PC or this computer, `computerWord`); it
  runs the app's copy of `scripts/install.sh` with its steps in `install-unix/` beside it
  (`installer.ts`; the app's resources once packaged, the repository's in development,
  `ATLAS_INSTALL_FROM` naming the code's folder in an unpackaged run; on Windows `install.ps1`
  under Windows PowerShell, with its steps in `install-windows/` beside it) and Setting up
  Atlas on this Mac (`SettingUpHere.tsx`) follows its step lines as a checklist (`set-up-words.ts`),
  says each exit code in plain words with Try again (on a PC, exit 4 by the reason its `failed`
  line names: administrator rights, Windows 10 on ARM, 32-bit Windows, an old PowerShell, no user
  folder), and shows Next, which opens Atlas again.
  Under its keys, Welcome's quiet link "Atlas already runs on another computer? Connect to it"
  opens Connect to Atlas on another computer (`app/where-atlas-runs/ConnectElsewhere.tsx`), the
  connect code's box Settings › Where Atlas runs shows too; a code it takes opens Atlas again on
  that Atlas, with nothing set up here.
  On Linux these screens and updating Atlas say "this computer" where a Mac says "this Mac"
  (`computerWord`, `lib/platform.ts`). Onboarding then shows Which AI should Atlas use?
  (`ChooseAi.tsx`) while the engine says `needs-key`, its rows the two plans, An AI key (the
  providers but the user's own model server) and My own model, whose Set it up opens the same key
  form on My own model; a plan whose program is missing or signed out goes through
  `PlanSetUp.tsx`, which installs the pinned Claude Code or Codex (`plan-installs.ts`) and starts
  its own sign-in (`plan-programs.ts`). With Atlas on another computer, the plan rows read that
  engine's `model_key.programs` instead of main, and Set it up opens `PlanSetUpThere.tsx`: the
  engine's commands to install and sign in the program there, Check again, and for Claude a box
  for the token `claude setup-token` prints; nothing installs or signs in on this computer
  (`docs/adr/2026-12-05-a-plan-for-atlas-on-another-computer-is-set-up-there.md`, tests
  `tests/renderer/which-ai-elsewhere.test.tsx`). Once the engine has an AI, Connect your mail and calendar
  (`ConnectMailAndCalendar.tsx`) shows where the engine signs in to Google or Microsoft through
  Esoteria's built-in desktop app: a row each, whose Connect is a chat's Connect card's sign-in
  (`useSignInHere`), Connected with the account once it lands, and Not now and Next, which both go
  on and keep nothing. `steps.ts` reads which screen is due from the engine (`onboardingStep`).
  Tests: `tests/renderer/first-launch.test.tsx`, `tests/renderer/onboarding-mail.test.tsx`,
  `tests/main/self-hosting-*.test.ts`.
- Updating Atlas on this Mac after the app updated itself (`engine-update.ts`,
  `docs/adr/2026-12-01-an-updated-mac-app-updates-the-self-hosted-atlas-it-runs-on.md`): as main
  starts, an engine the installer set up (`installedHere`) that answers a version older than the
  app's is updated by the same installer run again, once Dictate, Compose, a recording and Device
  work are idle, and once per app version (`engine-update.json` in the profile). While it runs the
  window is held under the same checklist (`EngineUpdating.tsx`, `SetUpChecklist.tsx`, "Updating
  Atlas on this Mac"); a failure says its exit code in plain words (`updateFailureOf`) with Try
  again and Not now. Tests: `tests/main/self-hosting-engine-update.test.ts`,
  `tests/renderer/engine-update.test.tsx`.
