---
name: verify-atlas
description: Prove a change in the real Atlas. Starts a throwaway local engine and the built desktop app, drives a feature by role and name the way a user does, and saves screenshots and engine reads as proof. Use to run, verify, demo or screenshot Atlas, or to prove a desktop or engine change works beyond its tests.
disable-model-invocation: true
---

# Verify Atlas

A **run** is one throwaway Atlas: its own profile (`ATLAS_HOME` at `.verify/<run>/home`), its own engine (`atlas serve` on a free port, token `dev`) and the built desktop app pointed at it. The developer's `~/.atlas` and installed Atlas stay untouched. Every step goes through the driver beside this file; run it from the repo root:

```sh
V=.claude/skills/verify-atlas/atlas-verify.mjs   # `$V help` lists every command
```

The feature map is [`features/README.md`](features/README.md): read it, then the feature's file, before driving.

## Launch

1. Prerequisites: `uv sync` and `python3 scripts/desktop_packages.py` (the desktop's packages, exactly `bun.lock`'s) have run. Office previews (a deck's or document's pages) and Atlas's look at what it made need LibreOffice and poppler on this Mac (`brew install --cask libreoffice`, `brew install poppler`); `up` and `doctor` note either missing. Chat, Routines and cards' figures and rewrites call the model: the engine needs the key of the model `config/models.yaml` configures (`DEEPSEEK_API_KEY` for the default `deepseek-flash`, `OPENAI_API_KEY` for gpt-6-luna, `MOONSHOT_API_KEY` for Kimi). `up` takes it from the shell, or else from the developer's key file `~/.atlas/keys.env` (`KEY=value` lines), and prints the names it loaded, never the values; with `--keep` it loads the file's account client IDs and secrets too. Keep its value out of commands, logs and reports. For isolated wiring/UI proof without a live key, `up --fixture productivity` (follow [Proactive cards](features/proactivity.md)) or `up --fixture first-discovery` (follow [First useful discovery](features/first-discovery.md)) uses scripted model and supplier transports in the real engine and built app; label the evidence "scripted: real engine and UI, no live-model judgment". It does not establish live-model judgment. `up --fixture hosted-mcp`, `--fixture four-apis` and `--fixture nine-apis` do the same for Connectors' setup drawers ([Connectors](features/connectors.md)). Every scripted fixture builds its model with [fixture_model.py](fixture_model.py), as the tests' `fake_openai` does: Auto Review holds what reaches people on its own card and allows the rest, and the Coordinator decides nothing, so a noticed change is looked into and a report shows as drafted.
2. `$V up` creates the profile (its token, and a Vault key of its own in `home/verify-vault.key`, so Settings › Vault opens; a kept profile keeps its key), starts the engine (which migrates the profile) and waits for `/health` as long as it runs, writes `client.json`, `desktop-state.json` (onboarded; `--onboarding` opens the window on onboarding instead) and `device.json` (Files off, so the run never reads this Mac's documents), builds the desktop while the engine starts (skipped when nothing under `desktop/` changed since the last build; `--no-build` skips it regardless), and launches Electron with a DevTools port. **Ready** when it prints `run <id>: engine 127.0.0.1:<port>, desktop DevTools <port> (ready in <n> s)`: about a minute with the build, 15 s without on a quiet Mac, and minutes on a loaded one.
3. The run drives the built app. `bun run dev` would show sample data on most pages, so the driver never uses it.
4. A run on a scripted fixture goes in this checkout's Linux container by default: `infra/verify-linux/verify <command>` in place of `$V <command>` ([`infra/verify-linux/README.md`](../../../infra/verify-linux/README.md)). The window opens on a virtual screen, off the user's, and containers of separate worktrees run side by side; evidence and logs land in `.verify/linux/<run>/`, while the profile stays on the container's own disk (SQLite loses writes on the folder shared with the Mac): read and seed it with `infra/verify-linux/verify exec <command>`, where `ATLAS_HOME` is the profile of the run its path names (`verify exec sqlite3 -readonly .verify/linux/<run>/home/atlas.db '…'`), else of `--run <id>`, else the latest; never with `ATLAS_HOME=.verify/…` on the Mac, which makes a new empty profile there. **Every container run ends with `infra/verify-linux/verify down`**, which removes the container; one left behind stops itself, and goes with its run's profile, after `ATLAS_VERIFY_IDLE_MINUTES` (60 by default, read at `up`) minutes with no `verify` command, so a verifier waiting longer on CI sets it higher or copies what it needs into `evidence/` first; the next `up` on this Mac removes it too. The live model's judgment and the Mac's own features (the README lists them) run on the Mac. CI's `real-app` job drives `infra/verify-linux/smoke.sh` the same way on every PR that changes code.

By default `up` gives the app a stand-in helper (`key-helper.mjs`, read only on a verify run through `ATLAS_VERIFY_HELPER`) that arms the voice keys and answers every other command as a missing helper would, so the window shows healthy keys and no key-trouble line; it sends no key events. It is the meetings' recorder too, needing no microphone: copy an audio file to `.verify/<run>/recording.m4a` and Calendar's `Record a meeting` records it until Atlas stops it (without the file, Record fails as a missing recorder does). `up --real-helper` leaves it out, for the key-trouble state or a physical check. For physical Dictate/Compose checks on a Mac, also run `swift build --package-path desktop/native/mac` before `up --real-helper`. The unpackaged app needs `desktop/native/mac/.build/debug/atlas-helper`; `up` builds JavaScript only. A missing helper reports `helper_missing`, independently of microphone or macOS grants. If the helper is built while a run is open, the app retries it automatically and may arm its keys; coordinate other running Atlas copies. The actual key, microphone and listening behavior still need the person's physical pass.

For live proactivity judgment with synthetic connected sources, `up --fixture live-productivity`
keeps the configured model's key (`DEEPSEEK_API_KEY` for the default) and calls that real model; only Google/Linear provider data is
synthetic. It queues no model answers and blocks unrelated public provider traffic. Follow
[Live proactivity](features/proactivity-live.md) for its named account/event preconditions and
report it as **live model; synthetic providers**, never real-provider acceptance. Scripted
fixtures still remove the model key and never establish live judgment.
`up --fixture live-crm` is the same for a call's Deal update over a synthetic HubSpot and
calendar; follow [Meeting](features/meeting.md), Deal update. `up --fixture two-macs` (scripted)
puts two stand-in Macs on the device line for a Mail draft or search; follow [Chat](features/chat.md), A Mac
action asked of one Mac. `up --fixture switched-off-computer` (scripted) gives the engine a
machine broker and a cloud computer that never answers, for timing deletes against a switched-off
machine; follow [Cloud computer](features/cloud-computer.md), Deletes while it is switched off.

For real accounts (Google, then any app whose sign-in returns to this computer), `up --keep <name>` keeps the profile at `.verify/kept/<name>/home` across runs and starts the engine on `127.0.0.1:8700`, the development return address registered for Google (`http://127.0.0.1:8700/oauth/callback`). Follow [Real accounts](features/real-accounts.md): have the accounts' client IDs and secrets in `~/.atlas/keys.env` or the shell, have the person sign each account in once through Connectors, and drive later runs on the same name. `down` keeps the profile and its sign-ins; `down --forget` deletes them. A yes on a card in a kept run reaches real people: drive only with test recipients.

`up --self-hosted` makes the run's engine look like the Atlas this computer's installer set up: client.json says `self_hosted`, and a stand-in install folder (`stand-in-install.mjs`) lets Signed out's Sign in on this computer run this checkout's `atlas setup`; after that the driver reads its key from client.json. Driven 2026-12-08, run `2026-12-08-08-58-54-35`.

For a Self-hosted Atlas that `scripts/install.sh` set up, `up --installed <its ATLAS_HOME>` starts only the built app on that profile, against the engine the installer's service runs: it reads the profile's `client.json` for the address and token, leaves that file as it is, starts no engine, and `down` stops the app and keeps the profile. Run the installer in a throwaway place (a container with systemd, its home folder shared with this computer and `--network host`), never on the developer's own `~/.atlas`. `restart engine` is refused there: the service restarts it. Driven 2026-11-29, run `2026-11-29-14-43-27-1689913`.

A packaged app is driven as built with `up --app <executable>` (a Linux AppImage; with `--installed` for the profile the installer made). It must be a smoke build (`scripts/package-desktop.mjs --smoke`, Atlas Dev): a release quits when started with the debugging port the driver needs (`desktop/src/main/release-debugging.ts`). No build, the app's own start-up decides Chromium's sandbox, and it ignores `--atlas-verify`, so `say`, `fault` switches that need the test bridge and the stand-in helper aren't there.

A Linux update, driven 2026-12-07 on a Linux host's virtual screen (run `2026-12-07-15-57-21-4061947`):

1. Add a throwaway Ed25519 public key to `desktop/build/linux-update-keys.pem` (`openssl genpkey -algorithm ed25519 -out <key>`, `openssl pkey -in <key> -pubout`). Never commit it.
2. Build two smoke AppImages with `ATLAS_DESKTOP_UPDATE_URL=https://downloads.esoteria.ai/atlas`, which a smoke build then carries as its feed: `bun run --cwd desktop build` and `node scripts/package-desktop.mjs --smoke` at `desktop/package.json`'s version, then the packaging again with the version raised by one. Move `desktop/dist/linux-x64/` aside after each. Put the key file and the version back, and build the desktop again.
3. Put the newer build's `latest-linux.yml` and AppImage in `<feed>/atlas/stable/linux/x64/`, sign the feed (`openssl pkeyutl -sign -rawin -inkey <key> -in latest-linux.yml | base64 -w0 > latest-linux.yml.sig`) and serve `<feed>` over HTTPS on 127.0.0.1 with a self-signed certificate.
4. Copy the older AppImage somewhere writable. Give `up --app` a script that runs it with `--host-resolver-rules="MAP downloads.esoteria.ai 127.0.0.1:<port>" --ignore-certificate-errors "$@"`. Run the driver with `HOME` at a scratch folder, which keeps the updater's cache and `~/.atlas/keys.env` out of reach, and `DISPLAY` at a virtual screen.
5. `up --app <script>`: within a minute the card `Atlas <newer> is ready` shows. `Restart to update` replaces the AppImage and starts it again without the DevTools port: read the file's stamp (`<AppImage> --appimage-extract resources/atlas-release.json`) and screenshot the screen with `ffmpeg -f x11grab -i <display> -frames:v 1`. After `down`, stop the relaunched copy yourself.

The installer's path, `install.sh` taking the app from the feed into `~/Applications/Atlas.AppImage` and `up --installed ~/.atlas --app ~/Applications/Atlas.AppImage` on it, runs in a throwaway image with systemd as init (`atlas-621-proof`, user `stranger`, `fuse3`), and its own copy of the keys (`LINUX_UPDATE_KEYS` in `scripts/install-unix/app.sh`) needs the throwaway key too. Last driven 2026-12-03 on release AppImages, before feeds were signed and a release refused the port (runs `2026-12-03-12-05-41-5969`, `2026-12-03-12-11-40-9150`).

Its own Chrome (Atlas's Chrome, the installer's second service) is driven the same way: [Atlas's Chrome](features/atlas-chrome.md). Driven 2026-11-30, run `2026-11-30-10-45-00-117`.

For a Mac's first launch, `up --first-launch` starts the built app on a profile never set up (no `client.json`, not onboarded) and no engine: Welcome, and Get started runs the real `scripts/install.sh` into the run's profile, taking the code from `ATLAS_INSTALL_FROM` (a folder holding a branch) when the shell sets it. Once the installer wrote `client.json`, `rpc` and `doctor` use its engine. `down` uninstalls what it set up (`install.sh --uninstall --remove-data`: the engine's service, its code and the profile), so run it only where that is throwaway: in a container with systemd as a user of its own (the driver run inside it), or on a Mac with no Atlas installed, `ATLAS_INSTALL_DIR` pointed at a throwaway folder. Recipe: [Onboarding and takeovers](features/onboarding-and-takeovers.md), First launch. Driven 2026-11-30, runs `2026-11-30-04-28-07-139` and `2026-11-30-04-37-06-7187`.

Every run keeps Files (the Mac's Desktop, Documents and Downloads, which fill the Rolodex) off, so it never reads the person's own documents. To drive Files, `up --files <folder>` switches it on over a stand-in home folder: only the desktop runs with `HOME` there, so Files reads that folder's `Desktop`, `Documents` and `Downloads`, and chat reaches nothing outside it (an absolute path elsewhere, the developer's `~/.ssh` and `~/.atlas` included, is refused as off-limits); a run without `--files` switches it off again. Files finds files through Spotlight, so the folder must be one Spotlight indexes: no hidden folder anywhere on its path (not under `.verify/` or this worktree's `.claude/`) and not under `/tmp`, `/private` or `/var`; `up` refuses one that isn't. `~/atlas-verify-files-home` indexes new files in about 20 s (`mdfind -onlyin <folder> <word>` shows when). Put only made-up documents there and delete the folder after the run. With a model key, two background runs start at `up` with no user action (each about $0.04). Since 2026-11-13 Files opens a folder once the user's own press asked macOS for it (remembered in `desktop-state.json` as `folders_asked`), or with Full Disk Access; a folder never asked for waits, unopened. So a `--files` run needs no Full Disk Access and no privacy database under the stand-in `HOME`: its Files says it needs access and reads nothing until a press asks (switching Files on in Connectors does). Not driven since the change; from 2026-11-06 to then Files opened folders only with Full Disk Access, which this Mac's development Electron doesn't have, so a run's Files read nothing (2026-11-07). Recipe: [Files on this Mac](features/files.md). On Linux the engine reads Files itself (no Spotlight, no app), so `up` writes the run profile's `config.yaml` `files: false`, or with `--files` `files: home: <stand-in>`, and the engine's own Device reads only the stand-in's folders; the desktop's stand-in HOME changes nothing there. Driven 2026-12-03 on a Linux host's virtual screen (`Xvfb :97`, `DISPLAY=:97 $V up --files ~/atlas-verify-files-home`).

For a designated real cloud computer, `up --cloud-binding <private-json>` uses the live model
and a private broker transport; follow [Cloud computer](features/cloud-computer.md). Its binding
and credentials stay outside the repo. This mode cannot be combined with a scripted fixture.

## Doctor

`$V doctor` answers "is this run worth driving?". Run it before the first drive, after anything surprising, and after every failed drive. It checks both processes, `/health` with the token, a main window from the built app, that this desktop is the engine's connected device, and that the app didn't say it couldn't start (the could-not-start window: main threw while starting, or its window didn't load, mount or stay up). That last one prints what the app said; the main window's page still answers the driver behind it, hidden, so no other check would fail, and the fault is in the build, so fix it before `up` again. Any other `FAIL` means `$V down`, then `up` again, except after Sign out, which fails the desktop checks by design (see `features/README.md`), or during the explicitly bounded owned-engine restart fault in `features/onboarding-and-takeovers.md`. That fault must recover every doctor check before normal driving resumes. The `note` about the model's key means model features can't run.

## Drive

- `upload "<accessible label>" <path>` selects a run-owned fixture file through the real native input. `fixture evidence <path>` and `fixture settle` work in every fixture mode except `four-apis` and `nine-apis`, whose engines keep no evidence (there `fixture evidence` saves a `Not Found` body); `fixture connect` works in `productivity`, `live-productivity`, `first-discovery`, `rolodex`, and `money-apps`, and named scenario commands work across the fixtures documented in [fixture-modes.mjs](fixture-modes.mjs) and `$V help` (including [Proactive cards](features/proactivity.md), [Comebacks](features/comebacks.md), and the card tour in [Atlas cards](features/cards.md)).
- Each command attaches to the main window over CDP, acts, and detaches; Atlas keeps running between commands.
- Target by role and accessible name: `$V click button Home --exact`. A name matches as a case-insensitive substring unless `--exact`; a name that matches two elements fails, so add `--exact`, a longer name, or `--in <role>:<name>` to look inside one element (`--in navigation:Atlas` is the rail). Read real names from `$V snapshot <path>` instead of guessing.
- Toasts and empty states have no accessible name: wait on their words with `$V see "<words>"`.
- Wait on an observable (`wait`, `see`, `--gone`, `wait … --enabled` for a button that unlocks); a reply or a model call takes up to two minutes, so pass `--timeout 120000` there.
- The second view is the engine's JSON-RPC: `$V rpc <method> '<params-json>'`, the same call the desktop makes over `/ws`. App data has no REST endpoint. Each feature file names its methods.
- RPC waits thirty seconds by default. For a call that wakes a sleeping computer, pass
  `--timeout 240000` so the driver waits through recovery instead of abandoning the answer.
- Drive the user's path through the UI. `rpc` reads results; it writes only to set up a precondition a feature file names.
- Speaking: `$V say "<words>"` hands the words to Compose over Atlas's window. `--over-app "<name>"` checks that exact app is in front and uses the normal capture path. Follow [Compose privacy](features/compose-privacy.md) for native capture and Screen Recording cases. The key and microphone stay a person's to check. `up` starts the app with `--atlas-verify`, which only an unpackaged verify run accepts.
- The app menu: `$V menu <item id>` has the app choose that item as a click would (for example `help-debug-report`, `help-send-feedback`, `app-settings`, `view-documents`, `view-needs`, `nav-back`, `nav-forward`); the Mac's menu bar is out of CDP's reach and Linux has none, so the menu's own look stays a person's to check. `help-debug-report` is Help › Save a debug report…, whose native dialogs a run can't press: `$V menu help-debug-report chat=include|words|logs|cancel save=<evidence name>|cancel then=done|show|issue` answers them (`chat` only counts with a chat open: `include` puts in what Atlas did in it without its words, `words` its words too), saves the zip as `evidence/<name>.zip` and prints what came of it (`saved <path> (with the chat)`, `(with the chat and its words)`, `cancelled`, `failed: <sentence>`); `logs/desktop.log` has each dialog's words on a `[verify] debug report dialog:` line. Open the chat first (`click button <title>` in the rail's chat list) for the chat to count as open.
- The capsule window: `$V capsule show <listening|listening-bead|working|answer|notice|hidden>`, `$V capsule state`, `$V capsule screenshot <feature>/<step>`, `$V capsule pressing on|off`, `$V capsule holds on|off`, and `$V capsule press <key>` drive and inspect the real capsule window in verify runs ([The capsule](features/capsule.md)).
- `$V fault <name>` makes a throwaway run fail on purpose; the switches, and how each turns off, are in [Fault switches](features/README.md#fault-switches).
- `$V restart engine` or `$V restart app` stops that half of a throwaway desktop run and starts it again on the same profile (the engine on its port; the app on a new DevTools port, after quitting as the system asks it to, with SIGTERM to its main process alone, so Atlas's own quit runs); `doctor` after.
- `$V seed` gives a run the sample world a feature file asks for (people, deals, a card of every kind; see `features/README.md`), and `$V reload` makes the window read again what was written under it.
- Native select: `select combobox "Keep in" "What Atlas remembers" --exact` chooses the visible option through the control's normal input/change events, with the same `--in` and `--nth` rules; do not fill a select or depend on an OS popup across separate CDP commands.
- A time field is typed as a person would, then left: `fill combobox "Starts" "10 am" --exact`, `press Tab`. A day is a key that opens a month: `click button "Day, Tue, Dec 22"`, `click button "Thursday, December 24"`.
- Labeled inputs without an implicit role: `fill textbox "<label>" "<words>" --label --exact --in "form:<name>"`. `--label` resolves the associated label through getByLabel; scope/exact/nth rules stay the same. It accepts no arbitrary selector or script.
- Two elements with one name in one place: `--nth <n>` picks one (0 first).
- A disclosure (`<details>`) has no role to target: `$V disclose Advanced` opens it by its summary's exact words (with `--in` to look inside one element) and prints `opened “Advanced”`; one already open stays open.
- For an action followed by Undo, use `click-undo <role> <name>` or `say-undo "<words>"`: both operate on the same attached page, avoiding a second CDP connection inside a short countdown. The action keeps `--exact`, `--in` and `--nth`; Undo defaults to `Undo` searched across the whole page (pass `--undo "Undo: Deleted Market read"` for a contextual toast name, or `--undo-in <role>:<name>` when two Undo buttons appear simultaneously on screen). A matching Undo already visible is refused before starting. Confirm the canceled effect with an independent read; command completion alone is not persisted-state proof.

## Look

`.claude/skills/verify-atlas/look.sh` starts its own scripted run, opens every page, window and chat
card, wide, narrow and in the first theme named, takes its picture, and fails on what a user would call
broken (`look-rules.mjs`): words cut off or too faint, two keys on one spot, a sideways scroll, a
window off the middle, a missing or second orb, two main keys on one page, a page's line in its own
size, fields of two heights in one form, a chat's box off the screen, a console error. Run it for any screen change:

- `look.sh --only "^Calendar|^Window"` looks at some; `--themes Light,Dark,Obsidian` adds themes, each at
  the wide size. `NO_BUILD=1` keeps the last build.
- It says each fault as it finds it. Then look at the pictures in the run's `evidence/look`: it can't
  see ugly, only broken.
- A new page, window or card is one line in `look.mjs`. CI's `look` workflow runs it on Linux and a Mac.

## Explore

Run `V=infra/verify-linux/verify infra/verify-linux/explore.sh suite` for the nightly checks.
The [Linux guide](../../../infra/verify-linux/README.md#explore) covers individual cases,
trace replay and adding a reproduced failure to the regression suite.

- The suite checks approvals, chats, routines and connectors in separate scripted productivity profiles. Then it replays saved regressions and runs [Bombadil](https://antithesishq.github.io/bombadil/).
- To explore an existing scripted Linux run, connect and seed it first. Run `infra/verify-linux/verify explore --time-limit 10m`. Random clicks can press Send and Connect. The driver refuses kept profiles, live models and a Mac's screen. The driver exposes only the main window to Bombadil 0.7.10. Discard a trace if the driver reports the capsule.
- [The rules](explore/atlas.ts) check errors, money labels without figures, internal tool names, raw values and working cards that stay busy beyond a minute. Check the screen visits and first violation screenshot. Exit 2 means a rule broke or resource growth exceeded a limit.
- A chat sent random words ends `Didn't finish` (the scripted model has no reply for them), and every chat is titled `Pilot outcome` (the fixture's title): neither is a bug.

## Evidence

- `$V screenshot <feature>/<step>` and `$V snapshot <feature>/<step>` (the accessibility tree) write to `.verify/<run>/evidence/`. A screenshot shows only what's on screen: `$V screenshot <feature>/<step> <role> <name>` scrolls that element into view first. Logs are in `.verify/<run>/logs/` (`engine.log`, `desktop.log`, `build.log`, `setup.log`).
- `$V trace <feature>/<step> [--ms 3000]` captures a Chrome DevTools `Tracing` JSON file into `evidence/<feature>/<step>.trace.json` and summarizes renderer main-thread long tasks (>50 ms), over-16.7 ms tasks, and Total Blocking Time. `$V heap <feature>/<step> [--diff <earlier.heapsnapshot>]` forces V8 GC, writes a `.heapsnapshot`, lists top constructors, and diffs constructor growth against an earlier snapshot.
- `$V record start <feature>/<step>` records the main window until `$V record stop`, which writes `evidence/<feature>/<step>.gif` (GitHub plays it inline) and `.mp4` (the full clip); `down` stops a recording still running. Record only when pictures can't show the change: an animation, a timing, a flow across several steps. It needs ffmpeg (on the Mac `brew install ffmpeg`; the Linux container has it) and a window that paints: a covered or minimised window on a Mac sends no frames, so record in the Linux container where you can.
- A change to a screen of the app shows it **before and after**: drive the same path on `main` first (a run from a worktree at `origin/main`, or this branch before its fix) and screenshot each screen the change touches, then the same screens with the change, named alike (`home/today` in both). A new screen's "before" is where it will appear.
- Inspect every capture before citing it as proof: open every saved PNG directly to check layout, text, contrast, and state. For any `.mp4` or `.gif` from `record`, run `$V frames <clip>` (writes `<stem>-frames.png` with up to 9 timestamped frames in a grid; pass `--count` or `--out` to adjust) and open that PNG to verify each transition and final frame. For audio files (meeting recordings, TTS, or voice outputs), run `$V audio-check <audio>` to confirm duration, channel layout, non-silence, and no clipping alongside transcript readback (`rpc meeting.get`).
- `$V publish <evidence file>…` uploads pictures and videos into this repo (one commit kept under `refs/evidence/`, which a plain `git fetch` never downloads; `docs/adr/2026-11-18-pr-pictures-live-under-hidden-refs-in-this-repo.md`) and prints a markdown line per file: a picture inline, a video as a link. Paste them into the PR's `## Before and after` (`scripts/check_pr_evidence.py` checks it). It runs on the Mac with its `gh` sign-in (`infra/verify-linux/verify publish` runs there too) and takes any run's evidence, so publish before deleting `.verify/` or removing an isolated worktree, whose cleanup deletes it.
- In a Claude Code cloud session, GitHub's API is refused: `$V publish --upload <evidence file>…` (or a plain `publish`, which falls back to it) pushes the same commit to a branch `evidence-upload/<run id>-<random>` with `git push` and prints the same lines. CI moves it under `refs/evidence/` at the same commit, so the links never change: at once when the PR's description that links it is checked, else within 15 minutes (`docs/adr/2026-11-19-a-cloud-session-uploads-pr-pictures-through-a-transient-branch.md`). Never delete the branch yourself. Only a file under `.verify/<run id>/evidence/` is taken, its folder a run id `up` made.
- A proof captures the action and its result, and confirms the side effect with a read-only `rpc` call or the profile's files (e.g. `home/config.yaml`) before `down` deletes them.
- Report the run id, each sub-feature ID covered, the entry point used, and the evidence paths. Report a skipped step with the unmet precondition, never as verified through another path.
- A case whose precondition the run can't set up (the seed or fixture lacks it) is reported failed, with the reason added to that feature file's Gotchas. The case stays as written; never weaken it to pass.
- A proof on a stand-in (a scripted fixture, a stand-in home folder, a pretend cloud computer or provider) lists what the stand-in did that the real thing won't (the live model's judgment, a real provider's answers, this Mac's own permissions). Those stay unverified until a run on the real thing covers them.

## Cleanup

`$V down` stops the run's process groups (engine, Electron and the native helper it started, and the app Sign out relaunched on the run's DevTools port), deletes the profile (a kept one only with `--forget`), and keeps `evidence/` and `logs/`. Run it after the last drive, and after every failed attempt so no window or port is left behind; in the Linux container, `infra/verify-linux/verify down` also removes the container, so a container run always ends with it. `.verify/` is git-ignored; delete old runs by hand once their proof is no longer needed.

## Gotchas

- The window opens on the developer's screen. A person clicking in it changes what the next command sees, so check `$V title` before asserting.
- A run's desktop is unpackaged, so it is in developer mode: a card's `Task details` and a task's cost show (`Usage and estimates`, `Spending details`), which a user's packaged app never shows. `up --as-rep` starts it with developer mode off (`ATLAS_DEVELOPER=0`, `desktop/src/main/developer.ts`), as a user sees it.
- On a first launch macOS may ask to allow Electron the microphone, Accessibility or Automation. No mapped feature needs them (`say` needs no microphone); leave the prompts for the person.
- If Electron already holds Accessibility, the run arms its own Dictate and Compose keys: a key press during a run also reaches the test copy.
- Runs can go side by side (own ports, profile and app data) but share `desktop/out`: build in one run at a time.
- A cloud computer belongs to one live verification profile. Reuse that run for UI work;
  never point a second profile at the same computer. Recovery reconciles retained tasks against
  its owning profile and revokes unknown tasks. The cloud engine holds an exclusive Unix file
  lock for its binding until exit. During the person's private sign-in, stop automated control
  clicks on that window. After their explicit Hand back, inspect status before clicking anything.

Hosted MCP setup can be verified with `up --fixture hosted-mcp`, which also switches on the
hosted preset Render (`Connect Render` under Engineering) and answers Granola's hosts with a
scripted Granola (`Connect Granola` under Productivity, on as it ships). On Connectors, `Add a custom connector`
opens `Add a custom connector`: add the anonymous URL `https://tools.example/mcp`, fill `Connection name`, click `Inspect tools` to inspect `find_contact`,
and `Connect`. `Manage Tools` lists each tool inside `What Atlas can do` (`Actions` list) with an on/off switch and a level
(`Always allow`, `Auto-review`, `Needs approval`), plus `Refresh tools`, `Reconnect`,
`Add account`, and `Disconnect`. Confirm with `rpc mcp.list` and
`fixture evidence hosted-mcp/engine`. This fixture uses a real engine and built UI with scripted
MCP HTTP, never a real provider or live-model judgment.
