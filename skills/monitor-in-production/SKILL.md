---
name: monitor-in-production
description: "When the user wants a shipped feature or production watched (\"keep an eye on the new checkout in prod\", \"watch for errors after this deploy\", \"tell me if CI on main breaks\"), read this first: watch for issues with routines, triage what turns up, hand fixes to coding jobs and revert first when it's serious. A one-off pass or fail check after a merge is enterprise-ac-fail-gate's."
---

# Monitor in production

## Non-negotiables

- Use subscriptions (a github routine on ci-failed for the default branch; the `writing-routines` skill), monitors, logs, alerts, and any other tools available to watch for issues in production.

Atlas can't do this step yet: Sentry and PagerDuty event triggers.
- Ask the user for additional context or sources if the available ones are not sufficient or ambiguous.
- As issues are identified, triage them (the `triage-and-reproduce` skill) and delegate work to fix them to coding jobs.
- Serious production issues should be treated as high priority. Prefer to roll back or revert rather than fixing forward: a revert is a coding job's pull request, merged on the user's word.
- Defer to the user for guidance on how to manage their production system. Take unambiguous actions, and ask for user confirmation before taking risks.
