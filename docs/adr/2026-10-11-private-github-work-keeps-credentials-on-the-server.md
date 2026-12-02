# Private GitHub work keeps credentials on the Server

Add a GitHub Connection for selected existing repositories and server-mediated checkout, task-branch push and pull-request operations when requested, keeping reusable Connection credentials off the cloud computer. This introduces a new provider rather than passing an existing account token to arbitrary terminal scripts, preserving credential ownership while enabling private coding tasks. Repository administration, deletion and deployment stay outside this increment; Project single-writer ownership and the rep's requested scope still apply.

Use a GitHub App with expiring OAuth user tokens and selected installation repositories. Digest-verified Git objects travel through the Server instead of placing authenticated remotes in the sandbox; this bounds repository size and leaves gitlinks unfetched while protecting reusable credentials. Serialized durable branch/PR receipts preserve unknown effects through concurrent recovery.
