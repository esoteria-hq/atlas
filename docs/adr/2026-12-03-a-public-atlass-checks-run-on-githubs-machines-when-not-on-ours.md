# A public Atlas's checks run on GitHub's machines when not on ours

Status: accepted (2026-12-03). Amends "Down means Blacksmith" in
`2026-11-28-a-run-waits-for-our-own-ci-machine.md` and the required checks in
`2026-11-21-main-takes-changes-only-through-a-merge-queue.md`.

Atlas is becoming a public repository that anyone can fork and send pull requests to. Its checks
ran on our own CI machine while it was up and on Blacksmith otherwise, and every pull request's
title had to name an issue in Esoteria's Linear. A stranger's pull request runs code we haven't
read, and it has no Linear issue to name.

## Decision

- **Down means GitHub's machines.** Every Linux job that fell back to a Blacksmith runner falls
  back to GitHub's `ubuntu-24.04`, which costs nothing for a public repository and needs no outside
  service installed on it. The routing to our own machine is unchanged.
- **A fork never reaches our machine.** The routing step reads which repository a pull request
  came from (`HEAD_REPOSITORY`) and routes nothing for a fork, so its checks run on GitHub's
  machines. A fork gets no secrets, which already failed the routing; the rule is now explicit and
  tested, so a later workflow change can't send one to the machine. Once public, the repository
  also requires approval before an outside contributor's checks run at all (GitHub offers that
  setting only on a public repository).
- **No Linear issue in the title.** The `linear-issue` check goes; the merge queue requires
  `check` and `evidence`.

## Consequences

- GitHub's machines have fewer cores than the Blacksmith runners each job was sized for: a run
  on them took two to four times each job's budget (`.github/ci-budgets.json`). The budgets keep
  our own machine fast, so `check` holds a run to them only when it ran there.
- A queued change from a fork does run on our machine: the merge queue builds it only after one
  of us chose to merge it.
- While the repository is private, GitHub bills its machines by the minute, and on 2026-12-04 the
  organisation's included minutes ran out and GitHub refused every job sent there, the merge
  queue's first one included. So the small jobs (ci.yml's `changes`, the `evidence` check, the
  cloud computer's `where`, the upload mover and the kept test times) run on our own machine too
  while `OWN_RUNNERS` is on, never for a fork's pull request; main's caches, which only GitHub's
  machines read, aren't refreshed meanwhile. `OWN_RUNNERS` off sends them all back to GitHub's.
- A merge candidate runs the cloud computer's suite and the Mac commands check only when its change,
  against the queue's base, reaches their files (`scripts/ci_changes.py`, `SUITES`, held equal to
  the paths their own workflows run on for a pull request), or when that change can't be read.
  Both run on GitHub's machines, the conformance for about 15 minutes, so requiring them of every
  candidate made each merge take 12 to 16 minutes instead of about 6 and spent GitHub's paid
  minutes on changes that couldn't reach them.
