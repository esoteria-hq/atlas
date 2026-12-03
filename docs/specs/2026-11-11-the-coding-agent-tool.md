# 20: The `CodingAgent` tool does what Grok Bot's `CloudAgent` does

**What to build:** every coding ability Grok Bot's coordinator has, on Atlas's coding jobs:
round-2 decisions 2, 3, 4, 8 and 9.

**Blocked by:** 18

**Status:** done (branch coding-jobs/20-tool; see Comments for what is partial)

Read `research/grok-bot-coding.md` sections 1, 3 and 5 first; match Grok Bot's wording for each
action's description where it fits Atlas.

- [x] Actions: `list` (scope launched | all, include archived, limit), `find_by_pr`, `models`
      (per coding agent; used only when the user asks for a model), `repositories` (the user's
      picked Repositories, searchable), `places` (where a job can run now), `get` (state, branch,
      PR, change counts), `dump`, `watch` (with `confirm` to adopt a job another chat or a routine
      started), `unwatch`, `reply` with `mode` queue | steer | interrupt, `rename`, `cancel`,
      `archive`, `unarchive`, `delete` (only with `confirm` after the user said yes in a question
      card), `list_artifacts`, `publish_repository`.
- [x] Launch takes `starting_ref`, `title`, `model` (only when asked) and `secret_names` (names of
      the user's saved secrets, set as environment variables for the job; never values; `.env`
      files refused).
- [x] Attachments follow Grok Bot's limits: files up to 25 MB, videos up to 15 MB, 46 MB per call,
      local files only, other binaries refused, each saved under `uploads/` and listed in the prompt.
- [x] A new project starts with no repository; `publish_repository` (name and private or public,
      from a question card the user answered) makes it on their GitHub and pushes. The 2026-11-08
      ADR is superseded by a new one.
- [x] When a job ends: its transcript is written automatically, up to 12 artifacts its report
      cites are copied to the cloud computer and listed for the card, and the wake carries status,
      branch, PR, summary, change counts, transcript path and those artifacts. A run Atlas didn't
      start says who started it; after 20 runs nobody watched, the runaway notice.
- [x] A coding agent's question for the user comes back in its result, and the prompt tells Atlas
      to ask the user with a question card and reply with the answer.
- [x] A launch on a repository Atlas can't reach brings the GitHub connect card, once per problem.
- [x] The tool works on a profile with only a Mac (no cloud computer), offering `where: mac`.
- [x] A PR a job opened with no card is a Result in Today's output, tagged per decision 9.
- [x] Auto Review allows launch and reply by default and blocks only a brief that publishes or
      sends data somewhere the user didn't name (Grok Bot's rule, `research/grok-bot-coding.md` §5).
- [x] Skills: `source-control` no longer says every merge waits on a card; Atlas never approves a PR
      written by the person it works for (comments instead); the GitHub routine trigger has Grok
      Bot's 15 events and refuses repo-wide `pr-pushed`, `pr-comment`, `inline-review-comment` and
      `review-commented`, and CI without a PR needs `ciBranch`.
- [x] Tests on seam 1 (the engine end to end, with the pretend cloud computer and pretend GitHub)
      for each action and rule above.

**Verify:** on the live model, in one chat: start two jobs, ask "what are my coding jobs?",
rename one, steer the running one, archive the finished one, ask for the other's transcript, and
start a new project then answer the publish question (GitHub part: `Nothing to drive: the GitHub
App`). Pass = each answer matches the engine's job rows; the steer lands without a restart.

## Comments

2026-11-12: built on `coding-jobs/20-tool` from 84016e871. Commits: `8f714ee07` (the actions, the
launch's new arguments, a new project published on the user's answer with a new ADR superseding
2026-11-08's, the end's change counts, artifacts, question, who started a watched run and the
runaway notice, the connect card, Mac-only profiles, Auto Review's coding agent rule, the cloud
computer's `model` and named secrets), `a0a979139` (a no-card pull request is a Result),
`e861853de` (prompt and skills: hand-off, cards speak for themselves, steer, the job's question,
publishing, merges and never approving the user's own PR), `732530f78` (docs, glossary),
`8c3003517` (the relay's placeholder thought leads its turn: live DeepSeek refused every OpenCode 2
job after two steps without it), `529396e09` (a job's work reaches GitHub only through Atlas; the
publish question is a widget).

**Data shape.** `CodingAgent`'s actions are one table (`_ACTIONS`: handler, what the model is told,
whether Auto Review checks it), the description built from it. A job row gains `archived_at`,
`deleted_at`, live `changes`, `model`, `secret_names` (names only), `runs`, `run_by` (the starting
session's source) and `unattended_runs`; `coding_job_watches` holds each chat watching a job it
didn't launch (adopted or once, told up to `told_runs`); `coding_job_repositories.opened_at` dates
a pull request for Today's output. `Result` carries `changes`, artifacts with kind and size, and the
question its summary ends on (`Question for the user:`, which every brief asks for).

**Partial, by choice.** `model` and `secret_names` go only to a job on the cloud computer (the
Mac's start is the desktop's, ticket 21's area), and `secret_names` only to Atlas's coding agent
(the user's own get only their key; the service's filter stays). `publish_repository` is refused
for a new project on the Mac (its push is the desktop's). Artifacts of a cloud job are on the cloud
computer already, in its folder; a Mac job's stay on the Mac and are listed with Mac paths. The
GitHub routine trigger and the attachment limits were already Grok Bot's (contract
`GitHubTrigger`, `skills/writing-routines`, `coding_attachments.py`); checked, unchanged. Left out
of Grok Bot's actions as decision 2 says: `publish_app`, Projects, `is_canvas`, `custom_mode`,
`task_id`, `model_params`.

**Checks.** Ruff and pyright on every changed file; `lint-imports` (26 kept). Engine tests:
`tests/api/test_ws_coding_job_actions.py` (12, new), the coding job files (`test_ws_coding_jobs`,
`_follow_ups`, `_repositories`, `_cards`, `_on_the_mac`, `_codex`, `_claude_code`, `_secrets`,
`_stops`), `test_cloud_computer_coding`, `test_coding_agent_kinds`, `test_action_cards`,
`test_card_claims`, `test_subagent_manifests`, `test_model_relay`, `test_own_work`,
`test_github_routines`, `test_github_events`, `test_ws_no_card_results`, `test_finished_work`, the
prompt tests (`test_chat_v2_prompt`, `test_run_kind_prompts`, `test_prompt_sentences_once`,
`test_prompt_fingerprint`, `test_the_user_in_model_words`), the skill tests (`test_imported_skills`,
`test_skill_text`, `test_coding_agent_skills_stay_out`, `test_bundled_skills`,
`test_skill_tool_names`) and the held-card tests (`test_ws_browser_send`,
`test_ws_auto_review_turn_sites`): all pass. Cloud computer: `test_wire`, `test_coding_jobs`,
`test_claude_code_jobs`, `test_codex_jobs`, `test_coding_models` (new); `wire.json` regenerated.

**Verify** (live DeepSeek through the model relay, the Docker cloud computer provisioned from this
branch as ticket 19's run, GitHub not connected). Run `2026-11-11-19-59-47-73885`, one chat,
evidence `.verify/2026-11-11-19-59-47-73885/evidence/coding-actions/`: two new-project jobs launched
(`01-two-jobs.png`); "what are my coding jobs?" called `list` and answered word-count done, 7
files, 229 lines, prime-report still working, as the rows said (`02-list.png`, `engine-jobs.txt`);
the `--limit` note went as `reply` mode `steer` and landed at message 52 of the one turn, the
receipt still `served: 1` (`prime-report-turns.txt`, `prime-report-receipt.txt`); rename to "Word
counter CLI" and archive matched the rows (`03-renamed-archived.png`); the transcript ask called
`dump` and told the six steps after the note (`04-transcript.png`). Asking it to publish there
found the second fault (it signed the GitHub CLI in to push), fixed in `529396e09`. Run
`2026-11-11-20-14-09-88072` (evidence `…/coding-actions/` there): a new project's job, then the
publish question as a widget (`07-publish-question.png`), answered "Publish as tempconv, private",
`publish_repository` with that name, private and confirm, then AskToConnect and no workaround
(`tool-calls.txt`): the GitHub part is `Nothing to drive: the GitHub App`. "Use my Claude Code on
the cloud computer to …" launched `agent: claude_code` with no Shell first (stand-in key, a stub
of Anthropic's API), then "Stop the coding job." ended it (`09-*`, `10-*`, `engine-jobs.txt`).
The first run, `2026-11-11-19-55-46-67902`, found the relay fault (jobs failed "The model refused
the call").

**Not driven.** The card rule on the Mac (no message about a job's card, no look-around Mac
command first): the prompt, the skill and every held call's note say it, with prompt tests; a Mac
run under Ask every time is owed. Watch and adopt, find_by_pr, delete, the runaway notice and the
Result row are proved on seam 1 only.

**Seen, not fixed.** Asked for "a new project: a tiny Python script", Atlas wrote it with Shell
instead of a job (Grok Bot's hand-off covers non-trivial work, so this may be right). It offered
publishing once in words before the question card, and sent a "Waiting on prime-report" message.
