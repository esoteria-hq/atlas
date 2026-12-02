"""Selected private Git checkouts in the task folder and requested branch/PR work with
Server credentials."""

import hashlib
import json
from typing import Any, cast

from atlas.connections import github, github_work
from atlas.connections.reach import NotConnected, Reach, reachable
from atlas.integrations.cloud_computer import Asker, CloudComputer, CloudComputerError
from atlas.integrations.errors import ProviderError
from atlas.store import github as store
from atlas.tools.action_cards import ActionCard, Call, Line
from atlas.tools.action_review import propose
from atlas.tools.arguments import count, exact_text, text
from atlas.tools.call_targets import Found, Target
from atlas.tools.cloud_computer_asks import Stopped, ask_whole_cloud_computer, run_asker
from atlas.tools.connected import using
from atlas.tools.registry import Account, Effects, JsonObject, ToolContext, register, tool_error


def _record(context: ToolContext, checkout_id: str) -> dict[str, object]:
    record = store.receipt(context.database, checkout_id)
    if record is None or context.task is None:
        raise ValueError("Choose an existing checkout returned by CloneGitHubRepository.")
    if not owns(record, context):
        raise ValueError("A checkout belongs to the chat that made it.")
    return record


def owns(receipt: dict[str, object], context: ToolContext) -> bool:
    """Whether this run may use the checkout `receipt`: one made in its task folder, which every
    task working there reaches (an older one, in the private work folder of the task that made
    it, only that task)."""
    assert context.task is not None
    folder = receipt.get("folder")
    return receipt.get("task_id") == context.task.id or (
        folder is not None and folder == run_asker(context).folder
    )


async def repositories(_args: JsonObject, context: ToolContext) -> str:
    result: list[dict[str, Any]] = []
    try:
        for line in reachable(using(context), "repositories"):
            selected = set(store.selected(context.database, line.connection.id))
            result.append(
                {
                    "connection_id": line.connection.id,
                    "account": line.account,
                    "repositories": [
                        {"id": r["id"], "full_name": r["full_name"]}
                        for r in await github.available(line)
                        if r["id"] in selected
                    ],
                }
            )
        records = context.database.execute("SELECT id,body FROM github_work").fetchall()
        checkouts: list[dict[str, object]] = []
        for identity, _body in records:
            try:
                receipt = _record(context, identity)
                checkouts.append(
                    {k: receipt.get(k) for k in ("checkout_id", "path", "full_name", "branch")}
                )
            except ValueError:
                continue
        return json.dumps({"connections": result, "checkouts": checkouts})
    except (NotConnected, ProviderError) as error:
        return tool_error(str(error))


async def checkout(args: JsonObject, context: ToolContext) -> str:
    if context.task is None:
        return tool_error("Private checkout must belong to a durable task.")
    try:
        line = github.connection(using(context), text(args, "connection_id") or "")
        identity = hashlib.sha256(
            (context.task.id + "\0" + context.tool_call_id).encode()
        ).hexdigest()[:32]
        repo_id = count(args, "repository_id", 0)
        line = github_work.scoped(line, repo_id)
        receipt = store.receipt(context.database, identity)
        if receipt is None:
            snapshot = await github_work.snapshot(line, repo_id)
            entries = snapshot.pop("entries")
            folder = run_asker(context).folder
            path = ("repositories/" if folder else "work/repositories/") + identity
            receipt = cast(
                dict[str, object],
                {
                    **snapshot,
                    "checkout_id": identity,
                    "connection_id": line.connection.id,
                    "task_id": context.task.id,
                    "folder": folder,
                    "path": path,
                    "branch": "atlas/" + context.task.id,
                    "status": "pending",
                },
            )
            store.save(context.database, identity, receipt)
        elif receipt["status"] == "ready":
            return json.dumps(receipt)
        else:
            snapshot = await github_work.snapshot(line, repo_id)
            if snapshot["base_commit"] != receipt["base_commit"]:
                raise ValueError("GitHub changed during interrupted checkout; use a fresh task.")
            entries = snapshot["entries"]

        async def prepare(computer: CloudComputer, asker: Asker) -> dict[str, Any]:
            if not computer.has_home_folder:
                receipt["path"] = "work/repositories/" + identity
                receipt["folder"] = None
                store.save(context.database, identity, receipt)
            return await computer.repository(
                {
                    "action": "checkout",
                    "checkout_id": identity,
                    "path": receipt["path"],
                    "tree": receipt["base_tree"],
                    "entries": entries,
                },
                asker,
            )

        answer = await ask_whole_cloud_computer(context, prepare)
        if answer["tree"] != receipt["base_tree"]:
            raise ValueError("Cloud checkout changed; existing code was preserved.")
        receipt["status"] = "ready"
        store.save(context.database, identity, receipt)
        return json.dumps(receipt)
    except (
        ValueError,
        KeyError,
        NotConnected,
        ProviderError,
        CloudComputerError,
        Stopped,
    ) as error:
        return tool_error(str(error))


def publish_connection(args: JsonObject, context: ToolContext) -> tuple[dict[str, object], Reach]:
    """The authorized checkout and its account, kept to its repository, before any provider or
    cloud-computer call. Raises ValueError, KeyError or NotConnected for an unavailable scope."""
    receipt, line = _checkout(args, context)
    return receipt, _scoped(line, receipt)


def _checkout(args: JsonObject, context: ToolContext) -> tuple[dict[str, object], Reach]:
    """The checkout the call names and the account it was cloned through. Raises ValueError,
    KeyError or NotConnected."""
    receipt = _record(context, text(args, "checkout_id") or "")
    if context.action_connection_id not in (None, str(receipt["connection_id"])):
        raise ValueError("The checkout's selected account changed. Prepare the action again.")
    return receipt, github.connection(using(context), str(receipt["connection_id"]))


def _scoped(line: Reach, receipt: dict[str, object]) -> Reach:
    return github_work.scoped(line, int(cast(int, receipt["repository_id"])))


async def _found_checkout(args: JsonObject, context: ToolContext) -> Found[dict[str, object]]:
    receipt, line = _checkout(args, context)
    return Found([line], receipt)


# The checkout a publish sends and the account it was cloned through, found once: its level
# applies there, and it publishes there.
CHECKOUT = Target(
    _found_checkout,
    lambda error: str(error) if isinstance(error, (ValueError, KeyError, NotConnected)) else None,
)


async def publish(args: JsonObject, context: ToolContext) -> str:
    try:
        identity = text(args, "checkout_id") or ""
        found = await CHECKOUT.of(args, context)
        if found is None:
            raise NotConnected(
                "Connect GitHub in Settings and select the existing repositories to use."
            )
        receipt, line = found.data, _scoped(found.reach, found.data)
        await github.repository(line, int(cast(int, receipt["repository_id"])))
        if context.reviewed_card_id is not None:
            snapshot = cast(JsonObject, args["_snapshot"])
        else:
            exported = await ask_whole_cloud_computer(
                context,
                lambda computer, asker: computer.repository(
                    {
                        "action": "export",
                        "checkout_id": identity,
                        "path": receipt["path"],
                        "entries": [],
                    },
                    asker,
                ),
            )

            async def read(computer: Any, asker: Any) -> bytes:
                return await computer.read_file(
                    str(exported["path"]), str(exported["digest"]), asker=asker
                )

            content = await ask_whole_cloud_computer(context, read)
            snapshot = cast(JsonObject, json.loads(content))
            files = await github_work.changes(line, receipt, snapshot["entries"])
            publishes = {
                "repository": receipt["full_name"],
                "branch": receipt["branch"],
                "files": UNLISTED if files is None else files,
            }
            return propose(
                "PublishGitHubBranch",
                {**args, "_snapshot": snapshot, "_publishes": publishes},
                context,
                account=line.account,
            )
        intent = None
        if title := text(args, "title"):
            intent = {"title": title[:256], "body": (exact_text(args, "body") or "")[:60000]}
        result = await github_work.publish(
            line,
            identity,
            receipt,
            snapshot,
            text(args, "message") or "Atlas task changes",
            intent,
        )
        return json.dumps(result)
    except (
        ValueError,
        KeyError,
        NotConnected,
        ProviderError,
        CloudComputerError,
        Stopped,
    ) as error:
        return tool_error(str(error))


async def reconcile(args: JsonObject, context: ToolContext) -> str:
    try:
        identity = text(args, "checkout_id") or ""
        _, line = publish_connection(args, context)
        return json.dumps(await github_work.reconcile(line, identity))
    except (ValueError, KeyError, NotConnected, ProviderError) as error:
        return tool_error(str(error), uncertain=True)


# Every GitHub tool's checkout argument.
_CHECKOUT: JsonObject = {
    "type": "string",
    "description": "Required: the checkout's id, from CloneGitHubRepository or"
    " ListGitHubRepositories.",
}


register(
    "ListGitHubRepositories",
    {
        "description": (
            "List connected GitHub repositories selected by the user and this task's checkouts."
            " Returns each connection's selected repositories (id, full_name) and each checkout's"
            " checkout_id, path, repository and branch. Not for issues, pull requests or code"
            " search: find those with SearchAppActions."
        ),
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
    repositories,
    needs=Account("repositories"),
    namespace="github",
    step=("list", "your GitHub repositories"),
    row=("List repositories", "reads"),
)
register(
    "CloneGitHubRepository",
    {
        "description": (
            "Check out a selected private repository in this task folder, only when the user"
            " explicitly asked you to clone or check it out here, or the work depends on"
            " something only this cloud computer has; say which applies and why before you call"
            " it. Not for a change to its code, however small, which goes to a coding job"
            " (CodingAgent launch), nor for a quick look, which the GitHub tools give without a"
            " checkout. Credentials remain on the Server. Returns the checkout: its checkout_id,"
            " path, branch and base commit. Not for a repository the user didn't select"
            " (ListGitHubRepositories shows those you may clone)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "connection_id": {
                    "type": "string",
                    "description": "Required: the GitHub connection's id, from"
                    " ListGitHubRepositories.",
                },
                "repository_id": {
                    "type": "integer",
                    "description": "Required: the repository's id, from ListGitHubRepositories.",
                },
            },
            "required": ["connection_id", "repository_id"],
        },
    },
    checkout,
    needs=Account("repositories"),
    namespace="github",
    step=("copy", "a GitHub repository to the cloud computer"),
    effects=Effects(scope_checked=True),
    row=("Check out code", "changes"),
)
# The files a push changes, when GitHub's listing of the branch was cut short.
UNLISTED = "unlisted"


def _files(files: object) -> str | None:
    """Each file the push changes, by path, and how."""
    if files == UNLISTED:
        return "GitHub didn't list every file, so Atlas can't say which change."
    if not isinstance(files, list):
        return None
    changed = cast(list[JsonObject], files)
    return "\n".join(f"{file['path']} ({file['change']})" for file in changed) or "No files change"


def _publish_card(call: Call) -> ActionCard:
    """A push to the task's own branch, opening or updating its pull request when it has a title;
    what it changes, never the files' content."""
    pulls = bool(call.arguments.get("title"))
    return ActionCard(
        "GitHub",
        "Publish changes to {_publishes.repository|GitHub}",
        "Open pull request" if pulls else "Push",
        (
            Line("Repository", "_publishes.repository"),
            Line("Branch", "_publishes.branch"),
            Line("Commit", "message"),
            Line("Pull request", "title"),
            Line("Description", "body"),
            Line("Files", "_publishes.files", shown=_files),
        ),
        ("checkout_id",),
    )


register(
    "PublishGitHubBranch",
    {
        "description": "Push a checkout's committed HEAD to its Atlas task branch, only when the"
        " user explicitly asked you to push that checkout yourself. Any other change to a"
        " Repository goes to a coding job (CodingAgent launch), which pushes its own work and"
        " opens its own pull request. "
        "Supply title/body only when a PR create/update is requested. "
        "Never overwrite the default branch. Reconcile uncertain outcomes before retrying. "
        "Returns the card the push waits on, then the branch, its commit and any pull request's"
        " link once pushed. Not for settling an unconfirmed push: use CheckGitHubWrite instead.",
        "parameters": {
            "type": "object",
            "properties": {
                "checkout_id": _CHECKOUT,
                "message": {
                    "type": "string",
                    "description": 'What the push says it changes; "Atlas task changes"'
                    " if not given.",
                },
                "title": {
                    "type": "string",
                    "description": "The pull request's title, only when the user asked to open or"
                    " update one.",
                },
                "body": {"type": "string", "description": "The pull request's description."},
            },
            "required": ["checkout_id"],
        },
    },
    publish,
    needs=Account("repositories"),
    card=_publish_card,
    namespace="github",
    step=("publish", "changes to GitHub"),
    effects=Effects(scope_checked=True, makes_card=True, acts=True),
    row=("Publish changes", "sends"),
    target=CHECKOUT,
)
register(
    "CheckGitHubWrite",
    {
        "description": (
            "Read GitHub to reconcile an uncertain PublishGitHubBranch push without replaying it."
            " Returns whether the write is confirmed, with its commit and pull request, or that"
            " it is still unconfirmed. Not for publishing changes (PublishGitHubBranch)."
        ),
        "parameters": {
            "type": "object",
            "properties": {"checkout_id": _CHECKOUT},
            "required": ["checkout_id"],
        },
    },
    reconcile,
    needs=Account("repositories"),
    namespace="github",
    step=("check", "GitHub"),
    row=None,
)
