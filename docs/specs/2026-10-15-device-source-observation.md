# Selected Device source observation

Status: retired 2026-10-17. Atlas no longer checks apps on a timer, and nothing selects these
resources any more (`.scratch/proactivity-wiring/spec.md`); kept for the record of what was built.

Files, iMessage, Apple Notes and Obsidian observations use the authenticated existing Device line.
An online connector alone never establishes monitoring. The user selects a current readable source
through `device.watch`; `device.watch_list` returns selections, enablement, access problems and the
last verified read. Use the remembered ID from `device.list`, an enabled connector and an exact
resource identity returned by its existing reader. Disable the same selection with `enabled:false`,
including while the Device is offline. This read selection does not authorize external actions.

## Selection and compatibility

For Files use a native `~/…` file path or a folder ending in `/`. The new read-only `files.scope`
ask verifies the current background Reach: enabled Files/Wiki folders, real path, permission,
hidden/code/app exclusions, connected vault exclusion and supported downloaded file kinds. It
answers with the settled path, as the Device names it in its change feed (links followed, `.` and
case settled), and `device.watch` stores that form (`device_current.shown_file`). It also answers
`read_path`, the same file or folder as `files.read` and `files.list` name it, where it really is:
with Desktop or Documents kept in iCloud Drive the feed says `~/Desktop/x` and a read says
`~/Library/Mobile Documents/com~apple~CloudDocs/Desktop/x`, so each check compares a read's answer
with `read_path` and keeps the feed form. An event routine's Files selector is settled the same way
before its coverage is checked (`routine_event_coverage.settle`, on save, on a proposal and when a run derives a routine,
before it is narrowed against the selector it came from), so a
selector written through a link, with `./`, in another case or in the read form still matches its
watch and its receipts; one whose Mac can't answer then is judged as written. Broader on-demand
read permission does not expand background scope. Overlapping file/folder selections are rejected to
keep one resource owner. Older Devices that cannot answer files.scope require an app update; they
cannot silently claim working background coverage. Older engines do not ask for this method, and the
new native app leaves existing response shapes unchanged.

For iMessage use an exact `chat_id` returned by Messages. Native stable row IDs are returned only
when `imessage.read` opts into `include_ids:true`; older engines omit this flag and still receive the
old strict response. Older Devices that omit row IDs retain an explicitly incomplete identity
snapshot. Author/from-me is evidence, never grounds for suppressing independent user messages.

For Apple Notes use an exact readable note ID on a permitted Mac. No cloud Notes webhook exists.
For Obsidian use an exact relative note path in the currently connected vault on Mac or Windows.
The selected vault ID is pinned after a verified read; a vault or connector/folder scope change
requires reselecting sources. Reads never fall back to another Device or traverse another vault.

## Durable checks and current evidence

Selected checks persist separately from Wiki ingestion. Files reuse existing Spotlight change pages,
not another filesystem watcher or source mirror. Each watch owns its bounded catch-up window and
continuation; the next window starts from the completed window's end, with a minute's overlap
(`device_watches.window`, `covered_until`). Exact files compare native fingerprints and presence.
Folder receipts contain only changed permitted children; unselected files are never read. At most
200 known child identities, versions and fingerprints are retained, and up to 20 oldest observed
children are rechecked in rotation after a traversal. This does not establish complete tree/deletion
history.

Notes and Obsidian compare bounded current selected note content, up to 24,000 characters.
iMessage compares the latest 50 rows of a selected conversation. Long content, additional history,
unsupported file extraction and missing message IDs are explicitly incomplete. Files read at most
2 MiB through the existing chunk reader and verify whole-content fingerprints before extraction.
No complete chat history, vault, local tree or wiki content mirror is created.

Every emitted receipt contains Device/resource/version and immutable watch revision/scope identity.
The normal source pipeline reads actual current permitted evidence again before Atlas investigates
related private Open items. A unique accepted event routine may own the receipt; otherwise ambient
Atlas investigates directly. No Jev is introduced. Quiet model text remains private; useful results,
questions, file requests and blockers use existing execution cards. Absent/inaccessible resources
never prove an unfinished outcome was fulfilled, and a successful send does not imply reply intent.

Confirmed native file saves record the returned path and exact saved-byte hash; file operations
record affected native paths. Confirmed Obsidian writes record the returned vault/path/fingerprint.
Private Notes appends and existing reviewed sends supply successful Device action receipts.
Only exact content hashes identify matching file/vault edits. Notes/iMessage receipts provide
confirmed action context without claiming a particular native row is an echo. Timeouts and
uncertain results never invent success; independent user edits remain observable.

## Availability and acceptance

Offline Devices are not awakened or substituted. Stored selections and versions survive restart;
reconnect checks current permitted state within bounded coverage. Disabling a selection, Device
connector/scope change or removing a Device fences queued work and in-flight reads before and
after native waits. Provider/native permission failures retain retry eligibility and honest health.
`source.list` exposes needs-setup, interrupted, unavailable/paused and actual selected monitoring
through the existing Account Device cards. A Device row appears only for a connector with an
enabled selection there, and Mac-only connectors only on a Mac. Incomplete history and reader
bounds remain visible.

Software evidence: `tests/api/test_device_observation.py` drives authenticated Device frames,
normal RPC/worker/clock, private context-first investigation, cards, current scope removal,
permissions, folder isolation, restart/reconnect, exact private-write receipts, unique event-routine
ownership and unchanged-state silence. `tests/api/test_device_retry_exhaustion.py` verifies queued
Device reads honor the existing retry horizon: exhaustion becomes one durable access question on
the same card, clock advances do not requeue it, and Restore or Stop keeps that exact execution's
identity. Restoring access rereads current source context; ordinary chat stays private. Native `mac-files.test.ts` validates current filters and
scope negotiation; `imessage.test.ts` validates opt-in stable IDs and strict old-engine compatibility.
Existing Device tool tests cover ordinary reads/writes and Mac/Windows vault behavior. Shared
integration/type generation and batch review remain the parent implementation's gate. Live macOS
Automation/Full Disk Access, iCloud placeholders, actual Spotlight timing, installed-app upgrade,
Windows vault selection and disconnected/sleeping hardware require the external acceptance in
verification ticket 42; scripted evidence does not claim these have been exercised.
