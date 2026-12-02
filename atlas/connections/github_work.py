"""Selected private Git snapshots and recoverable Task-branch writes with Server credentials."""

import base64
from dataclasses import replace
from typing import Any, cast
from urllib.parse import quote

from atlas.connections.github import repository, request
from atlas.connections.reach import Reach
from atlas.integrations.errors import AuthorityChanged, ProviderError
from atlas.integrations.git_objects import tree_sha
from atlas.store import github as store
from atlas.store.connections import find_connection


def scoped(line: Reach, repository_id: int) -> Reach:
    previous = line.using.before_request

    def guard() -> None:
        if previous:
            previous()
        current = find_connection(line.using.database, line.connection.id)
        if (
            current is None
            or current.state != "connected"
            or repository_id not in store.selected(line.using.database, line.connection.id)
        ):
            raise AuthorityChanged("This GitHub connection or repository selection changed.")

    return replace(line, using=replace(line.using, before_request=guard))


async def snapshot(line: Reach, repository_id: int) -> dict[str, Any]:
    repo = await repository(line, repository_id)
    prefix = "/repos/" + quote(str(repo["full_name"]), safe="/")
    branch = str(repo["default_branch"])
    ref = await request(line, "GET", prefix + "/git/ref/heads/" + quote(branch, safe=""))
    commit = str(ref["object"]["sha"])
    details = await request(line, "GET", prefix + "/git/commits/" + commit)
    tree = str(details["tree"]["sha"])
    listing = await request(line, "GET", prefix + "/git/trees/" + tree + "?recursive=1")
    if listing.get("truncated") or len(listing["tree"]) > 10000:
        raise ValueError("This repository exceeds the initial complete-tree bound.")
    entries: list[dict[str, Any]] = []
    total = 0
    for item in listing["tree"]:
        if item["type"] == "tree":
            continue
        entry = {k: item[k] for k in ("path", "mode", "sha")}
        entry["content"] = ""
        if item["type"] == "blob":
            if int(item.get("size", 0)) + total > 35_000_000:
                raise ValueError("Private checkout is initially limited to 35 MB of files.")
            blob = await request(line, "GET", prefix + "/git/blobs/" + str(item["sha"]))
            if blob.get("encoding") != "base64":
                raise ValueError("GitHub sent an unsupported blob encoding.")
            content = base64.b64decode(str(blob["content"]).replace("\n", ""), validate=True)
            total += len(content)
            entry["content"] = base64.b64encode(content).decode()
        entries.append(entry)
    if tree_sha(entries) != tree:
        raise ValueError("The transferred repository does not match GitHub's tree.")
    return {
        "repository_id": repository_id,
        "full_name": str(repo["full_name"]),
        "base_branch": branch,
        "base_commit": commit,
        "base_tree": tree,
        "entries": entries,
    }


async def changes(
    line: Reach, receipt: dict[str, object], entries: list[dict[str, Any]]
) -> list[dict[str, str]] | None:
    """What publishing `entries` changes on the task branch (on its base before the first push):
    each file added, changed or removed, by path, in path order; None when GitHub cut its
    listing of the branch short (an empty list is a push that changes nothing)."""
    repo = await repository(line, int(cast(int, receipt["repository_id"])))
    prefix = "/repos/" + quote(str(repo["full_name"]), safe="/")
    tree = str(receipt.get("published_tree") or receipt["base_tree"])
    listing = await request(line, "GET", prefix + "/git/trees/" + tree + "?recursive=1")
    if listing.get("truncated"):
        return None
    before = {
        str(item["path"]): str(item["sha"]) for item in listing["tree"] if item["type"] != "tree"
    }
    after = {str(entry["path"]): str(entry["sha"]) for entry in entries}
    changed = [
        {"path": path, "change": "added" if path not in before else "changed"}
        for path, sha in after.items()
        if before.get(path) != sha
    ]
    removed = [{"path": path, "change": "removed"} for path in before.keys() - after.keys()]
    return sorted(changed + removed, key=lambda file: file["path"])


async def ref(line: Reach, prefix: str, branch: str) -> str | None:
    try:
        result = await request(line, "GET", prefix + "/git/ref/heads/" + quote(branch, safe=""))
        return str(result["object"]["sha"])
    except ProviderError as error:
        if error.kind == "not_found":
            return None
        raise


async def publish(
    line: Reach,
    checkout_id: str,
    receipt: dict[str, object],
    exported: dict[str, Any],
    message: str,
    pull_request: dict[str, str] | None,
) -> dict[str, object]:
    async with line.using.providers.operation_lock("github:" + checkout_id):
        latest = store.receipt(line.using.database, checkout_id)
        if latest is None:
            raise ValueError("This checkout was removed.")
        return await _publish(line, checkout_id, latest, exported, message, pull_request)


async def _publish(
    line: Reach,
    checkout_id: str,
    receipt: dict[str, object],
    exported: dict[str, Any],
    message: str,
    pull_request: dict[str, str] | None,
) -> dict[str, object]:
    repo = await repository(line, int(cast(int, receipt["repository_id"])))
    prefix = "/repos/" + quote(str(repo["full_name"]), safe="/")
    branch = str(receipt["branch"])
    current = await ref(line, prefix, branch)
    if not _confirm_commit(line, checkout_id, receipt, current):
        return {
            "uncertain": True,
            "error": "The branch write is unconfirmed. Reconcile first.",
            "checkout_id": checkout_id,
        }
    if receipt.get("pending_pr"):
        return await reconcile_pr(line, prefix, checkout_id, receipt)
    expected = receipt.get("published_tip")
    if current != expected:
        raise ValueError("The Atlas task branch changed elsewhere. Reconcile before replacing it.")
    if (
        not expected
        and await ref(line, prefix, str(receipt["base_branch"])) != receipt["base_commit"]
    ):
        raise ValueError("The base branch advanced. Start a fresh checkout before the first push.")
    entries = cast(list[dict[str, Any]], exported["entries"])
    tree = tree_sha(entries)
    if tree != exported["tree"]:
        raise ValueError("The committed checkout digest changed during export.")
    if tree != receipt.get("published_tree"):
        parent = str(expected or receipt["base_commit"])
        parent_tree = str(receipt["published_tree"] if expected else receipt["base_tree"])
        held = await _blobs_in(line, prefix, parent_tree)
        tip = await _commit(line, prefix, entries, held, tree, parent, message)
        receipt.update(pending_commit=tip, pending_tree=tree)
        store.save(line.using.database, checkout_id, receipt)
        try:
            if current:
                await request(
                    line,
                    "PATCH",
                    prefix + "/git/refs/heads/" + quote(branch, safe=""),
                    {"sha": tip, "force": False},
                )
            else:
                await request(
                    line, "POST", prefix + "/git/refs", {"ref": "refs/heads/" + branch, "sha": tip}
                )
        except ProviderError:
            return {
                "uncertain": True,
                "error": "GitHub did not confirm the branch write. Reconcile first.",
                "checkout_id": checkout_id,
            }
        receipt.update(published_tip=tip, published_tree=tree, pending_commit=None)
        store.save(line.using.database, checkout_id, receipt)
    if pull_request is not None:
        return await _pull_request(line, prefix, checkout_id, receipt, pull_request)
    return {"checkout_id": checkout_id, "branch": branch, "commit": receipt["published_tip"]}


async def _blobs_in(line: Reach, prefix: str, tree: str) -> set[str]:
    """The blob digests the parent's tree holds, none when GitHub cut its listing short."""
    listing = await request(line, "GET", prefix + "/git/trees/" + tree + "?recursive=1")
    if listing.get("truncated"):
        return set()
    return {str(item["sha"]) for item in listing["tree"] if item["type"] == "blob"}


async def _commit(
    line: Reach,
    prefix: str,
    entries: list[dict[str, Any]],
    held: set[str],
    tree: str,
    parent: str,
    message: str,
) -> str:
    """The commit of `entries` on `parent`, uploading only blobs GitHub doesn't hold (`held`):
    each upload is one of the 80 content-generating requests GitHub allows a minute."""
    transferred: list[dict[str, str]] = []
    held = set(held)
    for entry in entries:
        if entry["mode"] != "160000" and entry["sha"] not in held:
            answer = await request(
                line,
                "POST",
                prefix + "/git/blobs",
                {"content": entry["content"], "encoding": "base64"},
            )
            if answer["sha"] != entry["sha"]:
                raise ValueError("GitHub did not confirm the blob digest.")
            held.add(entry["sha"])
        transferred.append(
            {
                "path": entry["path"],
                "mode": entry["mode"],
                "type": "commit" if entry["mode"] == "160000" else "blob",
                "sha": entry["sha"],
            }
        )
    answer = await request(line, "POST", prefix + "/git/trees", {"tree": transferred})
    if answer["sha"] != tree:
        raise ValueError("GitHub did not confirm the committed tree digest.")
    commit = await request(
        line,
        "POST",
        prefix + "/git/commits",
        {"tree": tree, "parents": [parent], "message": message[:1000]},
    )
    return str(commit["sha"])


async def _pull_request(
    line: Reach, prefix: str, checkout_id: str, receipt: dict[str, object], intent: dict[str, str]
) -> dict[str, object]:
    owner = str(receipt["full_name"]).split("/")[0]
    listing = await request(
        line,
        "GET",
        prefix
        + "/pulls?state=open&head="
        + quote(owner + ":" + str(receipt["branch"]), safe="")
        + "&per_page=100",
    )
    matches = [
        p
        for p in listing
        if p["head"]["ref"] == receipt["branch"] and p["base"]["ref"] == receipt["base_branch"]
    ]
    if len(matches) > 1:
        raise ValueError("Multiple matching pull requests need reconciliation.")
    if matches:
        receipt["pr_number"] = int(matches[0]["number"])
    receipt["pending_pr"] = intent
    store.save(line.using.database, checkout_id, receipt)
    body = {**intent, "head": receipt["branch"], "base": receipt["base_branch"]}
    try:
        if receipt.get("pr_number"):
            await request(line, "PATCH", prefix + "/pulls/" + str(receipt["pr_number"]), intent)
        else:
            answer = await request(line, "POST", prefix + "/pulls", body)
            receipt["pr_number"] = int(answer["number"])
    except ProviderError:
        return {
            "uncertain": True,
            "error": "GitHub did not confirm the pull request. Reconcile first.",
            "checkout_id": checkout_id,
        }
    receipt["pending_pr"] = None
    store.save(line.using.database, checkout_id, receipt)
    return _answer(checkout_id, receipt)


async def reconcile_pr(
    line: Reach, prefix: str, checkout_id: str, receipt: dict[str, object]
) -> dict[str, object]:
    intent = cast(dict[str, str], receipt["pending_pr"])
    owner = str(receipt["full_name"]).split("/")[0]
    listing = await request(
        line,
        "GET",
        prefix
        + "/pulls?state=all&head="
        + quote(owner + ":" + str(receipt["branch"]), safe="")
        + "&per_page=100",
    )
    matching = [
        p
        for p in listing
        if p["head"]["ref"] == receipt["branch"]
        and p["base"]["ref"] == receipt["base_branch"]
        and p["title"] == intent["title"]
        and (p.get("body") or "") == intent["body"]
    ]
    if len(matching) != 1:
        return {
            "uncertain": True,
            "error": "The pull request outcome is still unconfirmed.",
            "checkout_id": checkout_id,
        }
    receipt.update(pr_number=int(matching[0]["number"]), pending_pr=None)
    store.save(line.using.database, checkout_id, receipt)
    return _answer(checkout_id, receipt)


def _answer(checkout_id: str, receipt: dict[str, object]) -> dict[str, object]:
    return {
        "checkout_id": checkout_id,
        "branch": receipt["branch"],
        "commit": receipt["published_tip"],
        "pull_request": "https://github.com/"
        + str(receipt["full_name"])
        + "/pull/"
        + str(receipt["pr_number"]),
    }


def _confirm_commit(
    line: Reach, checkout_id: str, receipt: dict[str, object], current: str | None
) -> bool:
    pending = receipt.get("pending_commit")
    if not pending:
        return True
    if current != pending:
        return False
    receipt.update(
        published_tip=pending, published_tree=receipt.get("pending_tree"), pending_commit=None
    )
    store.save(line.using.database, checkout_id, receipt)
    return True


async def reconcile(line: Reach, checkout_id: str) -> dict[str, object]:
    """Read remote state and update the same serialized receipt used by publication."""
    async with line.using.providers.operation_lock("github:" + checkout_id):
        receipt = store.receipt(line.using.database, checkout_id)
        if receipt is None:
            raise ValueError("This checkout was removed.")
        repo = await repository(line, int(cast(int, receipt["repository_id"])))
        prefix = "/repos/" + quote(str(repo["full_name"]), safe="/")
        current = await ref(line, prefix, str(receipt["branch"]))
        if not _confirm_commit(line, checkout_id, receipt, current):
            return {
                "uncertain": True,
                "error": "The branch write is still unconfirmed.",
                "checkout_id": checkout_id,
            }
        if receipt.get("pending_pr"):
            return await reconcile_pr(line, prefix, checkout_id, receipt)
        return {
            "checkout_id": checkout_id,
            "confirmed": True,
            "commit": receipt.get("published_tip"),
            "pr_number": receipt.get("pr_number"),
        }
