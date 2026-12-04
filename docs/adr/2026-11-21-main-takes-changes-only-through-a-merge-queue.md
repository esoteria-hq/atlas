# Main takes changes only through a merge queue

Status: accepted (2026-11-21).

A PR's checks ran against main as it stood when the PR last ran, so two PRs that each passed could
break main together, and nothing stopped a direct push to main: GitHub's free plan has no branch
protection, required checks or merge queue on a private repo. The org moved to GitHub Enterprise
Cloud (a trial from 2026-11-21), and main now takes a change only through a merge queue: a ruleset
on main requires a pull request and the queue, blocks force pushes and deletion, and lets nobody
bypass it, admins included. The queue merges a PR (with a merge commit, as before) only when CI's
`check`, `evidence` and `linear-issue` pass on that PR combined with the latest main and the PRs
ahead of it. No approval from a person is required, so the factory and agents still merge their
own green PRs.

Every required check runs for a queued change (`merge_group`): CI runs its whole suite there
(`scripts/ci_changes.py` runs every job for anything but a pull request), and `evidence` and
`linear-issue` read the queued PR's description and title from GitHub, since the queue's event
carries no PR. A required check that never reports holds its PR in the queue for good.

The queue is what lets a PR's own checks narrow to what its change can reach (Linear ESO-292): a
change a narrowed PR check missed still meets the whole suite before it reaches main.

## Build concurrency on the shared runner

On 3 Dec 2026, the repository ruleset reduced merge-queue build concurrency from five to one.
A full suite can occupy all eight esoteria-ci slots. Dispatching several full suites together
puts extra work ahead of ordinary PR checks. One build at a time limits that backlog and can
take longer to clear a burst of queued merges.

The current ruleset requires `check` and `evidence` on every queue entry. The full suite still
runs on each merge candidate. The setting is **Build concurrency** in GitHub's merge-queue rule.

## Considered Options

- GitHub Team ($4 a user a month): protects main and requires checks, but has no merge queue on
  a private repo, so every PR would keep running the whole suite to protect main.
- A merge queue run by another service (Mergify, Trunk, Aviator): one more account and its own
  bill, still needing GitHub's branch protection underneath.
- Keep checking main after each merge: what this replaces; main breaks first and is fixed after.
