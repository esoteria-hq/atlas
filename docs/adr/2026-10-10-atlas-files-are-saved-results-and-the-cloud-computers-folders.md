# Atlas's files are its saved results and its cloud computer's folders

Status: accepted. Amended by `docs/adr/2026-10-14-the-notepad-lives-on-the-server.md`:
the session's Notepad (`notepad/`) is writable on the server, as database rows only.
Amended by `docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md`: the cloud
computer's `work/`, `downloads/`, `shared/` and Project folders are replaced by one home folder,
`/data/home` (`~`), that every task shares; each chat and routine starts in its task folder there,
and the old folders are moved into `~/earlier/`.

Atlas has Hermes's four file tools, `read_file`, `search_files`, `write_file` and `patch`, over
one set of folders that live on two machines:

- `saved/` is the session's saved results: the whole of every tool result too long to send at
  once (a web page, a Drive file, an email thread, terminal output). It stays on the server, in
  the session's own folder, and is read only.
- `work/` and `downloads/` are the cloud computer's own folders, where Atlas reads, writes and
  edits files, and where the terminal works.

Nothing else on either machine can be reached: the tools take a path in one of those folders and
refuse any other before asking anything. The model learns one habit, that anything long is a file
it reads and searches, instead of a special tool for each kind of saved result.

Saved results stay on the server, not on the cloud computer as Hermes would have it (its file
tools act on its terminal's machine). They hold copies of the rep's mail, Slack and files, and the
cloud computer browses strangers' websites all day: it is the machine most likely to be broken
into. On the server they are read without waking the cloud computer, and reps without one still
have them. Writing happens only on the cloud computer, where nothing reachable holds a token or a
key; the server, which holds the rep's database, tokens and Atlas's keys, has no writable folder.

## Considered options

- **Separate tools for saved results** (`saved_read`, `saved_search`). Built first, then replaced:
  two more tools to learn, unlike the file tools models are trained on.
- **Saved results on the cloud computer**, so every file is in one place, as in Hermes. Rejected:
  the rep's mail would sit on the most exposed machine, and reading a long page would wait for it
  to wake.
- **A writable workspace on the server**, as Old Atlas had (`~/.atlas/workspace/<client>`).
  Rejected: Old Atlas's jail missed one folder and a command printed a Google token (its
  ADR-1355). The cloud computer does the same work with nothing to leak.
- **Hermes's reach: the whole machine but a denylist.** Rejected for the same lesson: an
  allowlist of three folders, not a list of what to avoid.

## Consequences

- `write_file` and `patch` are offered only with a cloud computer; `read_file` and
  `search_files` always, `saved/` being there for everyone.
- The Drive and OneDrive tools are `connected_files_search` and `connected_file_read`, so they
  aren't mistaken for `search_files` and `read_file`.
- A saved result to change is copied into `work/` first.
