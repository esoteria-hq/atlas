"""One-use visual pointer operations, with checked targets and cancellation-safe release."""

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable
from typing import Protocol, cast

from browser_use.browser.events import ClickCoordinateEvent

from cloud_computer.browser_downloads import Transfers, click_result
from cloud_computer.browser_errors import (
    BrowserRefusal,
    ElementGone,
    MustPropose,
    PageStuck,
    RepTookOver,
)
from cloud_computer.browser_new_tabs import observe_tabs
from cloud_computer.browser_pixels import Pixels
from cloud_computer.browser_startup import ReadySession
from cloud_computer.challenges import Attempt
from cloud_computer.contracts import (
    BrowserGestureRequest,
    BrowserPixelRequest,
    DownloadOutcome,
    Page,
    Tab,
)
from cloud_computer.gesture_target import GestureTarget
from cloud_computer.pointer_events import Pointer, click_sequence
from cloud_computer.visual_target import VisualTarget


class Act(Protocol):
    def __call__(
        self, action: Callable[[ReadySession], Awaitable[None]], *, attempt: Attempt
    ) -> Awaitable[Page]: ...


class VisualInputs:
    def __init__(
        self,
        pixels: Pixels,
        transfers: Transfers,
        act: Act,
        dispatch: Callable[[ReadySession, object], Awaitable[object]],
        parked: Callable[[], set[str]],
        control_epoch: Callable[[], int],
    ) -> None:
        self._pixels, self._transfers = pixels, transfers
        self._run, self._dispatch = act, dispatch
        self._parked, self._control_epoch = parked, control_epoch

    async def _act(
        self, action: Callable[[ReadySession], Awaitable[None]], *, attempt: Attempt
    ) -> Page:
        try:
            return await self._run(action, attempt=attempt)
        finally:
            # Even a lost initial hover reply consumes this input attempt's authority.
            self._pixels.clear()

    async def click(
        self, request: BrowserPixelRequest, fence: int, validate: Callable[[], None]
    ) -> Page:
        """Consume one checked visual receipt, dispatch once and observe page/tab/transfer outcomes.

        Rich pointer variants retain original node identity through each press. Scope/control
        checks precede input; release drains even when the caller is cancelled repeatedly.
        """
        before = {row.id for row in self._transfers.status().downloads if row.state == "completed"}
        downloads: list[DownloadOutcome] = []
        new_tabs: list[Tab] = []
        tab_notice: str | None = None
        epoch = self._control_epoch()

        def authority() -> None:
            validate()
            if self._control_epoch() != epoch:
                raise RepTookOver("The user took control. Hand back before browser input.")

        async def checked() -> None:
            evidence = await self._pixels.evidence(
                request.observation_id,
                request.x,
                request.y,
                fence,
                mode=request.mode,
                modifiers=request.modifiers,
                hold_ms=request.hold_ms,
            )
            if not request.expected_evidence or evidence["digest"] != request.expected_evidence:
                raise ElementGone("Check this pixel target's scope again before clicking.")
            context = cast(dict[str, object], evidence["context"])
            if request.mode != "hover" and context["sends"] is True:
                raise MustPropose(
                    "Clicking there would press a button that sends or changes something for "
                    "someone else: propose it with ProposeElementClick, so the user approves it "
                    "first."
                )
            authority()

        async def click(session: ReadySession) -> None:
            nonlocal tab_notice
            authority()
            target = await VisualTarget.at(session, request.x, request.y)
            async with observe_tabs(session, target, authority) as opened:
                await checked()
                if request.mode == "click" and not request.modifiers:
                    cdp = await session.get_or_create_cdp_session(focus=False)
                    await Pointer(cdp.cdp_client, cdp.session_id, request.x, request.y).glide(
                        request.x, request.y
                    )
                    await target.check(session, request.x, request.y)
                    authority()
                    self._pixels.clear()
                    downloads.extend(
                        await click_result(
                            session,
                            ClickCoordinateEvent(
                                coordinate_x=request.x, coordinate_y=request.y, force=False
                            ),
                            self._dispatch,
                            self._transfers,
                        )
                    )
                else:
                    await self._pointer(session, target, request, checked, authority)
                if request.mode != "hover":
                    related, tab_notice = await opened.follow(
                        session, self._parked(), self._dispatch
                    )
                    new_tabs.extend(related)

        page = await self._act(click, attempt="pointer" if request.mode != "hover" else None)
        return page.model_copy(
            update={
                "download_updates": self._transfers.completed_after(before, downloads),
                "new_tabs": new_tabs,
                "tab_notice": tab_notice,
            }
        )

    async def _pointer(
        self,
        session: ReadySession,
        target: VisualTarget,
        request: BrowserPixelRequest,
        checked: Callable[[], Awaitable[None]],
        authority: Callable[[], None],
    ) -> None:
        cdp = await session.get_or_create_cdp_session(focus=False)
        semantic = await target.evidence(session)
        pointer = Pointer(cdp.cdp_client, cdp.session_id, request.x, request.y, request.modifiers)

        async def check(count: int) -> None:
            await target.check(session, request.x, request.y)
            if await target.evidence(session) != semantic:
                raise ElementGone("The visual target's action changed; inspect before continuing.")
            if count == 1:
                await checked()
                self._pixels.clear()
            authority()

        if request.mode == "hover":
            self._pixels.clear()
        await click_sequence(
            pointer,
            request.x,
            request.y,
            request.mode,
            check,
            hold=(request.hold_ms or 0) / 1000,
            still=authority,
        )

    async def evidence(
        self, session: ReadySession, request: BrowserGestureRequest, fence: int
    ) -> dict[str, object]:
        """Check all path points, source control semantics and the original visual receipt."""
        self._pixels.current(request.observation_id, (fence, self._control_epoch()))
        root = await GestureTarget.at(session, request.path)
        semantic = await root.gesture_state(session)
        await root.check_path(session, request.path)
        evidence = await self._pixels.path_evidence(
            request.observation_id, request.path, request.duration, fence
        )
        context = cast(dict[str, object], evidence["context"])
        control = json.loads(await root.evidence(session))
        context.update({key: control[key] for key in ("url", "title", "tag", "label")})
        context["control"] = control
        context["gesture"] = json.loads(semantic)
        await root.check_path(session, request.path)
        if await root.gesture_state(session) != semantic:
            raise ElementGone("The gesture control changed while checking its scope.")
        return {
            "context": context,
            "digest": hashlib.sha256(json.dumps(context, sort_keys=True).encode()).hexdigest(),
        }

    async def drag(
        self, request: BrowserGestureRequest, fence: int, validate: Callable[[], None]
    ) -> Page:
        """Consume one complete checked path and release before any outcome/cancellation returns.

        Picture checks precede pressing; expected canvas/slider updates may then change pixels.
        Every subsequent point retains its root/document, privacy, semantics and authority.
        Partial or lost effects require inspection, never automatic replay.
        """
        epoch = self._control_epoch()
        before = {row.id for row in self._transfers.status().downloads if row.state == "completed"}

        def authority() -> None:
            validate()
            if self._control_epoch() != epoch:
                raise RepTookOver("The user took control. Hand back before browser input.")

        async def checked(session: ReadySession) -> dict[str, object]:
            evidence = await self.evidence(session, request, fence)
            if not request.expected_evidence or request.expected_evidence != evidence["digest"]:
                raise ElementGone("Check this exact visual path's scope before dragging.")
            authority()
            return cast(dict[str, object], evidence["context"])

        async def drag(session: ReadySession) -> None:
            first = request.path[0]
            context = await checked(session)
            root = await GestureTarget.at(session, request.path)
            semantic = await root.gesture_state(session)
            cdp = await session.get_or_create_cdp_session(focus=False)
            pointer = Pointer(cdp.cdp_client, cdp.session_id, first.x, first.y)
            authority()
            await pointer.glide(first.x, first.y)
            if json.loads(semantic)["kind"] != "range":
                context = await checked(session)
            await root.check_path(session, request.path)
            if (
                await root.gesture_state(session) != semantic
                or json.loads(await root.evidence(session)) != context["control"]
            ):
                raise ElementGone("The gesture control changed before pressing; observe again.")
            authority()
            self._pixels.consume(request.observation_id, str(context["visual_digest"]), fence)
            try:
                async with pointer.held("left"):
                    for point in request.path[1:]:
                        await asyncio.sleep(request.duration / (len(request.path) - 1))
                        await root.check(session, point.x, point.y)
                        if await root.gesture_state(session) != semantic:
                            raise ElementGone("The gesture control's action changed during input.")
                        authority()
                        await pointer.move(point.x, point.y)
            except BrowserRefusal:
                raise PageStuck(
                    "The gesture stopped after input. Inspect its partial outcome."
                ) from None

        page = await self._act(drag, attempt="pointer")
        return page.model_copy(
            update={"download_updates": self._transfers.completed_after(before, [])}
        )
