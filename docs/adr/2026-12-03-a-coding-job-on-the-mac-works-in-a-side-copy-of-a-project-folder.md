# A coding job on the Mac works in a side copy of a Project folder

Amends `docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md`, whose job worked "never
in the user's own copy of the repository": a job may now work in a Side copy (a git worktree) of
one of the user's Project folders, still in its own Atlas folder, and its box writes the project's
git folder. Ticket:
`.scratch/self-hosted-coding/issues/04-a-coding-job-works-in-a-project-folder.md`; spec:
`.scratch/self-hosted-coding/spec.md`.

Amended on 4 Dec 2026, the developer's call: a Mac job gets the freedom a coding agent has on a
machine of its own. Such an agent runs with no per-command sandbox and no git rules, approved once
at launch, and is safe because its machine never sees the user's secrets. On the Mac the job's box
plays that machine: total freedom inside the project, the user's private things out of reach, one
approval at launch (the Execution setting, as before). So the box writes all of the project's git
folder but what would run code or point git elsewhere outside the box and what isn't the job's
(The box, below), and the app pushes the Work branch with `--force-with-lease`, `.github/`
included, telling the model how many of the user's own unpushed commits went with it (The push).

Amended again on 4 Dec 2026, the developer's call: a Mac job does normal coding work with no "don't
do this" rules, and one guard stays, that nothing a job sets runs a program outside its box later.
Measured in the real app (run 2026-12-04-15-48-17-61229), three things broke under the rules
above. `git config`, `git remote add` and `git branch -m` failed in a side copy, since the box keeps
the project's `config` unwritable. A job that made a branch with `git checkout -b` or renamed its
Work branch lost its push without a word: Atlas pushed only `atlas/<job id>`, so a job told to work
on `feature/csv-export` reached the origin on an empty Work branch, and a renamed one pushed
nothing. And OpenCode refused to read a file in the job's own temporary folder that the shell could
`cat`. Now `git config` writes a settings file of the job's own, Atlas pushes the branch the job
ended on (The push), OpenCode reads and lists outside the repository (the box guards it as it guards
the shell), and the job's brief says these as facts (Consequences).

Amended on 6 Dec 2026, the developer's call: the box no longer writes the project's `packed-refs`,
as a Linux box doesn't (it binds the file read-only). With it writable, a job could drop or
hand-edit a branch the user or another job has checked out whose ref is only packed, with `git
update-ref -d` or by editing the file. Now nothing in a Mac job rewrites `packed-refs`, and its
brief says what that costs in the Linux job's words. `packed-refs.lock` stays
makeable: every ref deletion takes it, the ones that never touch `packed-refs` too. With the lock
unmakeable as well (a folder in its place, git 2.43 on Linux), `git stash pop` and `drop` reported
an error and left `refs/stash` behind, and an interactive rebase reported errors; with
`packed-refs` alone read-only, a stash, a rebase and a merge succeed and only branch and tag
deletion, `pack-refs` and `gc` fail.

Measured on CI's macOS runner the same day (mac-commands run 47644451529, Homebrew's git 2.56.1
and Xcode's 2.50.1): the sandbox refuses every way onto `packed-refs`, renaming the lock or any
copy onto it (`mv`, Perl's `rename`), `ln -f` over it and a hard link to it, so its content never
changed. Deleting a branch or tag git has packed, `update-ref -d` of a packed-only `main` and `git
pack-refs` fail; deleting one only loose succeeds, as these gits rewrite `packed-refs` only when
the ref is in it (Linux's git 2.43 fails those too); `git gc` packs no ref, and Xcode's fails at
it while Homebrew's reports the error and exits 0. A stash popped and dropped and an interactive
rebase succeed. The brief now says deleting a branch or tag can fail and gc packs no refs, true of
both boxes. The same run found a way round the held refs: the sandbox checks a renamed folder's own
path, not those of what it holds, so `mv refs/heads` (or `refs`) aside dropped the user's loose
`main` and another worktree's branch, and moving a folder made elsewhere into its place moved
`main`, packed or loose. The box now also denies writing `refs`, `refs/heads` and each folder from
there down to a held branch, as a Linux box binds each onto itself.

Amended on 7 Dec 2026, two edges left after the Linux box. **A lock a job left** blocked the user's
git: a job that dies mid-write, or a hostile one, can leave `packed-refs.lock` (the user's `git
pack-refs` and deleting a packed branch then fail), a branch's lock in `refs` (committing on it
fails, the user's checked-out `main` too) or a `HEAD.lock`, and likewise a reflog's lock in
`logs/` (a stash drop, a reflog expiry), `shallow.lock`, the commit-graph's lock or
`objects/maintenance.lock`. After each turn, with nothing of the job running, the app removes
each such lock that wasn't there as the turn started (`clearLocksLeft`): `packed-refs.lock`,
`shallow.lock`, any in `refs` and `logs` (the git folder's and each worktree's own), a capitalised
one (`HEAD.lock`, `ORIG_HEAD.lock`) at the git folder's top or in a worktree's own folder,
`objects/info/commit-graph.lock`, `commit-graphs/commit-graph-chain.lock` and
`objects/maintenance.lock`. Age alone can't tell the user's git at work: git holds a ref lock, its
file closed, for as long as a hook of the user's runs (`reference-transaction`, measured 7 Dec
2026: a user's commit whose hook slept 8 s lost `refs/heads/main.lock` to the first sweep and
failed), through a reflog expiry and through `update-ref --stdin`. So the app removes a lock only
while no process but Atlas's has its working folder or an open file in the project's checkout,
its git folder or any of its worktrees' checkouts (`working.ts`: `/proc` on Linux, `lsof` on the
Mac; about 16 ms over 641 processes on Linux), and only once the lock is five seconds old and
stayed unchanged for a second it watched it. While anything works there it removes nothing and
looks again 5 s later, twice as long each time up to 5 minutes, until it can, the job's next turn
ends or Atlas starts again; a terminal left open in the project holds the sweep back as long.
One there before the turn stays whatever its age. A lock the user's git can hold for long can't be
told apart that way (git holds `index.lock` through the editor in `git commit -a`), so the box denies making the
user's checkout's `index.lock`, the git folder's `config.lock` and another worktree's `index.lock`,
none of which the job's git takes, and `shallow` and `shallow.lock`, which only a fetch changing
the project's depth takes (measured with strace on git 2.43: `fetch --depth`, `--deepen`; a plain
fetch in a full or a shallow project takes neither), so a full project never turns shallow under
the user, as on Linux. `HEAD.lock`, the reflogs' locks and the commit-graph's stay makeable, as
gc's reflog expiry, a stash drop and `commit-graph write` take them. A sweep's failure (a lock it
can't remove) is logged and never holds the job's end. The locks there as the turn started are
kept in the job's record (`turn_locks`), which the box can't write, until the sweep ends, so a
turn cut short by Atlas quitting gets the same sweep as Atlas starts again; starting again twice
ends as once. A later turn keeps the start an unswept turn noted, so its end sweeps both. **A
project in git's reftable format** (git 2.45 and later,
`extensions.refStorage = reftable`) keeps every ref in shared tables in `reftable/`, where the
held-branch and `packed-refs` rules protect nothing. Measured with git 2.47.1 in the Linux box:
with `reftable/` read-only the job's own commit fails (`reftable: transaction prepare: I/O error`),
and writable it would let a job rewrite any branch. `coding.start` refuses such a project, on the
Mac and Linux alike (below).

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
  folder is any of those, a starting ref with no commit, a project with no commit yet, and one
  whose git keeps its refs in any format but files ("~/code/site keeps its branches in git's
  reftable format, where Atlas can't keep a coding job from moving the branches the user has
  checked out, so nothing started."), read from the project's config as text before git runs, so
  a git older than 2.45, which reads no reftable project, says the same. The config is read where
  git finds it, following a `.git` that is a link or a `gitdir:` file and a config that is a link,
  as git does (git 2.43 follows both and stops at the unknown extension, measured 7 Dec 2026); a
  project whose config Atlas can't read is refused ("~/code/site keeps git settings Atlas can't
  read, so nothing started."), never taken for plain files, and nothing the config names runs to
  find out. Any other project git can't read is refused with git's reason on one line. git 2.47.1's `git refs migrate` refuses a project with worktrees
  (measured), so one can't turn reftable while a job's side copy is in it; a later git that
  allows it would find the job's next turn unguarded. A linked
  worktree of the user's own is taken: its project's git folder is what git names.
- **The side copy.** The app runs, outside the box, `git worktree add -b atlas/<job id> <job
  folder>/repo <base>` with hooks and the file system monitor off, then reads the copy's own folder
  in the project's git folder (`worktrees/<name>`, which git names) once, before the job ran, and
  keeps it in the job's record. It never reads the side copy's `.git` file again: the job may
  rewrite it. Every job's commits take the user's name and email from its environment
  (`GIT_AUTHOR_*`, `GIT_COMMITTER_*`, read outside the box before the job ran) and its ignore list
  from a file of the app's in the job folder (`core.excludesFile` through `GIT_CONFIG_*`), so the
  app writes neither the user's `.git/config` nor the `info/exclude` the project shares; the same
  settings turn git's own tidying off (`gc.auto`, `maintenance.auto`), which would repack the
  user's whole git folder unasked; a job's own `git gc` fails (6 Dec 2026, above).
- **The box.** After denying all of the checkout and the project's git folder (the last matching
  rule wins), the box allows the whole git folder but the folder itself, so git works there as
  anywhere, then denies three kinds of place (`box.ts`, `projectGitRules`):
  - What would run code or point git elsewhere once git outside the box reads it (the app's reads
    and push, the user's own git, with the user's sign-ins): `config` and `config.worktree` (a
    setting runs a program: a hooks path, a file system monitor, a filter), `hooks/`, `info/` (the
    shared ignore list and attributes), `modules/` (the checkout's submodules' git folders, each
    with settings and hooks of its own), `commondir` (which points git at another git folder),
    `objects/info/alternates` and `http-alternates` (other places to read objects from), and in
    each worktree's folder `gitdir`, `commondir`, `config.worktree` and `locked` (the user's `git
    worktree remove` and `prune` trust the first two to say which folder to delete; a lock would
    keep `prune` from ever clearing the side copy away).
  - The folders above those: the git folder itself, `objects/`, `objects/info/`, `worktrees/` and
    each worktree's folder. A folder made elsewhere and moved into one of those places would carry
    what the rules above refuse, and git's `prune` empties a worktree's folder by following it, so
    one made a link to a folder of the user's would have that folder emptied outside the box.
  - What isn't the job's: the user's checkout's own `HEAD` and `index` (its branch and staged
    work), and every other worktree's `HEAD`, `index` and `modules/` (the user's other checkouts,
    other jobs' side copies). Their logs and `HEAD.lock` stay writable: gc's reflog expiry writes
    them. The `index.lock` of each, and the git folder's `config.lock`, are denied (7 Dec 2026,
    above). And the loose ref of each branch one of them has checked out as the box is made
    (`ProjectGit.held`, read from each worktree's `HEAD`): added 5 Dec 2026, after a Linux job
    briefed to commit on the user's checked-out `main` ran `git update-ref refs/heads/main`, which
    git allows though it refuses a second checkout, and left the user's files a staged reversal of
    its commit. Denying the path also refuses the rename of `main.lock` onto it and making a loose
    ref over a packed-only branch. With it `refs`, `refs/heads` and each folder down to the branch
    (6 Dec 2026, above), so no folder holding its ref is moved aside or replaced. And
    `packed-refs` (6 Dec 2026, above), so neither `update-ref -d` nor a hand edit of it moves or
    drops a packed-only one. The launch words tell the model
    never to brief a job onto such a branch.
  - A link anywhere in the git folder (`file-write-create` of a `SYMLINK`): added 6 Dec 2026,
    after a review on Linux replaced the user's checkout's `logs/HEAD` with a link to `~/.bashrc`,
    which git outside the box appends a line naming a branch to as the user switches to it. After
    every turn, and as Atlas starts again after quitting mid-turn, the app also removes every link,
    pipe or socket under the project's `refs/`, `logs/` and the side copy's own folder, following
    none (`clearLinks`), before any git of its own reads the project. After every turn it then
    removes each ref lock the turn left (`clearLocksLeft`, 7 Dec 2026, above).

  The user's checkout's files stay unwritable: the side copy exists so the user's open work is
  never touched. The box reads the project's git folder.

  Measured with strace on git 2.43 in a linked worktree, with the user's own linked worktree beside
  it: a commit, an amend, a stash (push, apply, pop, drop), a tag (light, annotated, deleted), a
  branch (made, renamed, moved with `-f`, deleted with `-D`, the user's among them), a checkout, a
  rebase onto the user's unpushed branch, an interactive rebase, `reset --hard`, a cherry-pick, a
  merge, a fetch, `update-ref`, notes, `pack-refs --all`, `repack -a -d`, `gc`, `gc --prune=now
  --aggressive`, `prune`, `reflog expire --all` and `commit-graph write`. In the git folder they
  write refs of every kind, their locks and logs, `packed-refs`, loose objects and packs,
  `objects/info/packs` and `commit-graph`, `gc.pid`, the side copy's own folder, and, by gc's
  reflog expiry, every worktree's `logs/HEAD` and `HEAD.lock`. Four writes land where the box
  refuses: `info/refs` (update-server-info, in repack and gc: git says it couldn't and goes on),
  `config` in `git branch -D` (git warns; the branch is deleted) and `git branch -m` (the branch is
  renamed, then git fails saying the settings weren't updated), and `worktrees/<name>` in `git
  worktree add`. Run again with those places read-only (bubblewrap's read-only binds standing in
  for the box's refusals), every command succeeds but `branch -m` (exit 128) and `worktree add`.
  Two narrower rules first tried failed there: denying all of `objects/info/` failed gc
  (`objects/info/packs`) and `commit-graph write` with exit 128, and denying another worktree's
  whole folder failed gc's reflog expiry with exit 128.
- **Freedom over the spec's narrowing.** The spec let the box write all of `refs/`, `logs/` and
  `packed-refs`; the 3 Dec box wrote only new objects, the job's own ref, its lock and log, and the
  side copy's own folder, so a job couldn't stash, tag or make a second branch. Changed 4 Dec 2026
  (above): a job may move or delete the user's other branches, tags and stashes in the project, and
  rewrite or remove its objects. Since 6 Dec 2026 it deletes no branch or tag (above). That is the trade the developer chose: the box, not git rules, is
  the boundary, and what it keeps out of reach is the user's sign-ins and private files.
- **The push.** The app fetches the branch the job ended on into its bare copy from the project's
  git folder, never through the side copy. The target is `origin` as the user's git names it, read outside the
  box: on GitHub it is pushed and its pull request opened with the user's `gh`; elsewhere it is
  pushed and no pull request opened; with no origin nothing is pushed. Each end says the branch is
  in the project. Atlas still does the push, since the job holds no sign-in (that is what keeps
  the user's secrets out of it).

  Changed again 4 Dec 2026 (the second amendment above), for every Mac job: Atlas pushes the
  branch the job's copy is on as its turn ends, its Work branch unless the job made or renamed
  another (`ended-on.ts`). The name is read as text from the HEAD file in the side copy's own
  folder in the project's git folder (a clone's `.git/HEAD`), never through a link and never
  through the side copy's `.git` file, and taken only when `git check-ref-format --branch`, run
  outside the box with hooks off, accepts it; a copy on no branch pushes the Work branch. The
  branch Atlas pushed last goes with the lease below; any other goes as a plain push, which only
  makes it on the origin or moves it forward, so a branch the user pushed first is built on or
  left as it was, the end saying why. The job's record keeps which branch Atlas last pushed, at
  which commit, and its pull request (`pushed_branch`, `pushed_commit`, `pr_url`). A push of
  another branch opens a pull request of its own, the earlier one staying open on GitHub as it
  was: the smallest behaviour that leaves no pushed branch without one and closes nothing the user
  may be reviewing. The end names the branch pushed (`branch`), which the card, the job's news and
  a delete's words take. The count of the user's unpushed commits is of that branch.

  Changed 4 Dec 2026, for every Mac job, a clone's too: the rules "never forced", "nothing under `.github/`" and
  "nothing when the job rewrote the commit it started from" are gone. The push leases on the commit
  Atlas last pushed the branch at, kept in the job's record (`--force-with-lease=<ref>:<that
  commit>`; a plain push for a branch Atlas didn't push last, since the second amendment), so a rebased or amended branch goes, while a commit
  someone else pushed to it since (a reviewer's, GitHub's Update branch) is never overwritten: that
  push is refused, saying so. Pushing the same commit again is up to date whatever the lease says,
  so a push repeated after Atlas quit before recording it ends the same. The cloud computer's
  server-side push (`atlas/connections/coding_job_github.py`) keeps its rules: hosted Atlas is out
  of this change's scope.
- **Cleared away** (ticket 05, `.scratch/self-hosted-coding/issues/05-the-side-copy-is-cleared-away.md`).
  Deleting a job (`CodingAgent` delete, after the user's yes) sends `coding.remove`: the Mac stops
  a job still working, removes the job's whole folder, a clone's or a new project's too, with a
  removal that never follows a link, and runs `git worktree prune` from the project's git folder
  the record keeps. A Mac that doesn't remove it leaves the job undeleted, so asking again
  finishes it. And as the app starts, then hourly (the app runs for days, and a branch merged
  meanwhile should be free to delete the same day), it clears away the side copy alone of each
  finished job whose branch is done (the branch it ended on since the second amendment, so a
  renamed branch's side copy is neither cleared early nor kept forever, and a follow-up makes a
  cleared side copy again on that branch), keeping the job's record and transcript so its card still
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
- **The whole of `refs/`, `logs/` and `packed-refs` writable (the spec):** above; now the whole
  git folder but the places named.
- **Only the job's own ref, its lock and log writable (3 Dec 2026):** safe for the user's other
  branches, but a job couldn't stash, tag, make a second branch, rebase onto a moved base or gc,
  and its brief had to list those as rules. Restricting git feature by feature is what the
  developer ruled out.
- **Removing exactly the side copy's own folder in the project's git folder instead of `git
  worktree prune`:** git names that folder after the side copy's (`repo`, `repo1`, …), so once
  pruned by the user's git its name can be another job's, which the app would then delete. Prune
  forgets only a worktree whose folder is gone, as the user's own `git worktree prune` would,
  the user's other stale worktrees included.
- **Clearing a side copy as its job ends:** a follow-up often comes next and works on in the same
  side copy, and what a stopped or cut-short job left uncommitted would go before anyone looked.

## Consequences

- **A job can change the project's history.** It can move, delete or rewrite the user's branches,
  tags and stashes, prune or repack objects, and put a wrong object under a name the project
  doesn't have yet, which a later commit of the user's would then point to (changed 4 Dec 2026:
  before, it could add objects and nothing else). None of it leaves the Mac but the branch the job
  ended on, which Atlas pushes, and none of it reaches the user's sign-ins. A user who wants a
  branch safe from a job keeps it pushed. The shared clone above closes this if it matters.
- **A job may end on any branch, and Atlas pushes it** (second amendment), but for two: the
  origin's default branch, as the origin itself names it (`git ls-remote --symref`, with the
  user's sign-in, outside the box, since the job may move its copy's own `origin/HEAD`), and the
  branch its pull request goes into. A job's work reaches those only through a pull request, so a
  job that ends on one has nothing pushed and its end says so; a follow-up can move the work to a
  branch of its own. Any other branch of the user's is pushed when it builds on what the origin
  has; one that doesn't is left as it was, and the end says why. Checked on a branch's first push
  from the job only: a branch Atlas pushed for the job was never one of the two.
- **A job's git settings are its own; the project's stay the user's** (second amendment). Every Mac
  job's git, a clone's and a new project's too, reads and writes a settings file in the job's
  state folder (`GIT_CONFIG_GLOBAL` and `GIT_CONFIG` name it, `box.ts`): `git config` works, and
  a setting that runs a program (a hooks path, a file system monitor, an alias with `!`) runs only
  in the box, since git outside it never reads that file. The settings Atlas gives on git's
  command line (the ignore list, no tidying on its own) still win. `git config` reads only that
  file, so `git config --get remote.origin.url` finds nothing; `git remote -v` names the remotes.
  The project's own `config` stays unwritable: the user's own git reads it, and a setting there
  would run outside the box. So in a side copy `git remote add` and `--set-upstream` fail, `git
  branch -m` renames the branch and then fails saying the settings weren't updated (`git branch -D`
  only warns), and `git checkout -b` makes a branch cleanly. The job's brief says so as facts, with
  no rule against any command. `git worktree add` is refused too, since a new worktree's folder is
  one of the places above; a job clones inside its own folder instead.
- **OpenCode reads and lists outside the repository** (second amendment): its `external_directory`
  question is allowed rather than refused, since nobody answers it and the box already decides
  what the job reads, as for the shell; a `.env` file's read stays refused.
- **The user's own git follows links in the git folder.** A job may make, say, `objects/ab` a link
  to a folder of the user's; the user's `git prune` would then delete files there named as loose
  objects or git's temporary files (`tmp_*`). Only those names, so unlikely to matter.
- **The base's unpushed commits go with the push, and the end says how many.** A side copy started
  from a branch the user never pushed carries those commits to the origin with the Work branch.
  Since 4 Dec 2026 the app counts them before the Work branch's first push, outside the box with
  hooks off, in the project's git folder: `git rev-list --count <where the start meets the branch>
  --not --remotes=origin`. The ref set is the push target's remote-tracking branches, the user's
  git's own word for what the origin has (what `git status` counts "ahead" against); asking the
  origin itself would need its history fetched, and a commit on another remote isn't on this one.
  It can be off: a remote never fetched counts all of history, and the job may have changed those
  refs. Later pushes count none, the first having taken them. The end carries the count
  (`pushed_users_commits`) and the model is told "This also pushed N of the user's own commits that
  weren't on the remote yet". Information only: nothing is held back.
- **A side copy holds its branch until it is cleared away:** git refuses to delete a branch
  checked out in a worktree. A branch the job never pushed and that is squashed or rebased into
  the project, or one whose pull request is still open, keeps its side copy until the user deletes
  the job or the branch (or removes it with `git worktree remove`); a branch merged on GitHub
  is free within the hour while Atlas runs.
- **A follow-up to a job whose side copy was cleared away** makes it again from the Work branch,
  or from where the job first started when the branch is gone.
- **A project in git's reftable format gets no job** (7 Dec 2026, above): the user who wants one
  there converts it back with `git refs migrate --ref-format=files`. The 4 Dec box wrote
  `reftable/` like the rest, which held no branch.
- **A lock the user's own git left before a turn stays**, as does one a job made in the last
  moments of a turn cut short by Atlas quitting; the user removes it as git's message says.
- **A lock a job left stays while anything works in the project** (7 Dec 2026, above): a
  terminal or an editor open in the checkout holds the sweep back, and the user's git on that
  branch meets the lock until it's gone or they remove it as git's message says.
- **A job can't change a project's depth on the Mac or on Linux:** `fetch --depth`, `--deepen`
  and `--unshallow` fail in its box.
- **Proven on a Mac only by CI:** `desktop/tests/main/coding-jobs-box-project.test.ts` holds the box
  to these rules (a commit, an amend, a reset, a stash, tags, branches made and moved, a rebase,
  an interactive rebase, `commit-graph write` and `git config` into the job's own settings
  succeed, deleting a loose branch or tag too; deleting a packed branch or tag, `pack-refs`,
  `update-ref -d` of a checked-out branch, and replacing, renaming the lock onto, linking or
  appending to `packed-refs` fail, and `gc` packs no ref; moving `refs`, `refs/heads` or a folder
  above a checked-out branch aside or another into its place fails; the project's settings, hooks,
  ignore list, a submodule's settings, the copy's `gitdir` and `commondir`, a lock, the user's
  checkout's or another worktree's `index.lock`, the settings' `config.lock`, alternates, the user's
  checkout's `HEAD` and `index`, another worktree's folder and state, moving a branch another
  worktree has checked out, moving the git folder,
  `objects/`, `objects/info/` or `worktrees/`, and the checkout are refused). The strace
  measurement above ran on Linux; what macOS's sandbox does with these rules is what that test
  decides.
