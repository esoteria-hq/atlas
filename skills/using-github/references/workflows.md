# GitHub task procedures

## Inspect selected repositories

Use ListGitHubRepositories and supported reads to identify the permitted repository, branch and
relevant issue/PR/CI evidence. Keep repository access selection distinct from the user merely
naming a URL.

## Work on code

Hand any change to a Repository's files to a coding job (CodingAgent launch; the code-changes
skill). It works on its own Work branch, and its pull request opens when it is done. GitHub's
tools write no files; `create_branch` makes only a branch for a job to start from.

Check a Repository out (CloneGitHubRepository) or push that checkout (PublishGitHubBranch) only
when the user explicitly asked for that. Then verify the actual diff and tests before
PublishGitHubBranch, and preserve checkout, commit and PR identities.

## Handle remote effects

Discover additional supported operations with SearchAppActions app=github and retain their exact
effect/review path. Reconcile unknown publication through CheckGitHubWrite; do not publish a
second branch or PR to recover a lost result.
