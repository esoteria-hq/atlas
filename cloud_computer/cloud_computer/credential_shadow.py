"""Inspect closed shadow controls through isolated Chrome objects, returning only a flag."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, cast

from cloud_computer.credential_fields import CONTROLS, IDENTITY, NON_INPUT

if TYPE_CHECKING:
    from cdp_use import CDPClient

_CHECK = (
    (
        "function() {\n"
        + IDENTITY
        + """
 function check(root) {
  let verdict = 'no';
  for (const node of root.querySelectorAll('*')) {
   if (node.shadowRoot) {
    const nested = check(node.shadowRoot);
    if (nested === 'yes') return 'yes';
    if (nested === 'unknown') verdict = 'unknown';
   }
   if (!node.matches('__CONTROLS__')) continue;
   if (node.matches('__NON_INPUT__') && !node.hasAttribute('data-secret')) continue;
   if (!String(node.value || node.textContent || '').length) continue;
   if (protectedField(node)) return 'yes';
   if (!fieldName(node) && node.type !== 'search' && node.getAttribute('role') !== 'searchbox')
    verdict = 'unknown';
  }
  return verdict;
 }
 return check(this);
}"""
    )
    .replace("__CONTROLS__", CONTROLS)
    .replace("__NON_INPUT__", NON_INPUT)
)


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
) -> Literal["yes", "no", "unknown"]:
    """Return yes for filled credentials, unknown for unclassified filled controls, else no.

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
                return "yes"
            if flag == "unknown":
                verdict = "unknown"
        finally:
            await client.send.Runtime.releaseObject(
                params={"objectId": root_id}, session_id=session_id
            )
    return verdict
