# Atlas merges a pull request when its checks pass

Status: accepted (2026-11-07), amended 2026-11-11 (commit statuses and a pull request with no
checks, `.scratch/coding-agents/issues/19-server-side-safety.md`). Takes `merge_pull_request` off
GitHub's never list (`.scratch/github-mcp/spec.md`) for the coding agents feature
(`.scratch/coding-agents/spec.md`, Merging).

Atlas merges a pull request through GitHub's own MCP server (`merge_pull_request`), and only when
two things hold. First, the engine reads, from GitHub's REST API, that the pull request is open,
that GitHub says it merges cleanly (`mergeable` is true), and that every check on its head has
passed: each check run (success, neutral or skipped) and each commit status (success). A failing or
unfinished check, a conflict, or a pull request GitHub hasn't worked out yet is refused in words,
with nothing sent. So is a pull request with no checks at all, no check run and no commit status,
unless the user's own words for that work (their request, corrections and answers) named that pull
request (#9, PR 9, pull request 9 or its address) and said to merge it anyway ("merge it anyway",
"without checks"): passing nothing would otherwise read as passing everything. The engine reads this before
the card is made and again just before the merge is sent, so a check that fails while the card
waits still holds the merge back. Second, someone asked for it. A merge is an ordinary change that
Auto Review checks, as every app change on Auto-review is. So a merge the user asked for in that
request goes without a card, and any other waits on its approval card. In work nobody asked for (a
Round, a Wake-up, Atlas's own follow-up, a routine run whose instruction doesn't say to merge) the
merge is refused in code before Auto Review sees it. Updating a pull request's branch stays never.

Why: the user wants Atlas to see coding work through to a merge, but a merge puts the change into the
base branch, where it ships, and it can't be quietly undone. Checks and mergeability are facts
GitHub holds, so code reads them, not the model. Whether the user asked is the request's and Auto
Review's job, as it is for every other change. The refusal for work nobody asked for is fixed in
code because Auto Review only turns a block into a card, and a card isn't enough here: a routine
must not ship code on its own. It reuses Canva's rule for apps reached only when asked
(`app_connections.asked_for`), so a routine the user saved counts only when its instruction says to
merge.

## Considered options

- **An exact card for every merge, like a pull request or a comment.** Rejected: the user who
  says "merge it" would still have to click, and the spec asks for no card then.
- **Read the checks through GitHub's MCP (`pull_request_read`).** Rejected for the engine's own
  check: the REST endpoints for the pull request and its head's check runs are documented and
  stable, and the connection already reads REST for the CI check on file changes.
- **Check runs alone.** The first version, rejected on 2026-11-11: a Repository whose CI reports
  through commit statuses (CircleCI, Jenkins, Buildkite and other older integrations) had nothing
  read, and a pull request with no check runs passed, its failing statuses unseen.
- **Refuse a pull request with no checks every time.** Rejected: a Repository with no CI could
  never be merged through Atlas. The user saying so for that pull request is the exception, read
  from their own words in code, never from the model's.
- **Let the model say the user said "anyway".** Rejected: the model's arguments come from what it
  read, which a pull request's own text could steer.

## Consequences

The engine reads the checks twice for a merge that goes at once, and once more on an Approve. The
head can still move between the last read and the merge, since GitHub's MCP merge takes no head
sha. A merge in work Atlas finishes for the user (a check continuing a task they asked for) is
still Auto Reviewed as work nobody asked for in words, so it may come as a card.
