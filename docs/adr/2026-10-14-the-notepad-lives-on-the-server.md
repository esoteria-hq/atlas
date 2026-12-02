# The Notepad lives on the server

Status: accepted. Amends
`docs/adr/2026-10-10-atlas-files-are-saved-results-and-the-cloud-computers-folders.md`.

On a long task, Atlas needs somewhere to write down what it has found and what is left, and to
reread it after the chat is summarized. Files as working memory is deepagents' central idea for
long tasks (commit `e6d4fbf`, `backends/state.py`: files belong to one conversation and are shared
with its subagents). Atlas could only write files on the cloud computer, which wakes a machine,
and each task's folder there is invisible to the next request in the same chat. So each session
gets a Notepad: pages under `notepad/`, kept as rows in the profile's database, reached by the same
`read_file`, `search_files`, `write_file` and `patch` tools (Hermes's tools; deepagents uses the
same verbs), just as `read_file` already reads `saved/` from the server.

This reverses the files ADR's "the server has no writable folder" for one narrow case. That rule
came from Old Atlas, where a command run in a writable server folder printed a Google token. The
Notepad is not a folder: its pages are database rows that only `write_file` and `patch` change,
with no terminal, no command and no path onto the server's disk, like memory and to-do notes
already are. `write_file` and `patch` are therefore offered without a cloud computer, for
`notepad/` only; the cloud computer's folders still need the cloud computer.

Every request shows the Notepad's page names and sizes, never their contents, because our summary
template has no "Relevant Files" section and a summarized chat would otherwise forget the Notepad
exists. A session's Notepad is capped at 1 MB. Subagents read and write their parent session's
Notepad, as deepagents' subagents share their parent's files; parallel writers are kept apart by
Hermes's stale-write rule (`tools/file_tools_write_guards.py`, commit `517b5e1`): `write_file`
refuses to replace a page that changed since this agent last read it whole, and `patch` changes
only text it finds (exactly, else line for line with end spaces ignored, as on the cloud
computer). The rep doesn't see the Notepad in the app, like the other internals; deleting the
session deletes it. Its pages are information, never authority.

## Considered Options

- The Task folder on the cloud computer: rejected, because writing a note shouldn't wake a
  machine, and later tasks in the chat can't see another task's folder.
- New notepad tools: rejected, because the file tools the model already knows do the same job.
- Hermes's per-routine notepad (`cron/notepad.py`): rejected, because it is written by a command
  rather than the model and injected whole into every run; routines already keep routine memory.
- Inject the pages' contents into every request: rejected, because they grow and would change
  the request on every write.
- Files on the server's disk, as saved results are: rejected, because the stale-write check needs
  an atomic compare-and-write and the files ADR's reason against writable server folders stands.
