# A coding job's pushes go through the server and its pull request needs no card

Status: accepted (2026-11-07). Narrows the GitHub MCP rule that every pull request waits on an
exact card (`.scratch/github-mcp/spec.md`, user story 7) for the coding agents feature
(`.scratch/coding-agents/spec.md`, "GitHub: a real repository, pushes through the server").

A coding job works in the user's picked Repository, not a snapshot of its files. When the job
launches, the engine fetches the default branch and all its history from GitHub over git's smart
HTTP, with the GitHub connection's token. It makes a git bundle of that in a throwaway repository
of its own, uploads the bundle to the cloud computer and clones it there into
`~/coding-jobs/<job id>`. The clone has no remote, and its commits carry the user's GitHub name and
GitHub no-reply address. The coding agent commits on the job's Work branch (`atlas/<job id>`) and
never pushes. When the job ends, the cloud computer bundles that branch alone, from where it
started, and names the bundle in the job's receipt. When the job is done, the engine reads the
bundle as a saved file and checks it in its own throwaway repository against what GitHub has now.
It pushes the branch through `git-receive-pack`, never forced. Then it opens the job's pull
request, or updates it, from the job's title and the coding agent's summary, as a draft when the
launch asked for one. No card is shown, and the link goes into the run's wake, `get` and the
Trail. A push is refused with its reason, and nothing is sent, when the work was committed on
another branch, when it would rewrite commits already pushed or the history it started from, or
when any of its commits changes anything under `.github/` (widened from `.github/workflows/` on
2026-11-11: the actions a workflow uses, Dependabot's settings and CODEOWNERS live there too; the
pull request's code runs in the Repository's CI, which its brief and description say). Only a
Repository the user picked can be
launched on. A greenfield job starts as a new project of its own and is published to the user's
GitHub only on their answer in a question card, then goes on as a job in a picked one
(amended 2026-11-12;
`docs/adr/2026-11-12-a-new-project-is-published-only-on-the-users-answer.md`).

Why: "Private GitHub work keeps credentials on the Server"
(`docs/adr/2026-10-11-private-github-work-keeps-credentials-on-the-server.md`) still holds. The
token is used only by the engine, in requests to github.com. The cloud computer only ever holds
bundles. Every push rule is checked by code on the server, on the actual objects, before anything
reaches GitHub. The pull request needs no card because the check was the launch. Auto Review
reviewed the job's launch, more strictly in work nobody asked for, and the pull request is that
job's result on its own Work branch, so a second card would add a click and no check. The people
who review the pull request still see it before anything merges. Every other pull request Atlas opens keeps its exact card, including one Atlas opens itself
through GitHub's MCP on a coding job's Work branch.

## Considered options

- **A git remote on the cloud computer pointing at a relay on the server, with a per-job token**
  (the spec's first wording). The coding agent would push live, and the relay would forward
  `git-upload-pack` and `git-receive-pack` to GitHub with the server's token. Rejected for now. The
  relay would need a new door on the gateway that streams packs of any size. To check a push for
  `.github/workflows/` before forwarding it, the relay would have to unpack the incoming pack against
  a server-side copy of the repository, which is the same work this design does at the end anyway.
  It would also give the cloud computer a second outgoing connection to the server
  (`docs/adr/2026-11-07-atlas-s-coding-agent-reaches-the-model-relay-through-the-gateway.md` keeps
  that to the model relay).
- **The engine's existing REST transfer (blobs, trees and commits through the API, as
  `CloneGitHubRepository` does).** Rejected: it carries no history, so `git log` and `git blame`
  don't work. It costs a request per file, and it uses GitHub's limit of 80 content-creating requests a minute.
- **The cloud computer runs `git` with the token in its environment or credential helper.** Rejected:
  the key would reach the machine, which the GitHub connection's ADR rules out.
- **Show a card for the job's pull request, as for every other.** Rejected: the user asked for the
  work when Atlas launched the job, and the launch was reviewed. Grok Bot's cloud agent opens the
  pull request itself too: "existing-repo work uses a new branch and pull request … Never open the
  PR yourself" (`~/code/atlas-studies/grokbot/probes/p02-workflows.json`, line 674, its Code
  changes section).

## Consequences

- A coding job's commands see none of the user's command-line logins (gh, git credentials,
  `.netrc`, `.ssh`, global git settings) or saved sign-ins, only the coding agents' own folders,
  and the user's own coding agent gets only its key and base address of their secrets, so a gh
  login the user made on the cloud computer can't push past these rules; Grok Bot's cloud agent
  likewise works away from the bot's computer and its `gh auth login`
  (`~/code/atlas-studies/grokbot/SUBAGENTS.md`, line 41; `COMPUTER.md`, line 130).
- The coding agent sees nothing of what Atlas pushes until it ends. A follow-up after the end
  (ticket 06) pushes again on that end. The pull request is updated, not opened twice, and a push
  that would rewrite what the earlier one pushed is refused.
- The engine needs `git` on the server, as it already uses it elsewhere, and room for a throwaway
  copy of the Repository while it checks a push. A fetch is bounded (200 MB), and the bundle the
  cloud computer reads back is bounded by its file transfer (50 MB).
- The pull request's description carries the screenshots and recordings the coding agent's summary
  names, as Cursor's carries its artifacts' cursor.com links
  (`~/code/grok-re/system-prompt/source-ce1748b/grok-bot-harness/src/runner/system-prompt.ts`,
  line 423). The server reads each from the cloud computer, keeps it as a file of the job's chat and
  links it by a share that ends in 90 days, so GitHub can show it; nothing is pushed for them. That
  link is made with no card, though sharing a file otherwise always asks: it exists only to show
  the job's own work in the pull request the launch asked for, and the user sees and revokes it on
  the file's Share.
- A push or pull request GitHub doesn't answer leaves the job's end unrecorded, and the next recovery
  pass tries again. Before writing anything, `publish` reads GitHub's Work branch and the pull
  requests already open, so a second try never sends twice.
