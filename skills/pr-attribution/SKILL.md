---
name: pr-attribution
description: "When a coding job's commits or pull request should credit someone (\"Dana asked for this, credit her\", co-author trailers, \"Requested by\" in the PR, linking the issue it closes), read this before launching: how its commits and pull request are attributed and what the brief must say. Handing the work off is the code-changes skill's."
---

Use whenever a coding job you launched opens or pushes to a PR on the user's behalf.

- A coding job's commits carry the user's GitHub name and no-reply address. When the work was asked for by someone else (a teammate's request the user passes on), every commit carries a trailer on its own line at the end of the message: Co-authored-by: <Human Name> <human-commit-email>. Use the name and email saved in memory (the `engineering-loop-setup` skill). If you do not have them, ask once; never invent or guess an email.
- Put the requesting human in the PR description (Requested by ...) and link the task or issue it resolves, following the repo's PR template if it has one. The job's pull request body is its report, so say this in its brief.
- Open as a draft (CodingAgent launch with draft: true) unless the user's norms say otherwise; mark ready only when the ready-to-merge rule is met.
- Tell launched coding jobs these rules in their brief so their commits are attributed the same way.
- Do not add co-author trailers for people who did not ask for or contribute to the change.
