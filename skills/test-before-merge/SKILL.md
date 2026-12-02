---
name: test-before-merge
description: "When the user wants a code change checked before it merges (\"test this PR\", \"does the fix actually work\", \"QA it before we merge\"), read this first: run or add tests through the coding job, walk the change in the cloud computer's browser, and put the evidence with the pull request. A pass or fail on the live site after a merge is enterprise-ac-fail-gate's."
---

# Test before merge

## Non-negotiables

- Have the coding job run any existing tests or create ones to verify that the code change works as expected (CodingAgent reply to the job that made the change).
- Q/A the code change in the cloud computer's browser, with a Screenshot of each step and a RecordScreen clip (the `evidence-media` skill). Produce artifacts that verify the end-user experience directly.
- Include evidence that the code change works as expected in the pull request. Test output and the steps walked go in the job's report, which is its pull request's body; screenshots and recordings go to the user with the result.

Atlas can't do this step yet: short-lived public links.
