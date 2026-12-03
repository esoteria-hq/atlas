# 22: The coding job card at Grok Bot's level

**What to build:** the card and the job view of round-2 decision 7.

**Blocked by:** 20

**Status:** done (branch coding-jobs/22-card; see Comments for what is partial)

Read `research/grok-bot-coding.md` section 2 and the 0.79.3 card it cites
(`~/code/grok-re/static/v0793/.../chunk-cloud-agent-card-elevated-*.js`).

- [x] The card shows status (Starting, Working, Done, Failed, Stopped), title, the repository or
      the new project's name (never internal ids), branch, "+N −N, N files", the PR with its state
      (draft, open, merged, closed), artifacts (image and video tiles that open full size; file
      chips with size), "View PR", and "Open". No code, no diff.
- [x] "Open" shows the job's own work as it goes (its messages and steps, read from the job's
      status stream and transcript), in a view of its own, never in the chat.
- [x] Atlas can show a job's card in any message by its id (`SendToUser`), and the code-changes
      prompt and skill tell it to, every time it mentions the job; the card never replaces the text.
- [x] Several jobs in one message group into one card with a compact row per job, each with Stop
      while it runs ("Stopping…", "Couldn't stop").
- [x] The Status line says "Coding" while a job starts.
- [x] A card that is still starting doesn't hold the chat's "working" line after the turn ends.
- [x] A sample of every state and the group card in the preview world; renderer tests for each.

**Verify:** on the live model: start a job, then ask about it twice; the card shows in each reply;
it moves Working to Done with change counts and an artifact tile (ask the job for a screenshot);
"Open" shows its steps live; start two at once and stop one from its row. Screenshots of each.

## Comments

2026-11-12: built on `coding-jobs/22-card` from 751bcdcaa. Commits: `9b1afa407` (a cloud job's
file is the cloud computer's: `coding-jobs` is one of the home folder's own folders, engine and
desktop), `88a5d5302` (the card's data, SendToUser `coding_jobs`, `coding_job.work`, PR state,
artifacts kept, the Status line's "Coding", prompt and skill), `7eea212cd` (the card, the group
card, the job's view in the side pane, the working line, the preview world), `b170c75c9` (what
driving it showed).

**Data shape.** `CodingJobCard {id, session_id, title, agent, where, project (owner/name or "New
project"), state, branch (null for Atlas's own atlas/job-<id>), changes {added, removed, files},
pull_request {url, state: draft|open|merged|closed}, artifacts [{name, kind: image|video|file,
bytes, path, file_id}], started_at}`; no `tool_call_id`, `repo` or `pr_url`. A message carries
`coding_jobs: [job id]` (SendToUser, `message.sent`, the stored message); its cards show under its
words, one job's whole card or one card of rows for several. `CodingJobWorkResult {card, entries
[{role, text, steps [{tool, status, title}]}], cut, summary, commits, unavailable}` for Open. The
PR's state is `coding_job_repositories.pr_state`, set from GitHub's `pull_request` deliveries.

**Choices.** The launch no longer makes a card (Grok Bot's card shows only by SendToUser), so the
card is no asked card and never puts its launch under the run going; and a chat whose job waits
only on its coding jobs (`coding-job` wait) isn't "Atlas at work" on the desktop, so the working
line goes when the turn ends. Atlas's Work branch stays `atlas/job-<id>` (the Mac contract pins it,
the server's push rules key on it, ticket 23 is in the start code): the card hides it rather than
renaming it; a readable Work branch is a follow-up. Open shows the job's view in the side pane, read
every 3 s while it runs; a Mac job's steps stay on the Mac (no Mac read without touching
`desktop/src/main/coding-jobs/`), so its view says so and shows its summary and commits. The full
card keeps a Stop (Grok Bot's full card has none; its rows do).

**Checks.** Ruff and pyright on every changed Python file (34), `lint-imports` (26 kept),
`scripts/check_docs.py`, `check_changes.py` (only coding_agent.py's length, from ticket 20).
Engine tests: `test_ws_coding_job_cards` (10, 5 new), `test_github_events` (new PR-state test),
`test_ws_send_to_user`, `test_ws_chat`, `test_info_card_ids`, `test_card_claims`,
`test_status_line`, `test_media_lines`, `test_cloud_computer_coding`, `test_ws_coding_jobs`,
`_actions`, `_repositories`, `_on_the_mac`, the prompt tests and `tests/skills`, `test_gen_contracts`:
all pass. Desktop: typecheck, eslint and prettier on 21 changed files, vitest
`coding-job-card` (17), `preview-world`, `reply`, `home-folder-paths`, and the asked-card tests
(connect, saved-login, secure-form, secret-request, mcp-app), file and Mac file cards: all pass.

**Verify** (live DeepSeek through the model relay, the Docker cloud computer provisioned from this
branch as ticket 19's run, a stand-in broker, GitHub not connected). Run
`2026-11-11-21-57-13-40451`, evidence `.verify/2026-11-11-21-57-13-40451/evidence/coding-card/`:
the card under the message that lists the job, "New project", no internal ids (`02-card.png`);
Working (`03-working.png`); Open shows the job's own messages and steps beside the chat, read live
(`04-open-live.png`); Done with "+336 · 6 files" and the chart's tile, which opens full size
(`07-ask-1.png`, `07b-ask-1-card.png`, `09-tile-full-size.png`); the chart Atlas attached shows as
a cloud computer file, not "on the Mac" (`06-done.png`); two jobs in one message as one card of
rows, one stopped from its row, the other still working, no working line after the turn
(`10-two-jobs.png`, `12-one-stopped.png`, `engine-jobs.txt`). Run `2026-11-11-22-14-27-53686`
(after `b170c75c9`), evidence `.../coding-card-2/`: Starting with no Changes row and no working
line (`01-started.png`); the tile on the end message's card with no reload (`02-done.png`).

**Not passed.** "Ask about it twice; the card shows in each reply": the live model listed the job
in the launch, end and (run 1) "how did it go" messages, but not in follow-up answers (run 1, 1 of
2; run 2, 0 of 2: `03-asked-twice.png`). The prompt, skill, launch result and every end news say
to; a stronger nudge (a per-turn note naming the chat's jobs, or a refusal like `card_claims`) is
left for a decision. PR state, View PR and a Mac job's view are proved on tests only (GitHub not
connected; no Mac run).

**Seen, not fixed.** A cloud job's artifacts can't be read at its end as its task ("belongs to a
deleted or superseded task execution", the Docker cloud computer): the card's tile comes from the
copy Atlas attaches to its message, and a job in a picked Repository would retry its push forever
on that read (`coding_job_github.settle`, ticket 20's). With the storage reserve above the stand-in
disk, every launch failed "file storage has hit its reserve limit" until `free_bytes` was set in
the run's config; after two failed launches Atlas offered to do the work itself with Shell.
