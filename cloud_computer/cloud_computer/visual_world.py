"""Native isolated-realm DOM facts for visual inputs; page expandos cannot forge hit identity."""

import asyncio
import contextlib
import json
import uuid
from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager

from browser_use.browser.session import CDPSession
from cdp_use.cdp.runtime.types import CallArgument

from cloud_computer.async_cleanup import finish_cleanup
from cloud_computer.browser_errors import ElementGone, NotAllowed
from cloud_computer.browser_startup import ReadySession
from cloud_computer.contracts import PixelPoint

_POINT = """function(points, control, ...hits) {
 const parent = node => node.parentElement || node.getRootNode().host;
 const within = (node, root) => {
   for (let depth=0; node && depth<512; depth++, node=parent(node))
     if (node === root) return true;
   return false;
 };
 if (!this.isConnected || window !== window.top || !this.checkVisibility(
     {opacityProperty:true,visibilityProperty:true})) return 'no';
 if (control) {
   if (!control.isConnected || !within(control,this)) return 'no';
   const box=control.getBoundingClientRect(), surface=this.getBoundingClientRect();
   if (box.left<surface.left-0.5 || box.top<surface.top-0.5 ||
       box.right>surface.right+0.5 || box.bottom>surface.bottom+0.5) return 'no';
 }
 return JSON.parse(points).every((point,index) => {
   const actual=hits[index];
   if (!actual?.isConnected || !within(actual,this)) return false;
   if (control) {
     let action=actual;
     for (let depth=0; action && depth<512; depth++, action=parent(action)) {
       if (action.matches?.('a[href],button,input,select,textarea,[onclick],[role=button],'
           +'[role=link],[role=slider],[role=checkbox],[role=switch],[role=radio],[role=tab],'
           +'[role=menuitem],[role=option],[role=combobox],[role=textbox],label,canvas,'
           +'iframe,object,embed,[draggable=true],[contenteditable]:not([contenteditable=false])')
           && action !== control)
         return false;
       if (action === this) break;
     }
   }
   let endpoint=actual;
   while (endpoint) {
     const root=endpoint.getRootNode();
     if (root.mode === 'closed' || typeof root.elementFromPoint !== 'function') return false;
     const hit=root.elementFromPoint(point.x,point.y);
     if (!hit || !endpoint.contains(hit)) return false;
     endpoint=root.host;
   }
   return true;
 }) ? 'yes' : 'no';
}"""


class VisualWorld:
    def __init__(self, cdp: CDPSession, context: int, group: str, frame: str) -> None:
        self.cdp, self.context, self.group, self.frame = cdp, context, group, frame

    async def node(self, backend: int) -> str:
        try:
            resolved = await self.cdp.cdp_client.send.DOM.resolveNode(
                params={
                    "backendNodeId": backend,
                    "executionContextId": self.context,
                    "objectGroup": self.group,
                },
                session_id=self.cdp.session_id,
            )
        except RuntimeError as error:
            if "node" in str(error).lower():
                raise ElementGone("The original node is gone; observe again.") from None
            raise
        identity = resolved["object"].get("objectId")
        if not identity:
            raise ElementGone("The visual target is no longer available; observe again.")
        return identity

    async def call(self, backend: int, script: str, *args: str) -> str:
        result = await self.cdp.cdp_client.send.Runtime.callFunctionOn(
            params={
                "objectId": await self.node(backend),
                "functionDeclaration": script,
                "arguments": [{"value": arg} for arg in args],
                "returnByValue": True,
                "awaitPromise": True,
            },
            session_id=self.cdp.session_id,
        )
        if "exceptionDetails" in result:
            raise ElementGone("The visual target could not be verified; observe again.")
        return str(result["result"].get("value", ""))

    async def find(self, backend: int, script: str, *args: str) -> int:
        result = await self.cdp.cdp_client.send.Runtime.callFunctionOn(
            params={
                "objectId": await self.node(backend),
                "functionDeclaration": script,
                "arguments": [{"value": arg} for arg in args],
                "objectGroup": self.group,
            },
            session_id=self.cdp.session_id,
        )
        identity = result["result"].get("objectId")
        if not identity or "exceptionDetails" in result:
            raise NotAllowed("No unambiguous supported canvas/slider surface covers this path.")
        described = await self.cdp.cdp_client.send.DOM.describeNode(
            params={"objectId": identity},
            session_id=self.cdp.session_id,
        )
        return described["node"]["backendNodeId"]

    async def check_points(
        self,
        backend: int,
        path: Sequence[PixelPoint],
        *,
        descendants: bool,
        control: int | None = None,
    ) -> None:
        objects: dict[int, str] = {}
        hits: list[str] = []
        for point in path:
            hit = await self.cdp.cdp_client.send.DOM.getNodeForLocation(
                params={"x": point.x, "y": point.y, "includeUserAgentShadowDOM": False},
                session_id=self.cdp.session_id,
            )
            identity = hit["backendNodeId"]
            if hit["frameId"] != self.frame or (not descendants and identity != backend):
                raise NotAllowed("A different node covers the visual path; observe again.")
            if identity not in objects:
                objects[identity] = await self.node(identity)
            hits.append(objects[identity])
        arguments: list[CallArgument] = [
            {"value": json.dumps([p.model_dump() for p in path])},
            {"objectId": await self.node(control)} if control is not None else {"value": None},
        ]
        arguments.extend({"objectId": hit} for hit in hits)
        result = await self.cdp.cdp_client.send.Runtime.callFunctionOn(
            params={
                "objectId": await self.node(backend),
                "functionDeclaration": _POINT,
                "arguments": arguments,
                "returnByValue": True,
            },
            session_id=self.cdp.session_id,
        )
        if result["result"].get("value") != "yes" or "exceptionDetails" in result:
            raise NotAllowed("The visual path is covered, hidden or outside its original surface.")


@asynccontextmanager
async def visual_world(
    session: ReadySession, *, target: str | None = None, frame: str | None = None
) -> AsyncGenerator[VisualWorld]:
    """Own native DOM handles until bounded, cancellation-shielded object-group release.

    Target/frame IDs must come from an owned observed node; frame reads never change focus.
    Callers retain responsibility for credential/privacy and task/control audits.
    """
    cdp = await session.get_or_create_cdp_session(target_id=target, focus=False)
    tree = await cdp.cdp_client.send.Page.getFrameTree(session_id=cdp.session_id)
    frame = frame or tree["frameTree"]["frame"]["id"]
    world = await cdp.cdp_client.send.Page.createIsolatedWorld(
        params={"frameId": frame, "worldName": "atlas-visual-target"},
        session_id=cdp.session_id,
    )
    group = "atlas-visual-" + uuid.uuid4().hex
    try:
        yield VisualWorld(cdp, world["executionContextId"], group, frame)
    finally:

        async def release() -> None:
            with contextlib.suppress(Exception):
                async with asyncio.timeout(0.5):
                    await cdp.cdp_client.send.Runtime.releaseObjectGroup(
                        params={"objectGroup": group},
                        session_id=cdp.session_id,
                    )

        await finish_cleanup(release())


async def visual_call(session: ReadySession, backend: int, script: str, *args: str) -> str:
    """Read native DOM facts in an owned isolated realm, after the caller's privacy audit.

    Refuse unverifiable objects; release all handles through cancellation before returning.
    """
    async with visual_world(session) as world:
        return await world.call(backend, script, *args)
