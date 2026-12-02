"""Bind a visual point to its live main-document/open-root node before pointer input."""

import json
from dataclasses import dataclass

from cloud_computer.action_evidence import SCRIPT
from cloud_computer.browser_errors import ElementGone, NotAllowed, RepTookOver
from cloud_computer.browser_pixels import STATE
from cloud_computer.browser_startup import ReadySession
from cloud_computer.contracts import PixelPoint
from cloud_computer.credentials import SENSITIVE_ELEMENT, refuse_filled_credentials
from cloud_computer.page_calls import evaluate
from cloud_computer.parking import PRESSES, pressed_send
from cloud_computer.visual_world import visual_call, visual_world


@dataclass(frozen=True)
class VisualTarget:
    backend_node_id: int
    target: str
    state: str

    @classmethod
    async def at(cls, session: ReadySession, x: int, y: int) -> "VisualTarget":
        """Resolve the actual hit once; refuse unsupported/private surfaces before evidence."""
        cdp = await session.get_or_create_cdp_session(focus=False)
        located = await cdp.cdp_client.send.DOM.getNodeForLocation(
            params={"x": x, "y": y, "includeUserAgentShadowDOM": False},
            session_id=cdp.session_id,
        )
        tree = await cdp.cdp_client.send.Page.getFrameTree(session_id=cdp.session_id)
        if located["frameId"] != tree["frameTree"]["frame"]["id"]:
            raise NotAllowed(
                "Pixel input inside frames requires a numbered target from ReadPageElements."
            )
        page = await session.must_get_current_page()
        result = cls(located["backendNodeId"], cdp.target_id, await evaluate(page, STATE))
        await result.check(session, x, y)
        return result

    async def evidence(self, session: ReadySession) -> str:
        """Return target/form facts and original node identity between protected captures."""
        raw = await visual_call(
            session,
            self.backend_node_id,
            "function() { const action = this.closest('a[href],button,input,textarea,select,"
            "[role=button],[role=link],[onclick]') || this; return ("
            + SCRIPT
            + ").call(action); }",
        )
        presses = await visual_call(session, self.backend_node_id, PRESSES, "")
        return json.dumps(
            {
                **json.loads(raw),
                "sends": pressed_send(presses) is not None,
                "backend_node_id": self.backend_node_id,
            }
        )

    async def check(
        self, session: ReadySession, x: int, y: int, *, descendants: bool = False
    ) -> None:
        """Recheck original node, geometry, coverage and privacy; never rematch a replacement."""
        if self.target != session.agent_focus_target_id:
            raise ElementGone("The visual target's original tab is no longer selected.")
        page = await session.must_get_current_page()
        await refuse_filled_credentials(page, strict_shadow=True)
        if self.state != await evaluate(page, STATE):
            raise ElementGone("The visual target's document or viewport changed; observe again.")
        if await visual_call(session, self.backend_node_id, SENSITIVE_ELEMENT) == "yes":
            raise RepTookOver("Credential fields require Take over and explicit Hand back.")
        async with visual_world(session) as world:
            await world.check_points(
                self.backend_node_id, [PixelPoint(x=x, y=y)], descendants=descendants
            )

    @classmethod
    async def gesture_root(cls, session: ReadySession, x: int, y: int) -> "VisualTarget":
        """Bind only a canvas/range/ARIA slider, including a thumb in an open shadow root."""
        hit = await cls.at(session, x, y)
        async with visual_world(session) as world:
            backend = await world.find(
                hit.backend_node_id,
                """function() {
 let node=this;
 for (let depth=0; node && depth<512; depth++) {
   if (node.matches?.('canvas,input[type=range],[role=slider i]')) return node;
   node=node.parentElement || node.getRootNode().host;
 }
 return null;
}""",
            )
        result = cls(backend, hit.target, hit.state)
        await result.check(session, x, y, descendants=True)
        await result.gesture_state(session)
        return result

    async def gesture_state(self, session: ReadySession, *, moving: bool = False) -> str:
        """Check enabled supported semantics, excluding the value this drag is meant to change."""
        kind, box = await self._gesture_identity(session)
        state = await visual_call(
            session,
            self.backend_node_id,
            """function() {
 const kind = this.tagName === 'CANVAS' ? 'canvas' : this.matches('input[type=range]')
   ? 'range' : this.matches('[role=slider i]') ? 'slider' : '';
 if (!kind || this.matches(':disabled,[readonly],[aria-readonly=true i]')
     || this.closest('[aria-disabled=true i]')) return '';
 const name = this.getAttribute('aria-label') || (this.getAttribute('aria-labelledby') || '')
   .split(/\\s+/).map(id => document.getElementById(id)?.textContent || '').join(' ')
   || [...(this.labels || [])].map(label => label.textContent).join(' ');
 const rect = this.getBoundingClientRect(), style = getComputedStyle(this);
 return JSON.stringify({kind, name: name.slice(0,1000),
   rect: [rect.x,rect.y,rect.width,rect.height], direction: style.direction,
   writingMode: style.writingMode, transform: style.transform,
   orientation: this.getAttribute('aria-orientation') || 'horizontal',
   min: this.min || this.getAttribute('aria-valuemin') || '',
   max: this.max || this.getAttribute('aria-valuemax') || '', step: this.step || '',
   action: this.form?.action || this.closest('form')?.action || '',
   href: this.closest('a[href]')?.href || ''});
}""",
        )
        if not state:
            raise NotAllowed("That canvas/slider is disabled, read-only or no longer supported.")
        facts = {**json.loads(state), "kind": kind, "box": box}
        if moving:
            rect = facts["rect"]
            facts["rect"] = (
                [rect[0], 0, rect[2], rect[3]]
                if facts["orientation"] == "vertical"
                else [0, rect[1], rect[2], rect[3]]
            )
            facts["box"] = [value - box[index % 2] for index, value in enumerate(box)]
            # Translation belongs to the intended thumb motion; scale/rotation stay fixed.
            matrix = await visual_call(
                session,
                self.backend_node_id,
                """function() {
 const matrix=new DOMMatrix(getComputedStyle(this).transform);
 const values=[...matrix.toFloat64Array()];values[12]=0;values[13]=0;
 return JSON.stringify(values);
}""",
            )
            facts["transform"] = json.loads(matrix)
        return json.dumps(facts, sort_keys=True)

    async def _gesture_identity(self, session: ReadySession) -> tuple[str, list[float]]:
        """Chrome's native type/box, independent of page-overridable JavaScript classifiers."""
        cdp = await session.get_or_create_cdp_session(focus=False)
        described = await cdp.cdp_client.send.DOM.describeNode(
            params={"backendNodeId": self.backend_node_id}, session_id=cdp.session_id
        )
        node = described["node"]
        raw = node.get("attributes", [])
        attrs = {raw[i]: raw[i + 1] for i in range(0, len(raw) - 1, 2)}
        kind = (
            "canvas"
            if node["nodeName"] == "CANVAS"
            else "range"
            if node["nodeName"] == "INPUT" and attrs.get("type", "").lower() == "range"
            else "slider"
            if attrs.get("role", "").lower() == "slider"
            else ""
        )
        if not kind:
            raise NotAllowed("That target is not a canvas or native/ARIA slider.")
        try:
            box = await cdp.cdp_client.send.DOM.getBoxModel(
                params={"backendNodeId": self.backend_node_id}, session_id=cdp.session_id
            )
        except RuntimeError:
            raise NotAllowed("The gesture control's geometry could not be verified.") from None
        return kind, box["model"]["border"]
