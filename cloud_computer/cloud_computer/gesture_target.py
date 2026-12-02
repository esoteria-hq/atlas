"""A visual drag binds its original control and, for moving thumbs, a narrow fixed track."""

import json
from collections.abc import Sequence
from dataclasses import dataclass

from cloud_computer.browser_errors import ElementGone
from cloud_computer.browser_startup import ReadySession
from cloud_computer.contracts import PixelPoint
from cloud_computer.visual_target import VisualTarget
from cloud_computer.visual_world import visual_world

_SURFACE = """function(points) {
 const path=JSON.parse(points), vertical=this.getAttribute('aria-orientation') === 'vertical';
 const original=this.getBoundingClientRect();
 const fits=node => {
   const rect=node.getBoundingClientRect();
   return path.every(p => p.x>=rect.left && p.x<rect.right && p.y>=rect.top && p.y<rect.bottom);
 };
 if (fits(this)) return this;
 let node=this;
 for (let depth=0; depth<8; depth++) {
   node=node.parentElement || node.getRootNode().host;
   if (!node || node.matches('body,html')) return null;
   const rect=node.getBoundingClientRect();
   if ((vertical ? rect.width : rect.height) > Math.max(64,
       (vertical ? original.width : original.height)*4)) return null;
   if (fits(node)) return node;
 }
 return null;
}"""


@dataclass(frozen=True)
class GestureTarget:
    control: VisualTarget
    surface: VisualTarget
    moving: bool
    kind: str

    @classmethod
    async def at(cls, session: ReadySession, path: Sequence[PixelPoint]) -> "GestureTarget":
        control = await VisualTarget.gesture_root(session, path[0].x, path[0].y)
        kind = json.loads(await control.gesture_state(session))["kind"]
        backend = control.backend_node_id
        if kind == "slider":
            async with visual_world(session) as world:
                backend = await world.find(
                    backend, _SURFACE, json.dumps([p.model_dump() for p in path])
                )
        surface = VisualTarget(backend, control.target, control.state)
        result = cls(control, surface, backend != control.backend_node_id, kind)
        await result.check_path(session, path)
        return result

    async def gesture_state(self, session: ReadySession) -> str:
        control = json.loads(await self.control.gesture_state(session, moving=self.moving))
        cdp = await session.get_or_create_cdp_session(focus=False)
        box = await cdp.cdp_client.send.DOM.getBoxModel(
            params={"backendNodeId": self.surface.backend_node_id},
            session_id=cdp.session_id,
        )
        return json.dumps(
            {
                "kind": self.kind,
                "control": control,
                "surface": self.surface.backend_node_id,
                "box": box["model"]["border"],
            },
            sort_keys=True,
        )

    async def evidence(self, session: ReadySession) -> str:
        return await self.control.evidence(session)

    async def check(self, session: ReadySession, x: int, y: int) -> None:
        await self.check_path(session, [PixelPoint(x=x, y=y)])

    async def check_path(self, session: ReadySession, path: Sequence[PixelPoint]) -> None:
        await self.surface.check(session, path[0].x, path[0].y, descendants=self.kind == "slider")
        async with visual_world(session) as world:
            await world.check_points(
                self.surface.backend_node_id,
                path,
                descendants=self.kind == "slider",
                control=self.control.backend_node_id if self.kind == "slider" else None,
            )
        if self.control.target != session.agent_focus_target_id:
            raise ElementGone("The original slider is no longer selected; observe again.")
