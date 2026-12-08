"""Inspect closed shadow controls through isolated Chrome objects, returning only a flag."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, cast

from cloud_computer.page_scripts import method

if TYPE_CHECKING:
    from cdp_use import CDPClient

_CHECK = method("closedRootCheck", "credential_fields.js", "credentials.js")


def roots(node: object, *, frames: bool = True) -> set[int]:
    """Closed-root backend IDs; exclude child documents when frames=False, reject unknown IDs."""
    if isinstance(node, dict):
        values = cast(dict[str, object], node)
        found: set[int] = set()
        if values.get("shadowRootType") == "closed":
            identity = values.get("backendNodeId")
            if not isinstance(identity, int):
                raise ValueError("A closed shadow document cannot be identified.")
            found.add(identity)
        for key, value in values.items():
            if frames or key != "contentDocument":
                found.update(roots(value, frames=frames))
        return found
    if isinstance(node, list):
        return {
            identity
            for child in cast(list[object], node)
            for identity in roots(child, frames=frames)
        }
    return set()


async def audit(
    client: CDPClient, session_id: str, context_id: int
) -> tuple[Literal["yes", "no", "unknown"], frozenset[int]]:
    """Return verdict (yes for filled credentials, unknown for unclassified filled controls,
    else no) and the backend node IDs of the closed shadow roots audited in this frame.

    Inspect only this frame, return no values, and raise ValueError for unverifiable roots.
    """
    document = await client.send.Runtime.evaluate(
        params={"expression": "document", "contextId": context_id}, session_id=session_id
    )
    object_id = document["result"].get("objectId")
    if not object_id or "exceptionDetails" in document:
        raise ValueError("The shadow document cannot be inspected.")
    try:
        tree = await client.send.DOM.describeNode(
            params={"objectId": object_id, "depth": -1, "pierce": True}, session_id=session_id
        )
    finally:
        await client.send.Runtime.releaseObject(
            params={"objectId": object_id}, session_id=session_id
        )
    verdict: Literal["yes", "no", "unknown"] = "no"
    audited: set[int] = set()
    for identity in roots(tree["node"], frames=False):
        resolved = await client.send.DOM.resolveNode(
            params={"backendNodeId": identity, "executionContextId": context_id},
            session_id=session_id,
        )
        root_id = resolved["object"].get("objectId")
        if not root_id:
            raise ValueError("The closed shadow root cannot be inspected.")
        try:
            result = await client.send.Runtime.callFunctionOn(
                params={"objectId": root_id, "functionDeclaration": _CHECK, "returnByValue": True},
                session_id=session_id,
            )
            flag = result["result"].get("value")
            if "exceptionDetails" in result or flag not in {"yes", "no", "unknown"}:
                raise ValueError("The closed shadow controls cannot be inspected.")
            if flag == "yes":
                return "yes", frozenset()
            if flag == "unknown":
                verdict = "unknown"
            audited.add(identity)
        finally:
            await client.send.Runtime.releaseObject(
                params={"objectId": root_id}, session_id=session_id
            )
    return verdict, frozenset(audited)
