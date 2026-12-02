# A greenfield coding job's Repository is made on the user's GitHub with no card

Status: superseded (2026-11-12) by `docs/adr/2026-11-12-a-new-project-is-published-only-on-the-users-answer.md`.
Was accepted (2026-11-08). Narrowed "Private GitHub work keeps credentials on the Server"
(`docs/adr/2026-10-11-private-github-work-keeps-credentials-on-the-server.md`), which kept
repository administration out, and replaces the greenfield sentence of "A coding job's pushes go
through the server and its pull request needs no card"
(`docs/adr/2026-11-07-a-coding-jobs-pushes-go-through-the-server-and-its-pull-request-needs-no-card.md`).

A coding job launched with `new_repo` ("build me an app") gets a new Repository on the user's own
GitHub account. The server makes it with `POST /user/repos` and the GitHub connection's user
token, never a key on the cloud computer. It is always private, named from the job's title (the
next free name, `-2` and on, when that one is taken), started with GitHub's one first commit on
`main`, and added to the user's picked Repositories. From there the job runs as a job in any
picked Repository: checked out with its history, its Work branch pushed when it is done, and its
pull request opened onto `main`. The run is told the address at launch and tells the user. No card
is shown, for the Repository or its pull request.

When GitHub refuses (403: Atlas's GitHub App lacks the Administration permission on the user's
account), the job starts as before, in an empty repository that stays on the cloud computer, and
the run tells the user plainly what to accept: the Administration permission (read and write) for
Atlas's GitHub App, on github.com under Settings, Applications. When GitHub isn't connected, the
same.

Why no card: the user asked for the project, and the launch is the check, as it is for the job's
pull request. Auto Review reviews the launch, more strictly in work nobody asked for. A private
Repository on the user's own account sends nothing to anyone, grants nobody access, costs nothing
and destroys nothing, so none of the floor's cases applies. Grok Bot does the same: a `new_repo`
launch "mints a private Origin repository in the driver's namespace and starts the work in it"
(`~/code/grok-re/bots/skills/managed/source-control/SKILL.md`, line 26; the tool's own words,
"Create a new private Origin repo and start from scratch",
`~/code/atlas-studies/grokbot/prompts/real-system-prompt/tools-all/TOOLS.md`, line 1919). It asks
first only for a Repository made on its own (`create_repository` "always needs an explicit yes
first", same SKILL.md, line 12) and for naming or publishing the draft, where it offers private or
team-wide (line 27).

## Considered options

- **Grok Bot's host.** Grok Bot makes the Repository on Cursor's own git host (Origin), not GitHub:
  "Cursor can't create GitHub repositories; ask the user to create an empty one and share its URL"
  (SKILL.md, line 26). Atlas has no git host of its own, and the user's GitHub is where their other
  Repositories already are, so the Repository goes there.
- **Work straight on `main`, as Grok Bot's new_repo does** ("new_repo works directly on the new
  Origin repo's main branch", TOOLS.md, line 1907). Rejected: the job's Work branch and pull request
  keep the one rule that only a Work branch is ever pushed, and the pull request is where the user
  reads the first version before it lands.
- **A card, or a question for the name, before making it.** Rejected: it adds a click to what the
  user just asked for, and the name can be changed on GitHub later. Making it public is not offered;
  that would publish the user's code and would keep a card.
- **Make it when the job is done instead of at launch.** Rejected: a Repository made at launch lets
  the job run the same way a picked one does, and the user has the address from the start. A job
  that fails leaves an empty private Repository, as Grok Bot leaves its draft.

## Consequences

- Esoteria's GitHub App asks for the Administration permission (read and write); each user accepts
  it on their installation. It also allows changing settings and deleting Repositories. Atlas
  calls only `POST /user/repos` with it: GitHub's MCP tools `create_repository` and
  `delete_repository` stay on the GitHub sheet's never list (`atlas/github_sheet.py`).
- GitHub gives the App access to a Repository it makes even when the installation is on selected
  Repositories ("If the app creates any repositories, the app will automatically be granted access
  to those repositories as well",
  https://docs.github.com/en/apps/using-github-apps/installing-a-github-app-from-a-third-party), so
  the user token can fetch and push it.
- A launch tried again finds its own Repository: the Repository's description names the job, so a
  name already taken by the same job is reused rather than made twice.
