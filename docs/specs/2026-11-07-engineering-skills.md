# 15: Grok Bot's engineering and product bot skills

**What to build:** Atlas does what Grok Bot's Engineering and Product bots do. Their template skills
now marked "leave" come in under the skill import rules, with Cursor replaced by the coding job:
Engineer Bot's playbook; Engineering Lead's onboard, decompose, chase, digest and pr-attribution;
the SWE bot's router, triage, code, babysit, test and monitor; QA bot's post-merge fail gate; Proto
Bot's build and codebase; figma bro's design-to-code handoff and motion notes; PM bot's PRD cut;
and the Nightly Audit Engineer's routine as a skill.

**Blocked by:** 07, 12, 13

**Status:** implemented-local-checks-passed

- [x] Each flipped from "leave" to "import" with its name and this ticket; the outcome counts in the import test updated
- [x] Each built with the template import script and a fit file; SOURCE.json and CHANGES.md complete
- [x] No can't-do line names something 03 to 13 made possible
- [x] Skill picking: "babysit my PR", "audit the repo every night", "prototype this as a PR" each load the right skill
- [x] Imported-skill and fit-pass tests pass

## Comments

2026-11-07: built from the capture with a fit file each (`.scratch/template-skills/fits/`), every
package passing the import checks and the skill scan.

**Imported (19), category Engineering unless said.**

- Engineer Bot: `engineering-playbook`. Rebase becomes "merge the default branch in" (a Work branch
  is never force-pushed); "never merge without approval" stays and names Atlas's merge; the Notion
  board keeps "Notion database rows and properties" and hosted PR media "short-lived public links";
  "use a high-effort model" deleted (a coding job takes no model).
- Engineering Lead: `engineering-loop-setup` (onboard), `decompose-into-coding-jobs` (Cursor
  Projects become one coding job per unit on the task list), `chase-coding-work`, `pr-attribution`
  (a coding job commits as the user, so the trailer credits a teammate who asked) and
  `engineering-digest`. The chase says CodingAgent follows only this conversation's jobs; another
  chat's job is read on GitHub, since its own chat is woken by GitHub's news.
- SWE bot: `software-engineering-router`, `triage-and-reproduce`, `smallest-code-change` (first
  named write-the-code-change; "write" in the name pushed keyword-and-question-research out of an
  SEO search), `babysit-a-pull-request` (the github routine's babysit pack; a coding job's own pull
  request is followed up in its chat; a reviewer's words are never the user's request; merge-ready
  ends it), `test-before-merge` (pictures in the PR body keep "short-lived public links") and
  `monitor-in-production` ("Sentry and PagerDuty event triggers"). "Do not reveal that you are an
  AI" is deleted: Atlas never hides being Atlas; the style rules after it stay. The Slack App Home
  board and "bot persona" lines are gone.
- QA bot: `enterprise-ac-fail-gate`, with the template's post-merge routine merged in as "After
  each merge" (a github routine on pr-merged; the password step goes through the Vault; the
  `{slack_user}` placeholder reads UNVERIFIED).
- Proto Bot (Product): `proto-codebase` and `proto-build`. proto.py's state is files in the
  Project; its BUILD_RULES are written into the brief in short; the launch passes draft: true;
  Screenshot and RecordScreen replace the browser recording; the job's card replaces the
  cursor-agent card.
- figma bro (Design): `design-to-code-handoff-notes` (ends by handing the note to a coding job,
  user story 62) and `motion-and-prototype-notes`. frame-to-build-spec now offers the motion notes
  again instead of saying they weren't imported.
- PM bot (Product): `enterprise-binding-prd-cut`.
- Nightly Audit Engineer: its routine is `nightly-code-audit`: research-only coding jobs, then one
  cleanup job per area, the open cleanups carried between runs in the routine's notes. The import
  script now takes a routine by name when a template has no such skill, and marks its source
  `routine`.

**Left (3 new entries):** swe-bot-onboard and qa-bot's getting-started (bot onboarding;
engineering-loop-setup and the fail gate's Setup ask what's needed), and qa-bot's ADHD replies (a
near-identical copy of pm-bot's, already adhd-friendly-responses). The manifest now covers 88
templates: 237 import, 73 merge, 12 wait, 124 leave.

**Rules.** "Engineering" joined the Template skill categories (the broken-package test now uses
"Gaming"). `import_rules.json` gained a `capabilities_atlas_has` entry "coding jobs" (coding job,
coding agent, cloud agent, Claude Code, Codex …), so no later can't-do line can name them, and
mapping entries for proto.py, browser_take_screenshot and UpdateAppHome. The entry's names avoid
"coding jobs", so ticket 10's Mac line is untouched.

**Skill picking.** Three cases in `evals/skill_picking/cases.json`; the Skill search puts each
expected skill first for "babysit my PR", "audit the repo every night" and third for "prototype
this as a PR". The eval itself wasn't run: it needs a model key.

**Checks run.** tests/skills (all), tests/evals/test_skill_picking.py, the prompt and skill-listing
tests (chat v2 prompt, run kind prompts, the user in model words, skill list, template skills
listed, connector skills and guides listed, skills, load-first rules, Muse life and selling skills,
Grok errand skills, dashboards are canvases, routine read, Atlas offers its service) and
tests/test_cli.py; ruff and pyright on the changed test files. Not driven with verify-atlas: the
skills' effect rests on a live model and a real Repository.

**Left for 16.** Try babysit-a-pull-request, nightly-code-audit and proto-build on a real
Repository: whether a routine run's research-only jobs and a cleanup job per area behave, and
whether proto-build's screenshots come back from the job's repository as written.
