# A cloud session uploads PR pictures through a transient branch

Status: accepted. Amends
`docs/adr/2026-11-18-pr-pictures-live-under-hidden-refs-in-this-repo.md`.

A Claude Code cloud session can't publish a PR's pictures the way that ADR says: its GitHub proxy
refuses GraphQL (`gh repo view`), refuses writes to the Git Data API, and refuses a `git push` to
`refs/evidence/`. It allows one thing: a `git push` of a new branch. So `verify-atlas publish`,
when GitHub's API is refused or with `--upload`, builds the same commit with git alone (no
parent, the files at `<run id>/<path>`, in an index of its own so the user's index and files stay
as they were), pushes it to `evidence-upload/<run id>-<random>`, and prints the same lines, the
repo named from `git remote get-url origin`. CI then moves the commit to
`refs/evidence/<the same name>` and deletes the branch (`scripts/move_evidence_uploads.py`). The
commit doesn't change, so every link to it shows the same pictures before and after the move.

The branch is transient because a branch is what the first ADR kept pictures off: every plain
`git fetch` downloads it. It lives until the next move: at once when a PR's description that
links it is checked (`pr-evidence.yml`, `move-uploads`), or within 15 minutes on
`evidence-uploads.yml`'s schedule. That workflow runs on a schedule and on demand, not on the
push: a push runs the workflows in the pushed commit, and an upload holds pictures alone. A run
on a schedule or a dispatch uses main's.

The mover moves only what `publish` makes: a commit with no parent, holding only plain picture
and video files (publish's kinds) under a run id, each within publish's 50 MB, on a branch named
`<run id>-<6 hex>`. Anything else on an `evidence-upload/` branch stays as it is, with a warning
in the job's log, since the mover has write access and pushes from any session reach it.

## Considered Options

- The session commits its pictures onto its PR branch: rejected, because they would merge into
  `main`'s history and every clone would carry them.
- A workflow that force-pushes the PR branch to drop the pictures again: rejected, because it
  rewrites a branch another agent may be pushing to.
- Remote Control on the user's Mac, publishing with its `gh` sign-in: rejected, because not every
  account has it (this one has no Claude desktop app).
