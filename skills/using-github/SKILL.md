---
name: using-github
description: "When the user wants something done on GitHub in the Repositories they picked (review or comment on a pull request, file or edit an issue, merge, mark a pull request ready), read this before you call GitHub's operations: it holds their rules and the review and merge steps. Changing code is the code-changes skill's; a quick read is the source-control skill's."
---

# Using GitHub

Load using-connected-apps for account selection, permission, pagination and outcome rules.
Atlas reaches GitHub through Native GitHub REST work plus selected hosted MCP operations. The existing connection supplies authentication;
do not install another client or collect credentials to follow a source skill.

## Supported work

Use ListGitHubRepositories for selected repository access. Any change to a Repository's files, however small, goes to a coding job (CodingAgent; the code-changes skill), which pushes its own Work branch and opens its own pull request; a quick look without a checkout follows the source-control skill. Discover additional issue, PR and CI actions with SearchAppActions app=github. Preserve repository and branch identity. CloneGitHubRepository and PublishGitHubBranch are for the user's explicit ask to check a Repository out or push that checkout, and CheckGitHubWrite settles a push they left unconfirmed; never bypass repository selection or unknown publish outcomes.

The cloud computer's `gh` may also be signed in as the user (the terminal tool says how to sign it
in). That login is for reads and for GitHub work the user asked for directly, never a push, a
commit or a pull request, which are a coding job's. These tools stay first for GitHub writes, and
`gh` never gets around an action they refused, such as a pull request PublishGitHubBranch held or
a repository the user didn't select.

Read references/workflows.md for the task procedure. Read references/reviews.md before
reviewing a pull request, marking one ready or a draft, or checking one before a merge. Discover the exact operation schema before
calling it and select the requested account. Describe missing capabilities honestly; guidance
cannot add a tool, grant or plan feature. Only tools offered in this run may execute.

## Results and repair

Keep native IDs, source/account identity, timestamps and any next-page or job handles. Separate
complete, partial and empty results. Read back a changed target or retain an authoritative
receipt before claiming completion. An uncertain write requires reconciliation before retry.

Use the returned distinction between reconnect, missing permissions, unavailable feature,
rate limit and temporary failure. Reconnecting does not repair a missing vendor app scope or
resource share by itself. Existing review, Compose and routine-source rules remain authoritative.
