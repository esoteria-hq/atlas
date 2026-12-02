# One home folder on the cloud computer, shared by every task

Amended by `2026-11-15-commands-never-read-the-saved-sign-ins.md`: commands no longer read the saved
sign-ins or the password managers' state; the browser alone uses them.

Supersedes the folder part of `docs/adr/2026-10-10-tasks-own-cloud-browsers-and-displays.md`;
browsers and displays stay task-owned.

Each task had private `work/`, `downloads/` and `shared/` folders that no other task could see.
So a file Atlas made in Monday's chat couldn't be opened from Tuesday's: Atlas had to search
published files or the user repeated the work, and a Project was the only way two chats could
share a folder. Grok Bot keeps one home folder per user that every chat and job works in. Atlas
does the same:

- **One home folder.** The cloud computer keeps `/data/home`, shown to Atlas as `~`. Every chat,
  routine and Subagent of the user can read and write any file in it.
- **A task folder per chat.** A chat starts in `~/chats/<name>`, named by the engine from the
  chat's title the first time the chat uses the cloud computer (`chat-<date>-<short id>` while
  it has no title), with a short suffix when the name is taken. The name is kept on the server
  for good: renaming the chat doesn't move its files, and a deleted chat's name isn't reused,
  since its files stay.
- **The engine names the folder.** Every cloud computer request carries the task folder
  (`folder`, relative to the home folder): `chats/<name>`, `routines/<name>`, an old Project's
  moved folder `<name>` for a routine whose one Project it was, or `~`, the home folder's top,
  for a job or event that is neither a chat nor a routine. The service refuses anything else,
  or one that climbs out. Paths are `~/...` or relative to the task folder; a new task's
  `work/x` is just `work/x` in its task folder, and only an old task's `work/` opens its moved
  files. A name already taken, of a task folder or a moved file, is numbered ` (1)` and on.
- **A Subagent works in its assigner's folder.** The engine sends the task folder of the root of
  the Subagent's task family, so a Subagent of a Subagent lands in the chat's folder, and one
  working for a routine in the routine's. Nothing is shared between tasks any more: the
  `artifact_share` tool, the service's `/files/share` route and each task's `shared/` folder are
  gone, and the parent passes paths in the brief.
- **Commands live in the home folder.** A command starts in its task folder with `HOME` the home
  folder, which the sandbox shows at its own path, so `cat ~/chats/monday/leads.csv` works from
  any chat. Every command of every task is signed in to the user's CLI logins, as on Grok Bot's
  computer, and can read the saved sign-ins and the password managers' state (read-only); the
  prompt forbids copying or sending cookies, CLI logins or password-manager data, and Auto
  Review treats sending them out as an action nobody asked for. This is weaker than the
  separation before, by the user's choice: those two guards are all that stand between a
  command and the stores, as on Grok Bot.
- **Files outlive their chat.** Deleting a task leaves its files. Atlas deletes a file with
  `delete_file`, which Auto Review checks as it runs and which moves it to `/data/trash`, kept
  30 days before it is emptied. Nothing restores from the trash, so a delete is permanent for
  the user; the tools still steer Atlas away from `rm` in a command.
- **Older releases keep working.** A request with no folder (an engine on an older release) is
  served from the old per-task work and downloads folders, as before; only sharing between
  them is gone. A cloud computer still on the older release until it next sleeps refuses the
  `folder` field, and the engine asks again without it.

Atlas works for one person, and every task is theirs, so the walls between tasks protected
nothing the user wanted kept apart; they only hid the user's own work from Atlas. We trade them
for one roof. What the walls did protect, two tasks changing one file at once, needs its own
rule: only one task changes a file at a time.

## Considered options

- **Keep private folders and share explicitly** (`artifact_share`, Projects). Rejected: Atlas
  must know in advance which chat will need a file, and the user has to manage Projects.
- **Name the task folder by a hash of the task, as before.** Rejected: neither the user nor Atlas
  can tell where a file came from, and a hash can't be found from another chat.
