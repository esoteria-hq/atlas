# The engine reads files itself where no Mac app does

Status: accepted (2026-12-03).

On a Mac the engine reads the user's documents by asking the Atlas app over the device line
(`files.changed`, `files.scope`, `files.read`, `files.search`, `files.list`;
`docs/adr/2026-10-10-the-server-asks-the-reps-mac-over-a-line-the-mac-opens.md`). A Self-hosted
Atlas on Linux, in Docker, or on Windows has no Mac app to ask, so the Rolodex had no documents
source and chat's Files tools refused with "switch it on in Atlas on their Mac".

## Decision

- **The engine's own Device.** Where the engine runs off a Mac and is self-hosted
  (`config.self_hosted`: no gateway serves it), `atlas serve` attaches a Device of its own
  (`ENGINE_DEVICE_ID`, `api/engine_files.py`) whose line answers the five Files asks from the
  engine's disk, as the Mac app answers them: Filter 1, the same shapes, the same refusals. Every
  caller (the Files tools, `Read` with a `machineId`, the Rolodex's readings, the Device watches)
  reaches it through `Devices` unchanged. Esoteria's server is Linux too, and is never
  self-hosted, so it never reads its own disk.
- **Platforms are data.** `atlas/devices/local_folders.py`'s `PLATFORMS`, keyed by
  `sys.platform`, holds each platform's folders under the home folder, its off-limits places and
  whether its names ignore case. Linux has Desktop, Documents and Downloads. A Mac has no entry.
  Windows is a new entry there, with no new branch elsewhere.
- **Docker reads a mount.** Documents mounted where `ATLAS_DOCUMENTS` names (the image's
  `/documents`, outside its volume), else at `<ATLAS_HOME>/documents`, are read as a folder of
  their own ("Mounted documents"). Inside Atlas's own folder it is exempt from the rule that keeps
  that folder off-limits, only while it is a real folder there, never a link.
- **The user's switches live in config.yaml.** `files:` turns each folder off (`downloads: off`)
  or all of them (`files: false`), and `files: home:` names the home folder to read (the user's
  own when the engine runs as a service user, a verify run's stand-in). Each pass re-reads it.
- **Reach is the folders, for chat too.** On a Mac chat reaches the whole Mac
  (`docs/adr/2026-10-12-files-reach-the-whole-mac-at-the-reps-request.md`). Here the engine may
  run on a shared server under its own account, so chat reaches only the folders switched on.
  Where keys and sign-ins are kept is refused however a path gets there, links followed first:
  the Mac's list (SSH and cloud keys, browsers' profiles, password managers, `~/.atlas`, shell
  start-up files, key-named files) with each platform's own places. A folder the user opens may
  hold a copy of a home, so the places only keys and sign-ins use (`.ssh`, `.aws`, `.netrc`,
  `.git-credentials`, `.docker/config.json`, browsers' profiles, keyrings) are refused at any
  depth, and the rest (`.atlas`, `.docker`, shell start-up files) at the root of the home folder
  and of each folder Files reads. Since 2026-12-04 the Mac's `off-limits.ts` keeps the same rule
  (its keychains, browsers' profiles and password managers at any depth too), and both read the
  names they share from one list, `atlas/devices/off_limits.json`, which since 2026-12-06 holds
  Linux's keyrings, browsers' profiles, password managers and NSS's keys (`.pki`, `.local/share/pki`) too.
- **Search without Spotlight.** A search walks names breadth first, at most 20,000 entries looked
  at and 5,000 kept, as the Mac's own fallback walk does. It also looks inside files the common
  reader reads, newest first: at most 2,000 files a search, 20 of them converted documents (about
  half a second each), keeping what it read for the next search. `walked` says when it left some
  unread. Changed files come from the files' own modification and status-change times, as the
  Mac's check of each Spotlight hit does.

## One owner of a computer's files

Two Devices could answer for one disk: a Linux engine's own Device, and an Atlas app on the same
computer. A computer's files have one owner: the Atlas app on a Mac, the engine's own Device
anywhere else. `Devices` keeps Files off for any app whose platform isn't `macos` (only the
engine's own Device is exempt), and the engine's own Device never attaches on a Mac.
`tests/devices/test_one_files_owner.py` holds the rule. A Mac app on another computer, connected
to a Linux engine, still answers for that Mac's files: a different disk.

We chose the engine over a Linux or Windows app because the engine is there on every self-hosted
computer, Docker and headless servers included, where no app runs. On a Mac the app keeps the
folders, because macOS grants folder access to the app.

## What the computer is called

The model and the user read of the computer whose files Files reads: a Mac where its app answers
for them, else that computer as the desktop calls it: a computer on Linux and in Docker, a PC
on Windows and where the kernel is Microsoft's (WSL, Docker Desktop on Windows). `atlas serve` records which as
it attaches the engine's own Device (`atlas/files_computer.py`), and the Files tools, the Rolodex's
readings, memory's cites and the capability line read it. Beside a Mac app with Files on, both
answer: the Files tools describe the Mac and, by `machineId` engine, the computer Atlas runs on,
and each step names the computer its `machineId` goes to.

Amended 2026-12-04: the Files tools first kept their Mac names, thought unread by the user. The
model reads them and says them back: on Linux with no Mac, live DeepSeek told the user "your
Mac" in 7 of 8 file searches, and a replay of that chat's first step took the computer for a
Mac 16 of 16 times with the names changed alone, 14 of 16 with the prose changed alone, 1 of 16
with both. So they are SearchComputerFiles, ListComputerFolder and ListChangedComputerDocuments,
in a `computer` namespace with ListMachines and FetchConnectedActivity (`mac` keeps what only a
Mac serves), and their old names resolve through `atlas/tool_names.py`, which carries saved
sessions and Auto Review rules over. Every prompt and tool sentence off a Mac says computer, or
names a Mac-only feature as "a Mac of the user's" (`tests/harness/test_no_mac_off_a_mac.py`).
The Rolodex names the source `computer documents` in log.md off a Mac, so a Linux profile set up
before this reads its documents back once more.

## Consequences

- The engine's own Device is remembered like any other Device, and shows in ListMachines under
  the computer's host name, or "This PC" on Windows, where a host name is one the user never
  chose (DESKTOP-7H3K2LQ). The Account's list leaves it out (`rep.get`): it signs in nowhere, so
  each computer is listed once, by the app on it, and a headless engine's computer not at all.
- On Windows (`win32`), the folders are where its known-folder API says (OneDrive's Documents
  included), the account's own home is its profile folder whatever USERPROFILE says, `AppData`
  is off-limits whole (browsers' profiles, DPAPI's keys, Credential Manager, password managers,
  Atlas's install), names ignore case, and a junction, like any link to a folder, is never
  walked into.
- A verify run writes `files: false` to its profile, or `files: home: <stand-in>` with
  `--files`, so a Linux run never reads the developer's own home.
- Not yet: a Settings switch for these folders (config.yaml only), XDG's localized folder names,
  and the Mac's matching of names that look alike but are spelled differently (`names.ts`).
