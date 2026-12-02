# Files reach the whole Mac at the rep's request

Status: action policy narrowed by `docs/adr/2026-10-15-requests-authorize-ordinary-work.md`.
Supported ordinary requested file edits execute within scope; destructive trash and replacement
retain review or refusal even when the old file can be recovered. Credential boundaries and
on-demand Device access remain. "Never runs a program or command on the rep's Mac" is narrowed by
`docs/adr/2026-10-23-atlas-runs-read-only-commands-on-the-mac-inside-a-box.md`: read-only commands
run in a sealed box once the user switches Commands on. The original rationale below is retained
as history.

In chat, Atlas can find, read, open, create, edit, rename, move, copy and delete files anywhere on
the rep's Mac, asking the Mac over the device line at the moment the rep's request needs it
(`docs/adr/2026-10-10-the-server-asks-the-reps-mac-over-a-line-the-mac-opens.md`). Search is the
Mac's own Spotlight. Before this, Files meant only the four folders the LLM wiki reads (the Wiki
folders), and chat had no way to them at all: "get the pricing deck on my Desktop" failed. The rep
chose the whole Mac and every change, because the rep's request is the permission
(`docs/adr/2026-10-10-the-reps-request-authorizes-execution.md`) and a rep's files sit wherever
they put them.

Three limits hold whatever the rep asks. Where passwords and sign-ins are kept (the Keychain,
`~/.ssh`, browser profiles, password managers, Atlas's own folder) stays out, under the invariant
that credentials stay private. Anything Atlas deletes or saves over goes to the Trash, so every
change can be undone from Finder. And Atlas changes files only: it never runs a program or
command on the rep's Mac; that work belongs to the cloud computer. Compose only reads.

## Considered options

- **Mirror the folders to the server, as Old Atlas first did** (its ADR-112). Rejected for the
  reasons in `docs/adr/2026-10-10-the-llm-wiki-reads-documents-where-they-sit.md`: an outage, a
  growing disk and copies of files the rep had deleted.
- **Only the Wiki folders, read-only, as Old Atlas's on-demand reads were** (its ADR-1354, scoped
  by its read scope). Rejected by the rep: a file in `~/Work/Clients` is as much theirs as one on
  the Desktop, and "move it", "rename it", "save it here" are ordinary asks.
- **An approval card for each change.** Rejected: the Trash makes a change undoable, so a card
  would add a click without adding safety.

## Consequences

- The Files switch on a Mac decides whether Atlas may touch its files at all; the folder switches
  decide only what the LLM wiki reads on its own. Chat is never limited to the Wiki folders.
- A folder macOS guards (Desktop, Documents, Downloads, removable and network volumes) shows
  macOS's own prompt the first time Atlas reaches it; Full Disk Access, which iMessage already
  asks for, covers the rest.
- Nothing works while the Mac sleeps or Atlas isn't running on it; Atlas says so at once.
- A connected Obsidian vault stays Obsidian's: Files reads it but leaves its changes to the
  Obsidian tools, which guard against overwriting the rep's own edits.
- The places that stay out are found from the macOS account's own home (`os.userInfo().homedir`)
  as well as from HOME, so a changed HOME never unguards them. Atlas started with a stand-in HOME
  (verify-atlas's `up --files`, which proves Files on made-up documents) reaches only that folder:
  every path outside it is off-limits, so a run can't read the developer's own files or drives
  when asked for an absolute path. A user's Atlas runs with HOME as the account's home, where
  this changes nothing. Added 2026-11-03 after a verify run read a file outside its stand-in.
