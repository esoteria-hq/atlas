# Atlas hands repository work to coding agents

Atlas does not write code in its own loop. Any repository work goes to a coding agent as a coding
job, through one tool (`CodingAgent`: launch, list, get, reply, dump, cancel). Atlas launches the
job, tells the user, is woken when it ends, and carries on from the branch or pull request it
brings. This is how Grok Bot treats its Cursor cloud agent: its `code-changes` section says to
"ALWAYS hand it to a Cursor cloud agent … this is the default, not a fallback"
(`~/code/atlas-studies/grokbot/SUBAGENTS.md`, line 157; the tool at
`prompts/real-system-prompt/tools-all/TOOLS.md`, line 1879). It replaces the set-aside
coding-agent plan (branch `coding-agent`, "Atlas is always also a coding agent"), which put a
coding brief in Atlas's own prompt and had Atlas code with its Shell and file tools.

No other way in is left open, as Grok Bot leaves none: "There is no inline tool that commits files
… any change to repository contents, however small, goes through a cloud agent. On GitHub,
`create_branch` is the one exception, for giving an agent a branch to work on"
(`~/code/atlas-studies/grokbot/skills/managed/source-control/SKILL.md`, line 13). GitHub's file
writes (`create_or_update_file`, `push_files`, `delete_file`) are on its sheet's never list, and
their refusal says to launch a coding job (`atlas/github_sheet.py`); `create_branch` stays, on an
`atlas/…` branch. Checking a Repository out (`CloneGitHubRepository`) and pushing that checkout
(`PublishGitHubBranch`) stay for the user's explicit ask, Grok Bot's clone exception ("the user
explicitly asks you to clone or check the repo out locally", `code-changes` SKILL.md, line 7): so
their tools say, and only chat and a routine's run have them. No skill tells Atlas to edit, commit
or open a pull request itself; a website change goes to a coding job like any other
(`skills/ship-a-site-change`).

The coding agent is Atlas's coding agent by default: OpenCode on the user's cloud computer, on
Atlas's default model through the model relay
(`docs/adr/2026-11-07-atlas-s-coding-agent-reaches-the-model-relay-through-the-gateway.md`), so
a user with no coding tools still gets code written. The user's own Claude Code or Codex does a
job only when the user names it. Each coding agent is one driver behind one interface (start,
status, transcript, reply, cancel, and the result its receipt reports), so the job looks the same
to the user and to Atlas whoever does the coding, and a later agent such as Cursor is one more
driver.

The run that launched a job waits on it the way it waits on a background command: a store row, a
`coding-job` wait, a wake from the recovery pass, and the result in the Task note. Only the main
agent may launch (chat, a routine's run, a Wake-up, the Coordinator). Subagents can't, as Grok
Bot's prompt tells its helpers they "cannot use CloudAgent" (`SUBAGENTS.md`, line 61), and Auto
Review checks each launch, more strictly when nobody
asked for the work.

## Considered Options

- **Atlas codes in its own loop** (the set-aside plan). Rejected: a coding agent built for the job
  codes better than a sales assistant's prompt with a coding brief attached. That loop would also
  spend Atlas's context and turns on edit-test cycles while the user waits for answers, and every
  run would carry a coding brief whether it codes or not.
- **A new coding Subagent type.** Rejected: a Subagent shares its task's one-hour commands and its
  root's limits, reports back in one message, and can't be followed up after it ends. A coding job
  outlives the turn, keeps its branch and context for follow-ups ("also fix the mobile layout"),
  and is stopped by the user's Stop like any work. Grok Bot keeps this out of its Subagents too.
- **Claude Code or Codex as the default.** Rejected: both need the user's own account (a Claude
  API key or a Codex sign-in), which a sales user doesn't have.
- **OpenCode as Atlas's coding agent** (chosen). It is MIT-licensed, works with any model through
  an OpenAI-compatible provider (so the model relay can hold the key), and its server API maps
  straight onto a coding job: a session per job (`POST /session`), a message per launch or reply,
  its status for get, abort for cancel (`.scratch/coding-agents/issues/01-try-opencode-claude-code-and-codex-on-the-cloud-computer.md`).
