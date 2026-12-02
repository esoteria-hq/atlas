# What changed from the captured text

The text is the 'enterprise AC fail-gate' skill of Grok Bot's marketplace template qa-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "--- name: enterprise AC fail-gate description: >- Use when a QA bot must turn a binding PRD cut into a canonical AC pack, run it on a live deploy with BLOCK vs WARN severity, emit a swarmable PASS|FAIL|BLOCKED report (SHA gate + YAML footer), and hard-fail ship blockers for staff/senior IC ship loops. Also use when Eng claims done and QA must judge the same AC map. ---" — The captured text carried its own frontmatter; the package's SKILL.md has Atlas's.

## Replaced

- "Complements Eng cloud-agent supervisors; this seat owns **pass/fail on the live surface**, not coding. Works as a **standalone bot** — PM / Eng / Chief are roles the owner names in getting-started, not a fixed org." → "Complements whoever supervises the coding jobs; this seat owns **pass/fail on the live surface**, not coding. PM / Eng / Chief are roles the user names (people, or Atlas's own coding jobs for Eng), not a fixed org." — Atlas has no teammate bots and the template's getting-started isn't imported (.scratch/template-skills/spec.md); Eng may be Atlas's own coding jobs.
- "Path comes from the owner (often `/workspace/<product>/qa/CANONICAL-AC-PACK.md`)." → "Path comes from the owner: a file in the Project selected for this work (often `qa/CANONICAL-AC-PACK.md`). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — The template's bot kept its files in its own workspace, shared by every run; files that last across Atlas's runs live in a Project (.scratch/template-skills/spec.md, Unit of import).
- "(often `/workspace/<product>/qa/fixtures.json`;" → "(often `qa/fixtures.json` in that Project;" — The fixtures live beside the pack in the Project.
- "- Writing product code or opening cloud agents." → "- Writing product code or opening coding jobs." — Atlas's coding hand-off is a coding job.
- "## Marketplace / template note Fixtures, deploy URL, teammate bot names, and credentials are importer setup — not baked into this template. Keep severity rules and handoff shape." → "## Setup Fixtures, deploy URL, who holds the PM, Eng and Chief roles, and where credentials live are the user's to give: ask for what's missing, one question at a time, and keep the answers in memory (UpdateMemory) and the pack and fixtures in the Project. Keep severity rules and handoff shape." — Atlas has no template importer or teammate bots; it asks the user, as the template's getting-started (left out) did.

## Added

- "Run it in the cloud computer's browser, signing in with a Vault login (the `sign-in` skill), never a password sent in a message." — Where Atlas runs the pack and how it signs in: credentials stay private (AGENTS.md).
- "To a person it goes as a message through its review card (DraftExternalMessage); a fix goes to a coding job only when the user asked for one." — How Atlas hands a FAIL off: a send is on its card, and code changes only on the user's request.

## Frontmatter

- `name` is enterprise-ac-fail-gate, Atlas's name for the template's 'enterprise AC fail-gate', in kebab-case.
- `description` was rewritten: the template's addressed a QA bot; Atlas's says when to load it in the user's words and which sibling is for what (skills/README.md).

## Merged: qa-bot's `Post-merge AC fail-gate`

The template's routine (it fired on GitHub pr-merged) is taken as the section "After each merge": its seven steps, saved as Atlas's github routine on the watched Repository, with the password step through the Vault and the SHA placeholder fixed. The importer's setup asks and the routine's own trigger lines were dropped.

## Added

- "### After each merge Save it as a github routine on the watched product repo (UpdateRoutine action create with a github trigger: that Repository, events ["pr-merged"]; the `writing-routines` skill). Each run: 1. If there is no binding PM cut: STATUS BLOCKED, and ask the owner for a binding cut. Do not invent ACs. 2. Confirm the live PM cut still matches the canonical AC pack. If the cut is ambiguous, ask the PM role; do not invent ACs. 3. Verify Production (or Eng-named Preview) SHA via the deploy host. Mark SHA UNVERIFIED if you cannot confirm. 4. The login comes from the Vault; when it isn't there or isn't freshly confirmed, ask the named password owner to save it there. Never invent credentials. 5. Run the BLOCK suite from the owner's canonical pack path using their fixtures path. Exercise logged-out / public share. 6. Write run-YYYY-MM-DD-<slug>.md with report header + YAML footer. STATUS must be exactly PASS | FAIL | BLOCKED. 7. On FAIL: hand off to the Eng role + Chief role with STATUS FAIL, SHA, AC id, repro, evidence. On PASS after a prior FAIL: one line with share sample. On unchanged PASS: stay quiet, and do not message the owner. Never soft-pass BLOCK. Never heal or skip expected results. Do not write product code or open coding jobs." — The template's post-merge routine as the steps of Atlas's github routine (.scratch/coding-agents/issues/12-github-routines-and-babysit-this-pull-request.md), its password step through the Vault (credentials stay private) and its "{slack_user}" SHA placeholder read as UNVERIFIED, the skill's own word.

## Not taken

- "A PR just merged in the watched product repo (importer-configured)." — The run is given the merge that started it; the repo is the routine's trigger.
- "Mark SHA {slack_user} if you cannot confirm." — A template placeholder in the wrong place; the step is taken with UNVERIFIED, the skill's word for it.
- "Ask the named password owner for credentials if not freshly confirmed." — Atlas never takes a password in a message; the step is taken through the Vault.
- "Fires on: - GitHub pr-merged Ask the importing user for: - GitHub repository - Slack user" — The trigger is the github routine the section saves; the setup asks the user.
