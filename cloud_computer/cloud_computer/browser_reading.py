"""Guarded page reading, element searches, dropdown reads and rendered page exports."""

import asyncio
import base64
import json
from collections.abc import Awaitable, Callable, Iterable, Mapping
from typing import cast
from urllib.parse import urlsplit

from browser_use.actor.page import Page as TargetPage
from browser_use.browser.events import GetDropdownOptionsEvent
from browser_use.dom.markdown_extractor import (  # pyright: ignore[reportMissingTypeStubs] - browser_use ships no type stubs
    chunk_markdown_by_structure,
    extract_clean_markdown,
)
from browser_use.dom.views import (  # pyright: ignore[reportMissingTypeStubs] - browser_use ships no type stubs
    EnhancedDOMTreeNode,
)
from browser_use.tools.service import (  # pyright: ignore[reportMissingTypeStubs] - browser_use ships no type stubs
    _build_find_elements_js,  # pyright: ignore[reportPrivateUsage] - browser_use's own find script, reused as it is
    _build_search_page_js,  # pyright: ignore[reportPrivateUsage] - browser_use's own search script, reused as it is
    _format_find_results,  # pyright: ignore[reportPrivateUsage, reportUnknownVariableType] - browser_use's own formatter, which leaves its input untyped
    _format_search_results,  # pyright: ignore[reportPrivateUsage, reportUnknownVariableType] - browser_use's own formatter, which leaves its input untyped
)

from cloud_computer import held_fills
from cloud_computer.browser_errors import ElementGone, NotAllowed, PageStuck, RepTookOver
from cloud_computer.browser_forms import Edit, Feedback
from cloud_computer.browser_images import JPEG_QUALITY, numbered_image, whole_page_image
from cloud_computer.browser_page_view import SecretField, page_scroll
from cloud_computer.browser_pixels import STATE, VERIFIED, Frame
from cloud_computer.browser_references import References
from cloud_computer.browser_startup import ReadySession as BrowserSession
from cloud_computer.challenges import DETECT, challenge_in
from cloud_computer.contracts import Challenge, HiddenInstructions, Page, PageText, Picture
from cloud_computer.credential_fields import HOLDS
from cloud_computer.credentials import refuse_filled_credentials, within
from cloud_computer.page_calls import evaluate, visible_formatting
from cloud_computer.page_scripts import called
from cloud_computer.visual_target import VisualTarget

_READ_CHARS = 30000
_SELECTOR_PARSES = called("selectorParses", "reading.js")
_HIDDEN_INSTRUCTIONS = called("detectHiddenInstructions", "hidden_instructions.js")


async def _hidden_instructions_count(page: TargetPage) -> int:
    try:
        count = int(await evaluate(page, _HIDDEN_INSTRUCTIONS))
    except Exception:  # noqa: BLE001 - a blank or navigating page may have no scannable DOM
        return 0
    return count if count > 0 else 0


async def _challenge_on(page: TargetPage) -> Challenge | None:
    try:
        return challenge_in(await evaluate(page, DETECT))
    except Exception:  # noqa: BLE001 - a blank or navigating page may have no scannable DOM
        return None


def _hidden_instructions(url: str, count: int) -> HiddenInstructions | None:
    if count <= 0:
        return None
    site = (urlsplit(url).hostname or url).lower()[:255]
    return HiddenInstructions(site=site, count=count)


def _find_script(selector: str, attributes: list[str] | None, most: int) -> str:
    """browser-use's find_elements for `selector`, never answering a hidden input. The selector
    is parsed alone first, so a group it closes early can't break out of the `:is()` around it;
    the hidden-input exclusion goes before it, so a comment it leaves open at its end can't
    swallow the exclusion."""
    found = _build_find_elements_js(
        selector=f":not(input[type=hidden i]):is({selector})",
        attributes=attributes,
        max_results=most,
        include_text=True,
    )
    return (
        f"(() => ({_SELECTOR_PARSES})({json.dumps(selector)}) ? {found}"
        " : {error: 'Invalid CSS selector.'})()"
    )


def _without_values(
    nodes: dict[int, EnhancedDOMTreeNode],
    typed_in: Mapping[str, frozenset[int]],
    held: set[str],
) -> None:
    """browser-use shows an input's value unless its type or autocomplete says it is private."""
    for node in nodes.values():
        name = node.ax_node.name if node.ax_node else None
        if name and node.ax_node and any(value and value in name for value in held):
            node.ax_node.name = None
        if node.backend_node_id not in typed_in.get(str(node.target_id), frozenset()):
            continue
        if node.attributes:
            node.attributes.pop("value", None)
        _without_properties(node, {"value", "valuetext"})
        options = list(node.children) if node.tag_name == "select" else []
        while options:
            option = options.pop()
            _without_properties(option, {"selected"})
            options.extend(option.children)


async def secret_fields(
    session: BrowserSession, nodes: Iterable[EnhancedDOMTreeNode]
) -> dict[tuple[str, int], SecretField]:
    """Each of `nodes` that is a secret field (a password or payment field, or one a private fill
    typed in) and whether it holds anything, asked of the page as a flag (`HOLDS`): its value
    never leaves the page."""
    fields = [node for node in nodes if node.tag_name in ("input", "textarea")]
    states = await asyncio.gather(*(_secret(session, node) for node in fields))
    return {
        (str(node.target_id), node.backend_node_id): state
        for node, state in zip(fields, states, strict=True)
        if state is not None
    }


async def _secret(session: BrowserSession, node: EnhancedDOMTreeNode) -> SecretField | None:
    own = node.backend_node_id in session.held_fills.typed_in(str(node.target_id))
    try:
        cdp = await session.cdp_client_for_node(node)
        send = cdp.cdp_client.send
        resolved = await send.DOM.resolveNode(
            params={"backendNodeId": node.backend_node_id}, session_id=cdp.session_id
        )
        element = resolved["object"]["objectId"]  # pyright: ignore[reportTypedDictNotRequiredAccess] - a resolved node always carries its object id
        try:
            called = await send.Runtime.callFunctionOn(
                params={
                    "functionDeclaration": HOLDS,
                    "objectId": element,
                    "arguments": [{"value": own}],
                    "returnByValue": True,
                },
                session_id=cdp.session_id,
            )
        finally:
            await send.Runtime.releaseObject(
                params={"objectId": element}, session_id=cdp.session_id
            )
        said = called["result"].get("value")
    except Exception:  # noqa: BLE001 - an element the page replaced since the snapshot
        said = None
    if said in ("filled", "empty"):
        return cast(SecretField, said)
    secret = own or (node.attributes or {}).get("type", "").lower() == "password"
    return "unread" if said != "plain" and secret else None


def _without_properties(node: EnhancedDOMTreeNode, names: set[str]) -> None:
    if node.ax_node and node.ax_node.properties:
        node.ax_node.properties = [
            each for each in node.ax_node.properties if each.name not in names
        ]


class Reading:
    def __init__(
        self,
        session: BrowserSession,
        give_up_after: float,
        off_parked_tabs: Callable[[BrowserSession], Awaitable[None]],
        answering_tab: Callable[[BrowserSession], Awaitable[str | None]],
        element: Callable[[BrowserSession, int], Awaitable[EnhancedDOMTreeNode]],
        dispatched: Callable[[BrowserSession, object], Awaitable[object]],
        references: References,
    ) -> None:
        self._session = session
        self._give_up_after = give_up_after
        self._off_parked_tabs = off_parked_tabs
        self._answering_tab = answering_tab
        self._element = element
        self._dispatched = dispatched
        self._references = references

    def _started(self) -> BrowserSession:
        return self._session

    async def pixel_frame(self) -> Frame:
        session = self._started()
        await self._off_parked_tabs(session)
        page = await session.must_get_current_page()
        try:
            async with within(self._give_up_after):
                await self._pixel_guard(page)
                state = await evaluate(page, STATE)
                jpeg = await page.screenshot(format="jpeg", quality=JPEG_QUALITY)
                await self._pixel_guard(page)
                if state != await evaluate(page, STATE):
                    raise ElementGone("The viewport changed during capture. Observe it again.")
                return Frame(str(session.agent_focus_target_id), state, jpeg)
        except TimeoutError:
            raise PageStuck("The browser did not answer in time. Observe it again.") from None

    async def _pixel_guard(self, page: TargetPage) -> None:
        """A sign-in page is the user's, but a challenge is observed so Atlas can try it first
        (`docs/adr/2026-10-29-captchas-are-attempted-before-take-over.md`)."""
        await refuse_filled_credentials(page, strict_shadow=True, give_up_after=self._give_up_after)
        if await evaluate(page, VERIFIED) != "yes":
            raise RepTookOver("A sign-in page requires Take over and explicit Hand back.")

    async def pixel_target(self, x: int, y: int) -> str:
        session = self._started()
        return await (await VisualTarget.at(session, x, y)).evidence(session)

    async def summary(self, edit: Edit | None = None) -> Page:
        """One protected DOM observation, including visible formatting and challenges."""
        session = self._started()
        current = await session.get_current_page()
        if current is not None:
            await refuse_filled_credentials(
                current, give_up_after=self._give_up_after, admit_own_fills=True
            )
        state = await session.get_browser_state_summary(include_screenshot=False)
        if current is not None and state.dom_state and (held := held_fills.of(current)):
            target_id = str(getattr(current, "_target_id", ""))
            _without_values(
                state.dom_state.selector_map, held.typed_in_by_target(target_id), held.values()
            )
        text = (
            self._references.view(
                state.dom_state._root,  # pyright: ignore[reportPrivateUsage] - browser_use's serializer keeps its captured tree under this name
                state.dom_state.selector_map,
                secrets=await secret_fields(session, state.dom_state.selector_map.values()),
            )
            if state.dom_state
            else ""
        )
        if scroll := page_scroll(state.page_info):
            text = f"{scroll}\n{text}"
        outcome = await edit.observed(session) if edit else Feedback()
        hidden_count = 0
        if current is not None:
            text += await visible_formatting(current)
            hidden_count = await _hidden_instructions_count(current)
            await refuse_filled_credentials(
                current, give_up_after=self._give_up_after, admit_own_fills=True
            )
        page = await session.get_current_page()
        url, title = (
            (await page.get_url(), await page.get_title()) if page else (state.url, state.title)
        )
        challenge = challenge_in(await evaluate(page, DETECT)) if page else None
        return Page(
            url=url,
            title=title,
            snapshot=text,
            challenge=challenge,
            hidden_instructions=_hidden_instructions(url, hidden_count),
            input=outcome.input,
            control=outcome.control,
        )

    async def read(self, start: int = 0) -> PageText:
        """The page in front as clean Markdown with its links, made by browser-use's own reader,
        behind the same privacy check as a picture."""
        session = self._started()
        try:
            async with within(self._give_up_after * 2):
                await self._off_parked_tabs(session)
                await self._answering_tab(session)
                page = await session.must_get_current_page()
                await refuse_filled_credentials(
                    page, give_up_after=self._give_up_after, admit_own_fills=True
                )
                markdown, _ = await extract_clean_markdown(
                    browser_session=session, extract_links=True
                )
                hidden_count = await _hidden_instructions_count(page)
                challenge = await _challenge_on(page)
                await refuse_filled_credentials(
                    page, give_up_after=self._give_up_after, admit_own_fills=True
                )
                url, title = await page.get_url(), await page.get_title()
            hidden = _hidden_instructions(url, hidden_count)
            # browser-use's own chunker, as its extract action reads a long page.
            chunks = chunk_markdown_by_structure(
                markdown, max_chunk_chars=_READ_CHARS, start_from_char=start
            )
            if not chunks:
                return PageText(
                    url=url,
                    title=title,
                    markdown="",
                    challenge=challenge,
                    hidden_instructions=hidden,
                )
            chunk = chunks[0]
            return PageText(
                url=url,
                title=title,
                markdown=(chunk.overlap_prefix + "\n" if chunk.overlap_prefix else "")
                + chunk.content,
                chunk=chunk.chunk_index + 1,
                chunks=chunk.total_chunks,
                next_start=chunk.char_offset_end if chunk.has_more else None,
                challenge=challenge,
                hidden_instructions=hidden,
            )
        except TimeoutError:
            raise PageStuck("The page didn't finish being read in time.") from None

    async def search(
        self,
        pattern: str,
        *,
        regex: bool = False,
        case_sensitive: bool = False,
        scope: str | None = None,
        most: int = 25,
    ) -> str:
        """Every place `pattern` appears in the page in front, with the words around it:
        browser-use's search_page, its own script and wording, behind the privacy check."""
        script = _build_search_page_js(
            pattern=pattern,
            regex=regex,
            case_sensitive=case_sensitive,
            context_chars=150,
            css_scope=scope,
            max_results=most,
        )
        data = await self._page_script(script)
        return str(_format_search_results(data, pattern))

    async def find(self, selector: str, attributes: list[str] | None, most: int = 50) -> str:
        """The elements a CSS selector finds in the page in front, with their text and the
        attributes asked for: browser-use's find_elements, behind the privacy check. Nothing
        when it finds none."""
        data = await self._page_script(_find_script(selector, attributes, most))
        return str(_format_find_results(data, selector)) if data.get("total") else ""

    async def _page_script(self, script: str) -> dict[str, object]:
        session = self._started()
        try:
            async with within(self._give_up_after):
                await self._off_parked_tabs(session)
                await self._answering_tab(session)
                page = await session.must_get_current_page()
                await refuse_filled_credentials(
                    page, give_up_after=self._give_up_after, admit_own_fills=True
                )
                answered = await page._client.send.Runtime.evaluate(  # pyright: ignore[reportPrivateUsage] - browser_use's page keeps its CDP client private
                    params={"expression": script, "returnByValue": True, "awaitPromise": True},
                    session_id=await page.session_id,
                )
                await refuse_filled_credentials(
                    page, give_up_after=self._give_up_after, admit_own_fills=True
                )
        except TimeoutError:
            raise PageStuck("The page didn't answer the search in time.") from None
        data = answered.get("result", {}).get("value")
        if answered.get("exceptionDetails") or not isinstance(data, dict):
            raise NotAllowed(
                "That search couldn't run on this page; check the pattern or selector."
            )
        found = cast(dict[str, object], data)
        if found.get("error"):
            raise NotAllowed(str(found["error"]))
        return found

    async def options(self, ref: int) -> str:
        """Every option of the dropdown or menu numbered `ref`: browser-use's dropdown_options.
        A read: the page isn't read again after it, behind the privacy check as any read."""
        session = self._started()
        try:
            async with within(self._give_up_after):
                await self._off_parked_tabs(session)
                await self._answering_tab(session)
                page = await session.must_get_current_page()
                await refuse_filled_credentials(
                    page, give_up_after=self._give_up_after, admit_own_fills=True
                )
                node = await self._element(session, ref)
                listed = await self._dispatched(session, GetDropdownOptionsEvent(node=node))
                await refuse_filled_credentials(
                    page, give_up_after=self._give_up_after, admit_own_fills=True
                )
        except TimeoutError:
            raise PageStuck("The list didn't answer in time.") from None
        answer = cast(dict[str, object], listed) if isinstance(listed, dict) else {}
        return str(answer.get("short_term_memory") or "")

    async def pdf(self, *, landscape: bool = False) -> bytes:
        """The page in front printed to a PDF as Chrome's Print to PDF makes it, behind the same
        privacy check as a picture."""
        session = self._started()
        try:
            async with within(self._give_up_after * 2):
                await self._off_parked_tabs(session)
                await self._answering_tab(session)
                page = await session.must_get_current_page()
                await refuse_filled_credentials(page, give_up_after=self._give_up_after)
                printed = await page._client.send.Page.printToPDF(  # pyright: ignore[reportPrivateUsage] - browser_use's page keeps its CDP client private
                    params={
                        "printBackground": True,
                        "landscape": landscape,
                        "preferCSSPageSize": True,
                        "displayHeaderFooter": True,
                        "marginTop": 0.5,
                        "marginBottom": 0.5,
                        "marginLeft": 0.4,
                        "marginRight": 0.4,
                    },
                    session_id=await page.session_id,
                )
                await refuse_filled_credentials(page, give_up_after=self._give_up_after)
                return base64.b64decode(printed["data"])
        except TimeoutError:
            raise PageStuck("The page didn't print in time, so Atlas gave up on its PDF.") from None

    async def picture(self, *, whole_page: bool = False, numbered: bool = False) -> Picture:
        """What the page in front looks like, as a JPEG of the screen, or with `whole_page` of all
        of it; `numbered` boxes each element Atlas can act on with the number ClickElement takes."""
        session = self._started()
        try:
            async with within(self._give_up_after):
                await self._off_parked_tabs(session)
                await self._answering_tab(session)
                page = await session.must_get_current_page()
                await refuse_filled_credentials(page, give_up_after=self._give_up_after)
                state = (
                    await session.get_browser_state_summary(include_screenshot=False)
                    if numbered
                    else None
                )
                jpeg = (
                    await whole_page_image(page)
                    if whole_page
                    else await page.screenshot(format="jpeg", quality=JPEG_QUALITY)
                )
                if state is not None:
                    jpeg = await numbered_image(
                        jpeg, self._references.capture(state.dom_state.selector_map), session
                    )
                await refuse_filled_credentials(page, give_up_after=self._give_up_after)
                return Picture(url=await page.get_url(), title=await page.get_title(), jpeg=jpeg)
        except TimeoutError:
            raise PageStuck(
                f"The page didn't draw within {self._give_up_after:.0f} seconds, so Atlas gave "
                "up on its picture."
            ) from None
