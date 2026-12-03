# A coding job on the Mac works in a side copy of a Project folder

Amends `docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md`, whose job worked "never
in the user's own copy of the repository": a job may now work in a Side copy (a git worktree) of
one of the user's Project folders, still in its own Atlas folder, and its box writes the narrow part
of the project's git folder a commit needs. Ticket:
`.scratch/self-hosted-coding/issues/04-a-coding-job-works-in-a-project-folder.md`; spec:
`.scratch/self-hosted-coding/spec.md`.

A Self-hosted Atlas can't connect GitHub, so a Mac job could only start a new project. The user's
code is already on their Mac, with branches never pushed and their local setup. A clone would miss
all of that; the user's checkout would collide with their open files and uncommitted work. A
worktree shares the project's history and lands the Work branch in the project itself, while the
user's checkout stays as it was.

## Decision

- **Where a job works.** `CodingAgent` launch takes `folder`, a Project folder's path as `projects`
  gives it, exclusive with `repo` and `new_repo`, on the Mac only. On the Mac a picked Repository is
  still cloned as before; a `repo` the user never picked is the one Project folder whose `origin`
  names it (asked of the Mac before the card, so the card's Folder line names it); none is refused
  as not on the Mac, several are asked about. `starting_ref` is where the side copy starts (else the
  project's current commit) and the branch its pull request goes into.
- **Checked before anything is made.** `coding.start` refuses a folder outside the home folder,
  off-limits, Atlas's own or holding Atlas's coding jobs, one with no `.git`, a project whose git
  folder is any of those, a starting ref with no commit, and a project with no commit yet. A linked
  worktree of the user's own is taken: its project's git folder is what git names.
- **The side copy.** The app runs, outside the box, `git worktree add -b atlas/<job id> <job
  folder>/repo <base>` with hooks and the file system monitor off, then reads the copy's own folder
  in the project's git folder (`worktrees/<name>`, which git names) once, before the job ran, and
  keeps it in the job's record. It never reads the side copy's `.git` file again: the job may
  rewrite it. Every job's commits take the user's name and email from its environment
  (`GIT_AUTHOR_*`, `GIT_COMMITTER_*`, read outside the box before the job ran) and its ignore list
  from a file of the app's in the job folder (`core.excludesFile` through `GIT_CONFIG_*`), so the
  app writes neither the user's `.git/config` nor the `info/exclude` the project shares; the same
  settings turn git's own tidying off (`gc.auto`, `maintenance.auto`), which would write parts the
  box refuses.
- **The box.** Measured with strace on git 2.43 (a commit, an amend, a soft reset, a status, a
  stash, a branch and a tag in a linked worktree), a commit writes, in the project's git folder,
  `objects/xx/tmp_obj_*` (then a link to the object's name), `objects/maintenance.lock`,
  `refs/heads/atlas/<id>.lock` renamed onto the ref, `logs/refs/heads/atlas/<id>`, and in the copy's
  own folder `index`, `HEAD`, `logs/HEAD`, `ORIG_HEAD`, `COMMIT_EDITMSG` and their locks; it
  freshens the time of objects it would have written. A stash, a branch and a tag write the shared
  `refs/stash`, `refs/heads/<other>`, `refs/tags/` and take `packed-refs.lock`. So after denying all
  of the checkout and the git folder (the last matching rule wins), the box allows: new objects (any
  write to `tmp_*` and `*.lock` files, otherwise only making a file or folder and setting its time),
  the job's own ref, its lock and its log (and making their folders), and the copy's own folder
  but for `gitdir`, `commondir` and `config.worktree`; then denies `objects/info/`. It reads the
  project's git folder. `config`, `hooks/` and `info/` stay unwritable because git outside the box
  (the app's reads, the push, the user's own git) reads them: a setting or hook planted there would
  run outside the box with the user's sign-ins. The copy's `gitdir` and `commondir` stay unwritable
  because the user's `git worktree remove` and `prune` trust them to say which folder to delete.
- **Narrower than the spec.** The spec let the box write all of `refs/`, `logs/` and
  `packed-refs`. That would let a job move or delete the user's other branches, tags and stashes;
  a commit needs only its own ref and log, so the box writes only those. A job can't stash, tag or
  make a second branch; its brief says so.
- **The push.** The app fetches the Work branch into its bare copy from the project's git folder,
  never through the side copy, with today's rules unchanged (only the job's own branch, never
  forced, not when it rewrote its start, nothing under `.github/`). The target is `origin` as the
  user's git names it, read outside the box: on GitHub it is pushed and its pull request opened with
  the user's `gh`; elsewhere it is pushed and no pull request opened; with no origin nothing is
  pushed. Each end says the branch is in the project.
- **Cleared away** (ticket 05, `.scratch/self-hosted-coding/issues/05-the-side-copy-is-cleared-away.md`).
  Deleting a job (`CodingAgent` delete, after the user's yes) sends `coding.remove`: the Mac stops
  a job still working, removes the job's whole folder, a clone's or a new project's too, with a
  removal that never follows a link, and runs `git worktree prune` from the project's git folder
  the record keeps. A Mac that doesn't remove it leaves the job undeleted, so asking again
  finishes it. And as the app starts, then hourly (the app runs for days, and a branch merged
  meanwhile should be free to delete the same day), it clears away the side copy alone of each
  finished job whose Work branch is done, keeping the job's record and transcript so its card still
  reads: the project or the branch is gone; the branch is merged into the branch the job targets
  or the project's default (the origin's, else the checkout's); its pull request was merged or
  closed (`gh pr view` with the user's sign-in, since a squash or rebase merge leaves the branch
  unmerged); or the origin no longer has the branch the job pushed (`git ls-remote`). A job that
  committed nothing has nothing to merge, so its side copy goes too. What a job left uncommitted
  goes with it: the job's, not the user's, whose own checkout is never touched, and never pushed.
  A working job's side copy never goes, nor one whose branch is unmerged and still there. Atlas
  never deletes a Work branch. Every git command here reads the project's git folder, never the
  side copy's `.git` file; one that fails is logged and tried again next time.

## Considered options

- **A clone into the job's folder, as for a picked Repository:** misses unpushed branches and local
  setup, and needs the network and a sign-in for a project already on the Mac.
- **The job in the user's own checkout:** collides with open files and uncommitted work.
- **A clone sharing the project's objects (`--shared`), its branch fetched into the project at the
  end:** the box would write nothing of the project, and git would check every object as it fetched.
  But the branch would reach the project only at the end, the copy would read none of the project's
  own settings (its Git LFS and hooks), and the spec chose a worktree. Kept as the way to close the
  risk below.
- **The whole of `refs/`, `logs/` and `packed-refs` writable (the spec):** above.
- **Removing exactly the side copy's own folder in the project's git folder instead of `git
  worktree prune`:** git names that folder after the side copy's (`repo`, `repo1`, …), so once
  pruned by the user's git its name can be another job's, which the app would then delete. Prune
  forgets only a worktree whose folder is gone, as the user's own `git worktree prune` would,
  the user's other stale worktrees included.
- **Clearing a side copy as its job ends:** a follow-up often comes next and works on in the same
  side copy, and what a stopped or cut-short job left uncommitted would go before anyone looked.

## Consequences

- **A job can add objects that aren't what their names say.** The box can't check an object's
  content: a job could put a wrong object under the name of content the project doesn't have yet,
  which a later commit of the user's would then point to. It can't change, remove or replace an
  object the project has. The shared clone above closes this if it matters.
- **The base's unpushed commits go with the push.** A side copy started from a branch the user
  never pushed carries those commits to the origin with the Work branch.
- **A side copy holds its branch until it is cleared away:** git refuses to delete a branch
  checked out in a worktree. A branch the job never pushed and that is squashed or rebased into
  the project, or one whose pull request is still open, keeps its side copy until the user deletes
  the job or the branch (or removes it with `git worktree remove`); a branch merged on GitHub
  is free within the hour while Atlas runs. A job that locks its own side copy in git
  (`worktrees/<name>/locked`, which its box may write) keeps it from `prune` until the user
  unlocks it.
- **A follow-up to a job whose side copy was cleared away** makes it again from the Work branch,
  or from where the job first started when the branch is gone.
- **Refs kept in git's newer reftable format** aren't files, so the box's rules don't cover them and
  a commit there fails in the box. No project like it is refused yet.
- **Proven on a Mac only by CI:** `desktop/tests/main/coding-jobs-box-project.test.ts` holds the box
  to these rules (a commit, an amend and a reset succeed; the settings, hooks, ignore list, the
  copy's `gitdir`, other refs, stashes, tags, `packed-refs`, a project's object and the checkout
  are refused). Whether macOS treats a rename onto an object's name, or a hard link to the project's
  `config`, as the rules intend is what that test decides.
