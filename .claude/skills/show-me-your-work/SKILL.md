---
name: show-me-your-work
description: Keep a decision log for long or unattended work, one TSV row per decision (what, why, evidence, result), checked at the end by a different model. Use for a full-send list and other unwatched runs, or work the developer reviews after stepping away.
disable-model-invocation: true
---

# Show me your work

One log per run, so the developer can trust work they didn't watch.

## The log

A TSV file, one row per decision, every cell on one line. Start it from
[`references/decision-log-template.tsv`](references/decision-log-template.tsv) (the header) and
append with [`scripts/log.sh`](scripts/log.sh):

```sh
.claude/skills/show-me-your-work/scripts/log.sh <log> <phase> <decision> <why> <evidence> <result>
```

It stamps the time, writes the header on first use, keeps cells on one line, and quotes a cell
that a spreadsheet would read as a formula.

- **phase**: the item or step (`ticket-03`, `verify`, `merge`).
- **decision**: what was chosen or done, one line, in plain words.
- **why**: the reason, plainly.
- **evidence**: a pointer, never prose: a commit, a PR number, `file:line`, a verify run id, a
  screenshot path.
- **result**: the outcome: `tests green`, `PASS`, `reverted`, `open`, `INCONCLUSIVE`.

Log the forks chosen, each unit finished with its check, every revert with its trigger, blockers
and what unblocked them. Skip the self-evident. The log is append-only: a wrong row gets a new row
that supersedes it.

When a later run adds to a log another run started, its first row has phase `start`, names the
time range of the rows before it that it didn't write, and gives its own session id as evidence.

Where it lives: `.full-send/<run>/decisions.tsv` for a full-send list, otherwise `decisions.tsv`
in the scratchpad. `.full-send/` is git-ignored; attach the log to a PR only when a reviewer needs
it to trust the work.

## Before handing back

1. **Check the log against what happened.** Read this session's transcript (the newest `.jsonl`
   for this repo under the Claude config folder's `projects/`, for example
   `~/.claude/projects/<repo-path-with-dashes>/`). Every row should match a real action, and every
   evidence pointer should resolve. A fork, a revert or a dropped approach missing from the log is
   a gap: add it. Correct by adding rows, never by editing old ones.
2. **Get a second model's read.** Start one agent on a different model from the one that did the
   work (`model: "sonnet"` when the work ran on Opus, `"opus"` otherwise; Codex instead when it's
   installed). It reads the log and the transcript, redoes nothing, and lists what the developer
   should look at:
   - decisions with weak or missing evidence;
   - checks claimed but not visible in the transcript;
   - choices that look risky in hindsight (premature, scope creep, a symptom papered over);
   - anything a quick skim would miss.
3. **End the reply with an `Attention` section.** It starts with `reviewed by <model>` on its own
   line, then each flag pointing at its row or moment. `No flags` is a valid answer.
