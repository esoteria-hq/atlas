# Working on Atlas

Make changes to Atlas in this repository. Read the [coding standards](CODING_STANDARDS.md)
before editing code. Use “user” for the person Atlas works for and “developer”
for the person building Atlas. Follow the [glossary](GLOSSARY.md) for product terms.

## Find the guide for your change

- For engine code or Python tests, start with the [engine guide](atlas/AGENTS.md).
- For prompts, model calls, chat turns, and run traces, read the [harness guide](atlas/harness/AGENTS.md).
- For tools, approvals, or sign-ins, read the [tools guide](atlas/tools/AGENTS.md).
- For desktop API requests, responses, and events, read the [API guide](atlas/api/AGENTS.md).
- For Electron, the renderer, or the website, read the [desktop guide](desktop/AGENTS.md).
- For a native helper, read the [native contract](desktop/native/contract.md).
- For the browser service and its wire format, read the [service guide](cloud_computer/AGENTS.md).

## Keep the engine and desktop in agreement

Define engine API messages in `atlas/api/contracts/` and regenerate their
desktop types when the contract changes. Give each user intent that changes
state one request key so a retry cannot repeat the action. Keep tools and
approvals on the shared action decision path. Read profile paths from
`atlas.paths`, behavior from the profile configuration, and secrets from its
key file. Use a disposable profile for development and tests.

## Verify the change

Use the [README](README.md) to install the checkout's dependencies. Run the
affected tests and `scripts/check changed` before submitting a pull request.
For a change to what a user sees or what Atlas does, drive the user action with
[verify-atlas](.claude/skills/verify-atlas/SKILL.md). Record the run ID and the
observed result for each case. Include before and after pictures for a visible
change. If a case needs a Mac, live credentials, or another unavailable
resource, identify that case and what it needs in the pull request.

When bringing in third-party material, keep its license and attribution with
the files and update [third-party notices](THIRD_PARTY_NOTICES.md).
