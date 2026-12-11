# Desktop updates and releases

Users install Atlas once from a signed Mac DMG, a per-user Windows NSIS installer (unsigned
until Atlas has a Windows certificate: `docs/adr/2026-12-04-a-windows-release-ships-unsigned-until-it-has-a-certificate.md`),
or a Linux AppImage (`docs/adr/2026-12-03-atlas-ships-a-linux-appimage.md`).
Atlas checks its embedded HTTPS feed at launch, every 15 minutes and when focused after a minute.
A published newer version downloads in the background; its card in the rail and Settings → Updates
show its progress (What's new, below).
Once ready, **Restart to update** saves drafts, verifies the package and restarts Atlas. Ordinary
**Quit Atlas** installs a ready update without reopening. Closing the window only hides it.
A ready update also installs by itself while the user is away: the screen locked and the
computer idle ten minutes (`docs/adr/2026-11-02-a-ready-update-installs-while-the-user-is-away.md`).
OS shutdown never starts an install. Active Dictate, Compose, meeting recording or a Device ask
holds an update restart; an ordinary quit during that work leaves the update for another launch.

Text and attachment copies are saved atomically in `~/.atlas/drafts.json` by main through
`window.atlas.drafts`. Main asks the renderer to finish pending copies before an ordinary quit or
update restart. A save or signature failure leaves Atlas open with a visible, retryable reason.
Preferences and sign-in already live outside the app; the installer leaves that data alone.
The next launch compares `~/.atlas/update-receipt.json` with the version and commit in the signed
package's `Resources/atlas-release.json`. Installer exit status alone is not success.

The feed is independent of the hosted profile. A signed-out computer still shows its available
update. A server outage cannot prevent installing a downloaded package. Developer builds have
no updater and say so. Mac signature staging occurs immediately before the install transaction;
background download alone never hands the payload to Squirrel. Drafts finish saving and the window
is held before native staging. Shutdown/work guards are checked again after each preparation.
Shutdown never initiates a new native handoff; a previously requested native install cannot be
safely cancelled once handed off. A signed NSIS release validates the publisher while
downloading; an unsigned one names no publisher, so it checks none. Both use electron-updater's
checksums and refuse downgrades. Before readiness, the driver compares the Mac bundle resource or
the NSIS installer's Comments resource with the feed's version and full commit.

Atlas's coding agent on a Mac (OpenCode) comes with these updates: its version is the one
`cloud_computer/coding_agent/package-lock.json` pins, built into the app, so a new OpenCode
reaches the Mac only with a desktop release. The first coding job after the update downloads it
into the app's data folder, checked against the lockfile, and deletes the earlier version's
download (`docs/adr/2026-11-12-coding-agents-stay-current-through-a-weekly-checked-update.md`).
The user's own Claude Code and Codex on the Mac are theirs and update as they do.

## What's new

Every version says what changed, as T3 Code's app does. A newer build shows as a card above the
account row in the rail: Getting Atlas X with its progress while it downloads, then Atlas X is ready
with the first New line, Update and Later. Update opens a centered confirmation dialog over a
blurred backdrop with the version's notes, Not now and Restart to update, so clicking Update in the
rail never quits the app immediately. Later keeps the card away for the rest of the user's day,
across restarts; Restart to update then waits in the account menu.
The first launch of a version the updater installed shows You're on Atlas X once, and Settings ›
Updates shows the running version's notes. A screen with no rail (Welcome, Signed out, the plan)
shows a newer build as a note at its top right instead, Atlas X is available with Restart to
update, as the top bar did before the card. The too-old notice stays the whole window's.

A version's notes are `desktop/release-notes/<version>.json`: `{new: [{name, sentence}], fixed:
[sentence], more_fixes: N}`. When bumping the version (`desktop/package.json`, `pyproject.toml`,
`uv.lock`, and the cloud computer's `cloud_computer/pyproject.toml` and `cloud_computer/uv.lock`,
which name the same release), the developer runs `uv run --script scripts/release_notes.py X.Y.Z` with their own
Anthropic key in `ANTHROPIC_API_KEY`: it reads the pull requests main merged since the last
`desktop-vX.Y.Z` tag (titles, labels, the start of each description) and has Claude pick the lines
by T3 Code's rules adapted to Atlas: New only for what lets the user do something they couldn't,
removes a real limit, or cuts meaningful steps or wait time from a common task; Fixed only for lost
work or a broken everyday task, routine fixes left in the count; at most five of each, one
sentence of at most 20 words each, describing what shipped at the end of the range, no hype,
internals or dev-only features, nothing when nothing qualifies. A pull request's kind (bug or
enhancement) is its Linear issue's, from its labels; about a quarter carry none, and for those
Claude judges the kind from the title and description. Claude also names the pull requests the
user can't see. The script, as T3's does, counts the rest in code: each bug no line covers and
the user can see, and each line past five, is one of "Plus N smaller fixes." The developer reads
and edits the file and commits it with the version bump. The script runs on the developer's
computer because the release workflow holds no Anthropic key, and a reviewed file in the repo is
what the release reads.

The file is held to the app's own rules (`shared/release-notes.ts`: a name of at most 40
characters, a sentence of at most 160 characters and 20 words, a count up to 999; a line past the
fifth of its kind passes and is counted as a smaller fix) by one check,
`desktop/scripts/check-release-notes.ts`, at three points: `scripts/check`'s desktop checks, so
the pull request that bumps the version fails without its notes, and any change with wrong ones;
the release workflow, before it builds the tag; and `scripts/package-desktop.mjs`. Its error says
how to write the file. An urgent fix with no time for notes commits it empty (`{"new": [],
"fixed": [], "more_fixes": 0}`), which passes, and goes out with no What's new link. The package
step seals the
notes in two places: the package's `atlas-release.json` (`notes`), so this build has its own for
Settings and its first launch whichever way it was installed, and the feed's `latest-mac.yml`
(`releaseNotes`, as JSON text, which electron-updater hands main in `UpdateInfo`), so an older
Atlas shows them before it restarts: the repo is private and users can't open GitHub. Main reads
both at the edge (`shared/release-notes.ts`); a feed without notes, or with notes it can't read,
offers the update with no highlight and no notes box in the confirmation dialog, never an error.

## Independent server compatibility

Desktop versions come from `desktop/package.json`; server versions and commits come from the
engine and its `RELEASE` stamp. Each profile can configure:

```yaml
desktop:
  min_version: 0.1.0
```

The floor is never below 0.1.10, the first public release, which is the floor when the profile
sets none. A desktop naming an older or malformed version receives 426 on HTTP requests and
WebSockets before their route runs; with `desktop.min_version` set, so does a client naming no
version. Sockets carry `atlas-client.<version>` beside
the existing bearer subprotocol; HTTP clients send `X-Atlas-Client-Version`. Authenticated
`/health` and `/client/compatibility` stay available, and `/oauth/callback` retains its one-time
state authorization, as admin links (`/connect/…`) and provider event deliveries keep their own
checks. A compatibility response names `min_version`, engine `version` and `build`;
health reports engine `version` and actual `build`. The desktop's blocking notice names the floor,
which can differ from the newest desktop version. Publish and verify supported packages before
raising a floor. A floor change affects new requests and sockets, not an already-open socket.

A build also has a most it may age: once it is `MAX_BUILD_AGE_DAYS` (14) days
old and the feed offers a newer version, the same blocking notice takes the window until it
updates ("This version (…) is more than 14 days old, and Atlas … is out."). A build's age runs
from `builtAt` in `atlas-release.json`, the time `scripts/package-desktop.mjs` built it; a build
stamped before it was kept, or a developer build, never ages. With nothing newer published, no
build is held, however old.

Admins still use `scripts/deploy`, independently of desktop releases. Provisioning pins each
systemd service's executable to an immutable release directory, then restarts it. Conformance
compares the running PID's executable command with that requested release; a moved `current`
symlink is insufficient. Additive migrations and automatic server rollback remain unchanged.
Server deployment interrupts active runs, as before; schedule it when users are quiet.

## Release setup

No push or merge publishes a stable desktop. `.github/workflows/desktop-release.yml` supports two
channels, `stable` and `nightly`. A `stable` run is manually dispatched against a pushed
`desktop-vX.Y.Z` tag on `main` (refused otherwise) matching `desktop/package.json` and
`pyproject.toml`. A `nightly` run is dispatched manually (`-f channel=nightly`) or on a daily
schedule on `main` (skipped when `PAUSE_NIGHTLY` is `true` or when no new commit landed on `main`
since the newest `nightly-v*` tag), stamps the next patch prerelease version
`X.Y.(Z+1)-nightly.<YYYYMMDD>.<run_number>` without mutating `desktop/package.json` on `main`, and
skips release-notes checks. It builds one universal Mac
app, Apple chip and Intel in one (`desktop/native/mac/build-universal.sh` joins the helper's two
builds), a Linux AppImage on each Linux chip, x64 and arm64, and a Windows installer for each
PC chip, x64 and arm64, each built on its own chip (an ARM PC's on GitHub's `windows-11-arm`), from
that commit, signs packages (Windows once its signing settings are given, below), notarizes Mac
packages, checks every release's fuses, launches each packaged process in isolation (refusing
one that runs as Node) and runs native helper conformance. It checks the desktop's types but runs
none of the tests: the commit is on `main`, whose merge queue already ran the desktop's suite on that commit on Linux, a Mac
(`mac-desktop.yml`) and an x64 PC (`windows-desktop.yml`). On an x64 and an ARM PC it starts the
engine and installs Atlas for real with `install.ps1` (`windows-engine.yml`, `install_only`); the
engine's tests that hold on Windows run on an x64 PC for each PR that reaches them, and on both
PCs each night on `main` and when that workflow is run by hand. `desktop-signing` supplies build secrets,
to the one step that builds the signed packages alone, never the install or an outside
action; `desktop-release` gates stable promotion (configure required reviewers on that environment
before use), and `desktop-nightly-release` promotes nightly builds to `nightly/` without a manual
reviewer gate. All three environments deploy only from `main` (a run uses the workflow on its own
ref, so one dispatched from a pushed branch or tag could otherwise bring its own steps to the
secrets): dispatch stable from `main` naming the tag (`gh workflow run desktop-release.yml -f
channel=stable -f tag=desktop-vX.Y.Z`), or nightly from `main` (`gh workflow run
desktop-release.yml -f channel=nightly`). A dry run (`-f dry_run=true`, from any pushed branch:
`--ref <branch>`) builds that branch's commit for Linux and Windows, unsigned, with no environment
and so no secret, runs the same checks and keeps the packages as the run's artifacts; it publishes
nothing. The Mac is left out, since it can't build without its signing secrets.

Repository/environment variables:

| Variable | Meaning |
|---|---|
| `ATLAS_DESKTOP_UPDATE_URL` | Public HTTPS base, such as `https://downloads.example.com/atlas`; no credentials/query. A smoke build takes one only when given (verify-atlas's update run) |
| `ATLAS_WINDOWS_PUBLISHER` | Exact certificate publisher expected by the Windows updater; set only with Windows signing settings |
| `ATLAS_WINDOWS_SIGNING_ENDPOINT`, `_ACCOUNT`, `_PROFILE` | Azure Trusted Signing's endpoint, account and certificate profile, when Windows signs that way |
| `DESKTOP_PUBLISH_ROLE` | AWS OIDC role limited to the release bucket/prefix |
| `AWS_REGION` | Release bucket region |
| `DESKTOP_RELEASE_BUCKET` | Existing S3 bucket served by the HTTPS feed |
| `DESKTOP_RELEASE_PREFIX` | Bucket key prefix corresponding to the feed base, such as `atlas` |
| `PAUSE_NIGHTLY` | Set to `true` to pause scheduled nightly builds without affecting manual runs |

Secrets: `MAC_CSC_LINK`, `MAC_CSC_KEY_PASSWORD`, `APPLE_ID`, `APPLE_APP_SPECIFIC_PASSWORD`,
`APPLE_TEAM_ID`, for Windows either `WINDOWS_CSC_LINK` and `WINDOWS_CSC_KEY_PASSWORD` or
`AZURE_TENANT_ID`, `AZURE_CLIENT_ID` and `AZURE_CLIENT_SECRET`, and the IDs of Esoteria's
desktop apps the Mac build carries for a Self-hosted Atlas's one-click Google, Microsoft and Slack
sign-in: `GOOGLE_DESKTOP_CLIENT_ID`, `GOOGLE_DESKTOP_CLIENT_SECRET`, `MS_DESKTOP_CLIENT_ID`,
`SLACK_DESKTOP_CLIENT_ID`
(`docs/adr/2026-12-04-the-signed-mac-app-carries-esoterias-desktop-app-ids.md`; a release
without them builds, and connects through the user's own app, as its Windows and Linux builds
always do). Use the same Mac Developer ID team
and Windows publisher across releases. Certificates must permit unattended signing; a hardware
signing service would require adapting the signing configuration. Keep secrets in GitHub, never
in the repo. The workflow creates no bucket, distribution, role or certificate:
`scripts/setup-releases-and-payments.sh` walks an admin through making them, the GitHub
environments and secrets, and Stripe.

The base maps to `<channel>/darwin/universal`, `<channel>/linux/x64`, `<channel>/linux/arm64`,
`<channel>/win32/x64` and `<channel>/win32/arm64`, where `<channel>` is `stable` or `nightly`.
Users switch between Stable and Nightly in place under Settings › Updates (any legacy `canary`
preference saved in `~/.atlas/desktop-state.json` maps to `nightly`). Each gets `latest-mac.yml`, `latest-linux.yml`, `latest-linux-arm64.yml`
or `latest.yml`. An update payload is named by version, platform and architecture alone
(`Atlas-X.Y.Z-win32-x64.exe`, `scripts/release-artifacts.mjs`), and the Mac zip and the Windows
installer each have a `.blockmap` beside them, so an update downloads only the blocks that changed.
For the running version's blocks electron-updater reads the blockmap it saved when it last tried a
partial download, and only when it saved none fetches it by the new payload's name with the
running version in place of the new one. With a commit in the name that file would exist in no
release, so the first update after a Windows install, and a Mac's first two, would download
whole. The commit stays in the manifest (`releaseName`), the package and the Mac DMG's name. An
AppImage carries its blockmap inside it, so its name doesn't matter here. A Mac's first update
after the DMG downloads whole whatever the names, as electron-updater keeps no zip until it has
updated once; Windows keeps its installer from the start. Macs update from the zip, so
`latest-mac.yml` lists the zip alone: the DMG is signed, then notarized by Apple and its ticket
stapled in after the build, which changes its bytes, and `release.json` names it with its digest
for the publisher to check. The publisher
validates every target it's given (`--targets`, the Mac by default), identities and SHA-512
checksums before changing S3. It uploads immutable payloads first, conditional channel manifests
next, and last copies the Mac DMG to `stable/darwin/universal/Atlas-latest.dmg` (no-cache, saved as
`Atlas.dmg`), each AppImage to `stable/linux/<arch>/Atlas-latest.AppImage` (saved as
`Atlas.AppImage`) and each Windows installer to `stable/win32/<arch>/Atlas-latest.exe` (saved
as `Atlas.exe`). The DMG's is the fixed address esoteria.ai's Download for Mac button and the server's download
page (`/download`, `atlas.gateway.downloads`) link, always the newest. Existing payloads
cannot change bytes; existing versions cannot change commit; stable cannot go backwards. As a
payload's name holds no commit, a version once uploaded, even by a promotion that failed before
its manifest, is built again only from the same files: another build takes a new version.
CloudFront must respect `no-cache,max-age=0` for manifests (minimum TTL zero); payloads may cache
for a year. Public artifacts contain desktop code only, never profile data or engine secrets.

Each Linux feed is signed by Esoteria's release key, its signature `<feed>.sig` beside it and
written right after it; `--sign` writes it, and the publisher refuses a feed the keys in
`desktop/build/linux-update-keys.pem` don't verify
(`docs/adr/2026-12-04-linux-updates-are-signed-by-esoterias-release-key.md`).

`--folder <dir>` lays a release out in a folder by the same keys and rules instead of S3, each
Linux feed's signature included, for a test feed an HTTPS server serves (Release verification).

### Signing a Windows release

A Windows release is signed only when one way's settings are all given, each with
`ATLAS_WINDOWS_PUBLISHER`, the publisher exactly as the certificate names it (its subject's CN):
a certificate file, `CSC_LINK` (a path, URL or base64 `.pfx`) and `CSC_KEY_PASSWORD`, which the
workflow fills from `WINDOWS_CSC_LINK` and `WINDOWS_CSC_KEY_PASSWORD`; or Azure Trusted Signing,
a service principal (`AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET`) with the
Trusted Signing Certificate Profile Signer role, and `ATLAS_WINDOWS_SIGNING_ENDPOINT` (the
account's region, such as `https://eus.codesigning.azure.net`), `ATLAS_WINDOWS_SIGNING_ACCOUNT`
and `ATLAS_WINDOWS_SIGNING_PROFILE`. `scripts/windows-release.mjs` turns them into
electron-builder's `signtoolOptions` or `azureSignOptions`, refuses settings half given, and
refuses `ATLAS_WINDOWS_PUBLISHER` alone: an unsigned app naming a publisher refuses every update.
With none given, the release builds unsigned and its stamp says `"signed": false`.

To switch signing on, add one way's secrets and variables to the `desktop-signing` environment
and `ATLAS_WINDOWS_PUBLISHER` beside them, and release. The release workflow then checks the
installer's, `Atlas.exe`'s and the helper's Authenticode signatures; the next unsigned Atlas
accepts that signed update, since it checks no publisher, and every signed Atlas after it holds
each update to that publisher, so keep it, and never release unsigned again. A certificate on a
hardware token can't sign unattended; Trusted Signing can. Check a signing setup before a release
by building on a Windows PC with the settings in its environment (`bun run --cwd desktop package`):
`Get-AuthenticodeSignature` on the installer then names the certificate.

### Removing Atlas from Windows

Settings › Apps › Atlas › Uninstall runs electron-builder's per-user uninstaller, which closes
Atlas and its helper, then, from `scripts/windows-release.mjs`'s include: runs the app's own
`resources\install.ps1 -Uninstall` (the engine's two Scheduled Tasks, its code and settings in
`%LOCALAPPDATA%\atlas`, and its browser settings in `%TEMP%\atlas-cloud-computer-0`), and removes
the login item, the app's data (`%APPDATA%\atlas-desktop`) and its downloaded updates
(`%LOCALAPPDATA%\atlas-desktop-updater`). The user's own data in `~\.atlas` stays, as
`install.sh --uninstall` keeps it. Every update runs the old version's uninstaller too, so this runs
only when it isn't one (`${ifNot} ${isUpdated}`).

S3 cannot atomically replace three objects: a failed promotion can advance only some feeds.
Rerun the same staged release to finish and verify every feed before raising the server floor.
Conditional ETags refuse competing promotions. Repair a faulty desktop with a higher version;
server rollback is a separate admin operation. Automatic desktop rollback is not provided.

## Release verification and migration

Before approving promotion, test two signed versions on a real Apple chip Mac, an Intel Mac and Windows x64
using an isolated HTTPS feed base and the same signing identities. Build both with
`bun run --cwd desktop package` and that test feed in `ATLAS_DESKTOP_UPDATE_URL`; gather the
three output folders and use `scripts/publish_desktop.py` against the test bucket/prefix.
Start A, save sign-in/preferences, type unsent words and attach a file, publish B, watch background
download, then use Restart to update. Confirm B's version/commit, sign-in, settings, words and
attachment bytes. Repeat for ordinary quit (no relaunch), bad signature/checksum, unavailable feed,
active Dictate/Compose, repeated clicks, failed draft save and OS shutdown. Verify permissions still
belong to Atlas. Production builds use the production feed and receive the same package checks.
Record the upgrade evidence in the release approval. Automated logic tests do not replace this.

The packaged probe can verify an installed or staged process without reading a profile:

```sh
python3 scripts/verify-desktop-package.py /Applications/Atlas.app/Contents/MacOS/Atlas \
  --version X.Y.Z --commit <full-commit>
```

On Windows pass the installed `Atlas.exe` path. It uses a temporary Electron data directory and
reports the actual running package version, commit, bundled helper and Atlas's coding skills
(`cloud_computer/coding_agent/skills/`, carried as `coding-skills`). This is an identity and
launch check, not an installer upgrade test. For a local unsigned Mac bundle: build the release
helper, run `bun run --cwd desktop build`, then `node scripts/package-desktop.mjs --smoke`.
Smoke output cannot be promoted. Release packaging refuses an uncommitted desktop tree. Only the
signed release is Atlas (`ai.esoteria.atlas`); a smoke build, signed by hand or not, is Atlas Dev
(`ai.esoteria.atlas.dev`, `scripts/desktop-identity.mjs`), so its switches in System Settings'
permission lists are its own rows and never pass for Atlas's (live 2026-11-08: a test build's
Input Monitoring row read on beside the real Atlas's, which stayed off).

Old Atlas used a custom manifest and thin installer; it cannot consume this feed or payload layout.
Start migration with a one-time signed DMG/NSIS installation and set up the new server connection.
Keep the new feed separate from the old manifest namespace. Do not point old clients at this feed,
copy an old token to a different profile, or assume an old install can use an automatic updater
bridge. The Mac bundle id remains `ai.esoteria.atlas`, but signing identity changes can still prompt
for permissions. Do not claim old Atlas's ad-hoc grants survive the first Developer ID installation.

Sources for the independent implementation:
[Old Atlas map](../old-atlas.md), local Hermes updater patterns,
[electron-builder v26 update contract](https://www.electron.build/v26/docs/features/auto-update/),
[GitHub runner labels](https://docs.github.com/en/actions/reference/runners/github-hosted-runners),
and [S3 conditional writes](https://docs.aws.amazon.com/cli/latest/reference/s3api/put-object.html).
No Hermes source was copied.
