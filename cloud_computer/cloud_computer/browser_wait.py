"""Finite condition waits observe the original document without input or automatic reload."""

import asyncio
import json
import time
from typing import cast

from browser_use.dom.views import (  # pyright: ignore[reportMissingTypeStubs] - browser_use ships no type stubs
    EnhancedDOMTreeNode,
)

from cloud_computer.browser_conditions import DISABLED
from cloud_computer.browser_errors import ElementGone, NotAllowed
from cloud_computer.browser_startup import ReadySession
from cloud_computer.contracts import WaitOutcome
from cloud_computer.credentials import refuse_filled_credentials
from cloud_computer.page_calls import call_on, evaluate

_TEXT = r"""(wanted) => {
 let nodes=0, words='', omitted=false;
 function scan(root) {
   const walker=document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
   let leaf;
   while ((leaf=walker.nextNode())) {
     if (++nodes>20000 || words.length>200000) { omitted=true; return; }
     if (leaf.parentElement?.checkVisibility({opacityProperty:true,visibilityProperty:true}))
       words += ' '+leaf.textContent;
   }
   for (const element of root.querySelectorAll('*'))
     if (element.shadowRoot) scan(element.shadowRoot);
 }
 scan(document);
 const loading=document.readyState !== 'complete' ||
   [...document.querySelectorAll('[aria-busy="true"],[role="progressbar"]')].some(n=>n.checkVisibility());
 return JSON.stringify({matched:words.replace(/\s+/g,' ').includes(wanted), loading, omitted});
}"""

_ELEMENT = """function(state) {
 const visible=this.checkVisibility({opacityProperty:true,visibilityProperty:true});
 const disabled=(__DISABLED__)(this);
 const native=this instanceof HTMLInputElement && ['checkbox','radio'].includes(this.type);
 const aria=['checkbox','radio','switch'].includes(this.getAttribute('role'));
 const checked=native ? (this.indeterminate ? null : this.checked)
                      : this.getAttribute('aria-checked');
 if (['checked','unchecked'].includes(state) &&
     (!(native||aria) || ![true,false,'true','false'].includes(checked)))
   return JSON.stringify({unsupported:true});
 const states={visible,hidden:!visible,enabled:visible&&!disabled,disabled:visible&&disabled,
  checked:visible&&(checked===true||checked==='true'),
  unchecked:visible&&(checked===false||checked==='false')};
 return JSON.stringify({matched:states[state]===true,loading:document.readyState!=='complete'});
}""".replace("__DISABLED__", DISABLED)


async def wait_for(
    session: ReadySession,
    *,
    text: str | None,
    node: EnhancedDOMTreeNode | None,
    state: str,
    seconds: float,
) -> WaitOutcome:
    """Wait on a fixed document; task/control cancellation belongs to the caller's deadline.

    Text covers the main document and open roots with explicit frame/bound omissions.
    No field values or page text leave this predicate; the caller captures a protected page.
    """
    page = await session.must_get_current_page()
    await refuse_filled_credentials(page, admit_own_fills=True)
    target = session.agent_focus_target_id
    cdp = await session.get_or_create_cdp_session(focus=False)

    async def document() -> int:
        root = await cdp.cdp_client.send.DOM.getDocument(
            params={"depth": 0}, session_id=cdp.session_id
        )
        return root["root"]["backendNodeId"]

    original = await document()
    deadline = time.monotonic() + seconds
    while True:
        if session.agent_focus_target_id != target or await document() != original:
            raise ElementGone(
                "The wait's page changed; observe the new document before continuing."
            )
        raw = (
            await call_on(session, node.backend_node_id, _ELEMENT, state)
            if node is not None
            else await evaluate(page, _TEXT, text or "")
        )
        if session.agent_focus_target_id != target or await document() != original:
            raise ElementGone(
                "The wait's page changed; observe the new document before continuing."
            )
        result = cast(dict[str, object], json.loads(raw))
        if result.get("unsupported"):
            raise NotAllowed("This control has no definite supported checked state.")
        matched = result.get("matched") is True
        if matched or time.monotonic() >= deadline:
            return WaitOutcome(
                matched=matched,
                timed_out=not matched,
                loading=result.get("loading") is True,
                detail="Condition only; verify the requested outcome. Text scope: main document "
                "and open roots; frames omitted."
                + (" Text scan limit reached." if result.get("omitted") else ""),
            )
        await asyncio.sleep(min(0.1, max(0, deadline - time.monotonic())))
