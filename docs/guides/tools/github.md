# GitHub

GitHub's checkout tools and GitHub through its own MCP server. Moved from `atlas/tools/AGENTS.md`.

github_* uses Server-held selected Connections and token-free cloud transfer into a checkout in
the task folder (`repositories/<id>`), which every task working in that folder may use. A cloud
computer still on the older release uses its task-private `work/repositories/<id>` instead.
It waits out GitHub's rate limits
(`integrations.github_http`) as a busy provider's rather than calling them lost access.
Screenshot/record/recover publish
bounded guarded results. See docs/specs/2026-10-11-atlas-cloud-capabilities.md.

## GitHub through its own MCP server

The user's GitHub connection also reaches GitHub's hosted MCP server through `SearchAppActions` /
`RunAppAction` (`.scratch/github-mcp/spec.md`). The sheet is `atlas/github_sheet.py`
(`GITHUB`, beside the native sales apps; never in the apps table), the connection's actions
`atlas/connections/github_mcp.py`, which carry `X-MCP-Toolsets` on every request. Only tools the
sheet names run (`App.only_listed`). Every call names only selected Repositories, by
`owner`/`repo` or a search's `repo:` qualifiers, re-read from GitHub on every call; new branches
only on `atlas/…`, never the default branch; pull requests only from `atlas/…`; several-things
tools only by their named `method`s. GitHub's file writes (`create_or_update_file`, `push_files`,
`delete_file`) are never run, and their refusal (`App.never_because`) says the change goes to a
coding job: any change to a Repository's files goes through one, as Grok Bot's source-control
skill says ("There is no inline tool that commits files", line 13), and `create_branch` is the one
exception. What others see
(`App.seen_by_others`: pull requests, comments, reviews) and closing
or reopening an issue the user didn't open (by GitHub's numeric id) carry `requires_exact_review`,
so Stacked never runs them without a click: `AppActions.waits_on_card`, asked of every app's
change before its card. Every pull request Atlas opens itself waits on its exact card, one on a
coding job's Work branch included; the one without a card is the pull request the server opens for
a coding job when it is done, from the job's own work, not through this sheet
(`docs/adr/2026-11-07-a-coding-jobs-pushes-go-through-the-server-and-its-pull-request-needs-no-card.md`). Issues, labels and Work branches are
ordinary `tool.action` cards Stacked may run within the request. `sub_issue_write` and
`update_pull_request_branch` are never run. A merge (`merge_pull_request`) is an ordinary change
Auto Review checks, so one the user asked for goes without a card and any other waits on its
approval card; in work nobody asked for (a Round, a Wake-up, Atlas's own follow-up, a routine
whose instruction doesn't say to merge) it is refused with nothing sent (`App.asked_only`,
`app_connections.unasked`, which shares Canva's routine-instruction reading). Before its card and
again before it is sent, the pull request must be open, GitHub must say it merges cleanly, and
every check on its head (its check runs and its commit statuses) must have passed; one with no
checks at all merges only when the user's own words (`Using.user_said`, their directions for the
task) name it and say to merge it anyway (`github_sheet.merges_anyway`); otherwise it is refused
saying why
(`github_mcp._merge_held`; `docs/adr/2026-11-07-atlas-merges-a-pull-request-when-its-checks-pass.md`).
A check GitHub fails to answer sends nothing and says "Nothing was sent", never possibly done. Tests: `tests/api/test_ws_github_mcp.py` and `tests/api/test_ws_github_merges.py` against `tests/fakes/github_mcp_server.py`.
