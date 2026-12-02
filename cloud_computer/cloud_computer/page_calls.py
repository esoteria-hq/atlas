"""Calls into a page in the browser: a script run in it, a function called on one of its
elements, and waiting for it to finish loading. browser-use is imported for its types alone:
`browser` sets its switches before it loads."""

from __future__ import annotations

import asyncio
import contextlib
import json
from typing import TYPE_CHECKING

from cloud_computer.browser_errors import ElementGone

if TYPE_CHECKING:
    from browser_use import BrowserSession
    from browser_use.actor.page import Page as TargetPage


async def evaluate(page: TargetPage, script: str, *args: str) -> str:
    """`script` run in the page; browser-use leaves its extra arguments untyped."""
    return await page.evaluate(script, *args)  # pyright: ignore[reportUnknownMemberType] - browser_use leaves its extra arguments untyped


async def visible_formatting(page: TargetPage) -> str:
    """Bounded main-document text decorations; audit privacy before and after capturing it."""
    raw = await evaluate(
        page,
        """() => {
          const texts = new Set();
          for (const node of document.querySelectorAll('*')) {
            const style = getComputedStyle(node);
            if (!node.checkVisibility({checkOpacity: true, checkVisibilityCSS: true}) ||
                !style.textDecorationLine.includes('line-through')) continue;
            const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
            let text = '', leaf;
            while ((leaf = walker.nextNode())) {
              if (leaf.parentElement?.checkVisibility(
                  {checkOpacity: true, checkVisibilityCSS: true})) text += leaf.textContent;
              if (text.length > 200) break;
            }
            text = text.trim().replace(/\\s+/g, ' ');
            if (text && text.length <= 200) texts.add(text);
            if (texts.size > 40) break;
          }
          return JSON.stringify([...texts]);
        }""",
    )
    texts: list[str] = json.loads(raw)
    if not texts:
        return ""
    notes = ["strikethrough: " + json.dumps(text, ensure_ascii=False) for text in texts[:40]]
    if len(texts) > 40:
        notes.append("Additional strikethrough text omitted.")
    return "\n\nVisible text formatting on the main page:\n" + "\n".join(notes)


# What a call on an element answers when the page no longer holds it.
_GONE = "\u0000atlas-element-gone"


async def call_on(session: BrowserSession, backend_node_id: int, function: str, *args: str) -> str:
    """`function` (a JS function declaration) called on one element of the page in front, `this`
    bound to it. Chrome finds an element by its node id only once the document was asked for on
    the same connection, which browser-use's own element handle skips."""
    cdp = await session.get_or_create_cdp_session(focus=False)
    send, on = cdp.cdp_client.send, cdp.session_id
    await send.DOM.getDocument(params={"depth": 0}, session_id=on)
    try:
        node = await send.DOM.resolveNode(params={"backendNodeId": backend_node_id}, session_id=on)
    except RuntimeError as error:
        # The page removed or replaced the element since it was read (D02: HTTP 500).
        if "node" in str(error).lower():
            raise ElementGone(
                "That element isn't on the page any more: read the page again with "
                "ReadPageElements."
            ) from error
        raise
    called = await send.Runtime.callFunctionOn(
        params={
            # An element the page took out (a re-render, a replaced document) is gone too.
            "functionDeclaration": "function(...given) { return this.isConnected ? ("
            + function
            + ").apply(this, given) : "
            + json.dumps(_GONE)
            + "; }",
            "objectId": node["object"]["objectId"],  # pyright: ignore[reportTypedDictNotRequiredAccess] - a resolved node always carries its object id
            "arguments": [{"value": each} for each in args],
            "returnByValue": True,
            "awaitPromise": True,
        },
        session_id=on,
    )
    value = str(called["result"].get("value", ""))
    if value == _GONE:
        raise ElementGone(
            "That element isn't on the page any more: read the page again with ReadPageElements."
        )
    return value


async def loaded(page: TargetPage) -> None:
    """Return once the page has finished loading what the click started (a click that opens
    another page may unload this one first)."""
    await asyncio.sleep(0.5)
    while True:
        with contextlib.suppress(Exception):  # a page between documents answers nothing yet
            if await evaluate(page, "() => document.readyState") == "complete":
                return
        await asyncio.sleep(0.25)
