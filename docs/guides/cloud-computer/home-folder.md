# The home folder

The Home folder and task folders (`workspaces.py`), the trash, one writer per file, uploads, no Projects, the move-in (`moving_in.py`), storage, where captures are saved and repository transfers. Moved from `cloud_computer/AGENTS.md`.

- `workspaces.py` owns the home folder (`/data/home`, `~`) and each request's task folder in it (`folder`, checked by `contracts_base.TaskFolder`: `chats/<name>`, `routines/<name>`, a top-level `<name>` that isn't one of the home folder's own folders (`contracts_base.HOME_FOLDERS`; an old Project's moved folder a routine took over) or `~`, the home folder itself, for a background task that is no chat or routine; any task reads and writes any file there, `docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md`), and the old task work/download folders, which a request with no `folder` is served from (made when missing). For a request with a `folder`, `work/` and `downloads/` name the task's old folders only when it has them (`Workspaces.old_folders`: their moved place in `~/earlier/`, or `/data/tasks/<digest>/work` already on disk before the move); nothing makes them for a new task, whose `work/x` is just `work/x` in its task folder and whose `downloads/` names the home folder's `~/downloads/`, where every task's Chrome saves once such a request selected its browser, or any request of a task that named a folder before (`Workspaces.downloads`, `Browsers.select(downloads=)`; the folder a task last named is kept in `/data/tasks/<digest>/folder`, so a restart keeps it); each browser's download record stays in its task's own folder, so `/downloads/status` still says which task's browser made each download. Deleting a task (`/tasks/delete`, `Workspaces.forget`) removes its own folder under `tasks/` (browser profile, old work/download folders, download record) and never touches the home folder, so its files outlive it. `/files/delete` moves a file or folder into a new entry under `/data/trash/` (outside the home folder, so no task or command reaches it), below its folder's name and path (`home/chats/…`), copied then removed when on another disk (checked whole first, so one holding a pipe or socket is refused untouched; when the copy is in the trash but part of the original can't be removed, the refusal says so and names what is left); the service empties entries older than 30 days as it starts and every hour (`Workspaces.empty_trash`). The home folder's own folders (`contracts_base.HOME_FOLDERS`) are never deleted. One writer per file (`file_holds.py`): `/files/write`, `/patch`, `/upload` and `/delete` with a `folder` take a hold on that home-folder file for the task; while another task holds it, a file below it or a folder above it the change is refused with 409 naming the holder's chat or routine (a background task for `~`). Reads are never refused. A hold counts only while its task's execution lease is live and for 30 idle minutes after its last computer request (`IdleClosing.after`); in-flight requests and running background commands keep its holds live, and lease heartbeats do not renew them; `/tasks/stop`, `/tasks/delete` and `/browser/release` end it. Holds live in memory (quiesce stops every execution anyway); terminal commands take none. `files.py` opens paths using directory descriptors and no-follow flags, admits only regular bounded files and checks expected digests. There is no sharing route: any task opens any home-folder file by its path. `/files/upload` takes a new file of any bytes from elsewhere (the user's Mac) about 4 MB a chunk in order, staged under a hidden name and linked into place with its last chunk, never over a file already there: that refusal is a `NameTakenRefusal` (`name: "taken"`), whose words an engine on 0.1.10 still reads, so they stay. Terminal work cannot read browser profiles or service keys, including through symlinks and races.

There are no Projects: no route, request field or sandbox mount names one but the move list's (`/home/move-in`'s `projects`, below), and a request carrying
`project_ids` or `write_project` is refused. The old `/data/projects/<id>` folders stay on the disk
untouched until the move into the home folder carries them to `~/<project name>/`.

`moving_in.py` serves `/home/move-in`, the engine's move list (each task's id and its chat's
title, each Project's id and name), one
move at a time: each task's `work/` into `~/earlier/<title>/` and `downloads/` into `downloads/`
there, other task folders with work into `~/earlier/unnamed-<digest[:8]>/`, each Project into
`~/<name>/` (` (1)` and on when a top-level name is taken; the answer says where each went, so
the engine gives a routine with that one Project the folder), and `/data/work`,
`/data/downloads` and `/data/shared` into `~/earlier/before-tasks/` (following only the links
provisioning left from them to `/data/projects/.profile/<name>`, which stay). The plan is written to
`/data/moving-in.json` before anything moves and followed again after an interruption (one rename
per entry; across disks a copy put in place, then the original removed; a file found identical at
its place counts as moved; an entry that fails to move stays where it is, listed in the
record's `left`, and is tried again beside the service as it starts, so a wake isn't held up, at up to three
starts in a row (`MovingIn.move_left`, which rewrites `left` to what still stays)); done, it becomes `/data/moved-in.json` (group `cc-shared`, 0640, so the
terminal reads it, again whenever it changes) and later lists change nothing; only tasks with a
folder moved are recorded. The answer names the list's tasks whose folders moved (`tasks`, by
id, so the engine knows which tasks' `work/` moved) and carries the skill packages under `skills/`, `.atlas/skills/` and
`.agents/skills/` of the moved Project folders. A file carried across disks keeps its permissions
and modified time (`carry.carry_file`); a copy carried into the trash is private (files 0600,
folders 0700: the trash is the service's alone). `Workspaces.files` serves a moved task's `work/`
and `downloads/` from its place in `~/earlier/`.

storage.py admits growth; provisioned bounded file/environment storage has no runtime root
resizing. captures.py checks every visible window before/after each
frame, pauses through protection (a frame it can't take safely gives the task to the user) and
retains playable partials, every recording answer saying who holds its task now (`control`); a request naming its task folder
saves its screenshot, page PDF or recording into `~/downloads/` (`~/downloads/<name>`), one naming
none into its task's old `downloads/`. repository_helper.py transfers
bounded Git objects in the normal sandbox with no provider credentials/external hooks, into a
checkout at `repositories/<id>` in the request's task folder, so every task working there reaches
it (a request naming no task folder: the task's own `work/repositories/<id>`).
Current expansion: docs/specs/2026-10-11-atlas-cloud-capabilities.md.
