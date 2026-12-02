# A PR's pictures live under hidden refs in this repo

A PR that changes a screen shows it before and after (`CODING_STANDARDS.md`, Definition of done,
item 2), so its pictures must reach GitHub, and only the team may see them. `verify-atlas publish`
puts them in this repo: each publish is one commit with no parent holding the files at
`<run id>/<path>`, kept by a ref of its own, `refs/evidence/<run id>-<random>`, made through
GitHub's Git Data API. The PR links each file at `https://github.com/<repo>/raw/<commit>/<path>`,
which GitHub serves only to people who can read the repo. A cloud session, refused that API,
uploads the same commit through a transient branch that CI moves here
(`docs/adr/2026-11-19-a-cloud-session-uploads-pr-pictures-through-a-transient-branch.md`).

A ref outside `refs/heads/` is never fetched by a plain `git fetch` or clone, whose refspec takes
only branches, so years of screenshots and recordings never reach a developer's checkout or CI's.
One ref per publish means agents publishing side by side never race to move a shared branch, and
no publish touches a branch the push hook or branch protection guard. The commit's id in the link
pins exactly what the PR showed, whatever is published later.

A ref is deleted with `gh api --method DELETE repos/<repo>/git/refs/evidence/<name>`; once GitHub
collects what it held, its pictures stop showing in the PRs that linked them.

## Considered Options

- One `pr-evidence` branch, each publish a commit on top: rejected, because every `git fetch`
  would download all of it, and two agents publishing at once race to move it.
- Files dragged into a PR on GitHub's page (`user-attachments`), which also plays videos: rejected,
  because GitHub offers no API for that upload, and agents publish with nobody at the page.
- A separate evidence repo, or a bucket: rejected, because it needs its own access, and the team
  already has this repo's.
