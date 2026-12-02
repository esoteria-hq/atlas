"""GitHub as the shared app tools reach it: GitHub's own MCP server on the user's one GitHub
sign-in, and what each of its tools may do (`.scratch/github-mcp/spec.md`). Reads run at once;
issues, labels and Work branches are changes the request authorizes; what other people see waits
on its exact card; a merge runs only in work the user asked for, once its checks pass
(`connections.github_mcp`), and one with no checks at all only when the user named it and said to
merge it anyway (`merges_anyway`); anything else, and any tool GitHub adds that this sheet doesn't
name, is never run. Atlas never writes a Repository's files itself: any change to them, however
small, goes through a coding job, as Grok Bot's "There is no inline tool that commits files"
(`~/code/atlas-studies/grokbot/skills/managed/source-control/SKILL.md`, line 13), and a branch
for a job to start from (`create_branch`) is the one exception.

Every call names only Repositories the user picked: by its `owner` and `repo`, or, for a search,
by the `repo:` qualifiers of its query. Atlas makes a branch only as a Work branch (`atlas/…`,
never the Repository's default branch) and opens a pull request only from one. A tool that does
several things by its `method` runs only the methods named here."""

import re
from collections.abc import Mapping, Sequence
from typing import Any

from atlas.apps_entry import App, McpRoute

URL = "https://api.githubcopilot.com/mcp/"
# The toolsets GitHub's server offers Atlas; every other toolset stays off at GitHub's end.
TOOLSETS = "context,repos,git,issues,labels,pull_requests,actions"
WORK_BRANCH_PREFIX = "atlas/"

_READS = (
    "get_me",
    "get_file_contents",
    "get_repository_tree",
    "search_code",
    "search_commits",
    "list_commits",
    "get_commit",
    "list_branches",
    "list_tags",
    "get_tag",
    "list_releases",
    "get_latest_release",
    "get_release_by_tag",
    "issue_read",
    "list_issues",
    "search_issues",
    "get_label",
    "list_label",
    "pull_request_read",
    "list_pull_requests",
    "search_pull_requests",
    "actions_get",
    "actions_list",
    "get_job_logs",
)
# What other people see: each waits on its exact card.
_SEEN_BY_OTHERS = (
    "create_pull_request",
    "update_pull_request",
    "add_issue_comment",
    "update_issue_comment",
    "add_reply_to_pull_request_comment",
    "add_comment_to_pending_review",
    "pull_request_review_write",
)
# What writes a Repository's files: never run, since that is a coding job's work.
FILE_WRITES = ("create_or_update_file", "push_files", "delete_file")
_A_CODING_JOBS = (
    "any change to a Repository's files, however small, goes through a coding job (CodingAgent"
    " launch), which opens its pull request. Hand the change to one."
)
# A merge goes without a card when the user asked for it, on its approval card otherwise, never in
# work nobody asked for (`asked_only`), and only once GitHub's checks pass
# (docs/adr/2026-11-07-atlas-merges-a-pull-request-when-its-checks-pass.md).
MERGE = "merge_pull_request"
_CHANGES = (
    "issue_write",
    "label_write",
    "create_branch",
    MERGE,
    *_SEEN_BY_OTHERS,
)
# What Atlas never runs, by name; anything else the sheet doesn't name is never run too.
_NEVER = (
    "update_pull_request_branch",
    "fork_repository",
    "create_repository",
    "delete_repository",
    "actions_run_trigger",
    # Its sub-issue is any issue the user can reach, by an id that names no Repository.
    "sub_issue_write",
    "list_repository_collaborators",
    "get_teams",
    "get_team_members",
    "ui_get",
    *FILE_WRITES,
)
# The methods Atlas runs of each tool that does several things by its `method`.
_METHODS: Mapping[str, frozenset[str]] = {
    "issue_write": frozenset({"create", "update"}),
    "label_write": frozenset({"create", "update"}),
    "pull_request_review_write": frozenset({"create", "submit_pending", "delete_pending"}),
}
_SEARCHES = frozenset({"search_code", "search_commits", "search_issues", "search_pull_requests"})
_REPO_QUALIFIER = re.compile(r"(?<![\w-])repo:([\w.-]+/[\w.-]+)", re.IGNORECASE)
# What lets a search reach past the Repositories it names: another owner's or organization's,
# a Repository left out (`-repo:`), or an `OR` that matches anything its other side does.
_BROADENS = re.compile(r"(?i:(?<![\w-])(?:-?(?:org|user|owner):|-repo:))|\bOR\b")

GITHUB = App(
    id="github",
    name="GitHub",
    what="Reads and works on the Repositories you pick",
    shelf="code",
    route=McpRoute(URL, headers={"X-MCP-Toolsets": TOOLSETS}),
    connects_by="sign_in",
    reads="Pull requests, issues, code, commits and CI runs in the Repositories you pick",
    may_change="Issues and labels; pull requests and comments after the user approves. Code"
    " changes go to coding jobs",
    who_signed_in=None,
    never=_NEVER,
    never_because=tuple((action, _A_CODING_JOBS) for action in FILE_WRITES),
    free=_READS,
    changes=_CHANGES,
    only_listed=True,
    seen_by_others=_SEEN_BY_OTHERS,
    # "Merge" or "auto-merge" as an instruction; never the noun of a merge conflict or request.
    asked_only=((MERGE, r"(?:auto-?)?merge(?!\s+(?:conflicts?|requests?|queue)\b)"),),
)


def refused(action: str, arguments: Mapping[str, Any], picked: Mapping[str, str]) -> str | None:
    """Why `action` with `arguments` is never sent, else None. `picked` is each Repository the
    user picked, by its lower-case `owner/name`, with its default branch."""
    method = arguments.get("method")
    if action in _METHODS and method not in _METHODS[action]:
        return f"Atlas never runs GitHub's {action} with method {method}."
    query = arguments.get("query")
    if action in _SEARCHES and isinstance(query, str) and _BROADENS.search(query):
        return (
            f"GitHub's {action} wasn't sent: {query!r} could reach beyond the Repositories the"
            " user picked. Name each with repo:owner/name, without org:, user:, owner:, -repo:"
            " or OR."
        )
    if action != "get_me":
        named = _repositories(action, arguments)
        if not named:
            return (
                f"GitHub's {action} wasn't sent: name the Repository as owner and repo"
                + (", or with repo:owner/name in the query" if action in _SEARCHES else "")
                + f". The user picked: {_listed(picked)}."
            )
        outside = sorted(named - set(picked))
        if outside:
            return (
                f"Not sent: {', '.join(outside)} isn't a Repository the user picked for Atlas"
                f" ({_listed(picked)}). They can pick more on the Connectors page."
            )
        default = picked[next(iter(named))]
        return _branch_refused(action, arguments, default)
    return None


# An instruction to merge with no checks: "merge" where an instruction starts, and, before the
# instruction ends, "anyway" or "without checks" (or CI); never a question ("should I merge it
# anyway?") or a state.
_MERGE_ANYWAY = re.compile(
    r"(?:^|[.;:!?\n])\s*(?:(?:and|then|please|so|just|ok|okay)[,\s]+)*(?:auto-?)?merge\b(?!-)"
    r"[^.;!?\n]*?\b(?:anyway|without\s+(?:any\s+|its\s+|the\s+)?(?:ci|checks?)"
    r"|with\s+no\s+(?:ci|checks?))\b",
    re.IGNORECASE,
)


def merges_anyway(said: Sequence[str], number: int) -> bool:
    """Whether one of the user's own directions (`said`) names pull request `number` (#9, PR 9,
    pull request 9 or its address) and says to merge it anyway, which alone lets a pull request
    with no checks at all be merged
    (docs/adr/2026-11-07-atlas-merges-a-pull-request-when-its-checks-pass.md)."""
    named = re.compile(rf"(?:#|\bPR\s*#?|\bpull\s+request\s*#?|/pull/){number}(?!\d)", re.I)
    return any(named.search(words) and _MERGE_ANYWAY.search(words) for words in said)


def needs_author(action: str, arguments: Mapping[str, Any]) -> bool:
    """Whether the call closes or reopens an issue, which waits on its card unless the user
    opened the issue."""
    return action == "issue_write" and arguments.get("method") == "update" and "state" in arguments


def _repositories(action: str, arguments: Mapping[str, Any]) -> set[str]:
    named: set[str] = set()
    owner, repo = arguments.get("owner"), arguments.get("repo")
    if isinstance(owner, str) and isinstance(repo, str) and owner and repo:
        named.add(f"{owner}/{repo}".lower())
    query = arguments.get("query")
    if action in _SEARCHES and isinstance(query, str):
        named |= {found.lower() for found in _REPO_QUALIFIER.findall(query)}
    return named


def _branch_refused(action: str, arguments: Mapping[str, Any], default: str) -> str | None:
    if action == "create_branch":
        branch = str(arguments.get("branch") or "")
        if not branch.startswith(WORK_BRANCH_PREFIX) or branch == default:
            return (
                "Not sent: Atlas makes only its own branches, named"
                f" {WORK_BRANCH_PREFIX}<something>, never {branch or 'an unnamed branch'}."
            )
    if action == "create_pull_request":
        head = str(arguments.get("head") or "")
        if not head.startswith(WORK_BRANCH_PREFIX) or ":" in head:
            return (
                "Not sent: Atlas opens pull requests only from its own"
                f" {WORK_BRANCH_PREFIX} branch in the same Repository."
            )
    return None


def _listed(picked: Mapping[str, str]) -> str:
    return ", ".join(sorted(picked)) or "none yet"
