"""Short-lived, one-use browser observations bind pixel input to unchanged visual state."""

import asyncio
import hashlib
import json
import time
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from cloud_computer.browser_errors import ElementGone, NotAllowed
from cloud_computer.browser_images import crop_image
from cloud_computer.contracts import BrowserCrop, BrowserObservation, CropBounds, PixelPoint
from cloud_computer.credentials import SIGN_IN_SHOWN

VERIFIED = (
    """() => {
 if (("""
    + SIGN_IN_SHOWN
    + r""")() !== 'no') return 'no';
 if (/sign[ -]?in|log[ -]?in|authenticate/i.test(document.title)) return 'no';
 function verify(root) {
   for (const element of root.querySelectorAll('*')) {
     if (element.getClientRects().length && /(^|\s)username(\s|$)/i.test(
       element.getAttribute('autocomplete') || '')) return false;
     if (element.shadowRoot && !verify(element.shadowRoot)) return false;
   }
   return true;
 }
 return verify(document) ? 'yes' : 'no';
}"""
)

STATE = """() => JSON.stringify({url: location.href, title: document.title,
 document: performance.timeOrigin, width: innerWidth, height: innerHeight,
 x: scrollX, y: scrollY, scale: devicePixelRatio,
 visualScale: visualViewport.scale, visualX: visualViewport.offsetLeft,
 visualY: visualViewport.offsetTop})"""


AT_POINT = """(point) => {
 const {x,y} = JSON.parse(point);
 let element = document.elementFromPoint(x,y);
 while (element && element.shadowRoot) {
   const inner = element.shadowRoot.elementFromPoint(x,y);
   if (!inner || inner === element) break;
   element = inner;
 }
 return !element || element.tagName === 'IFRAME' ? null : element;
}"""


@dataclass(frozen=True)
class Frame:
    target: str
    state: str
    jpeg: str

    @property
    def digest(self) -> str:
        return hashlib.sha256((self.target + self.state + self.jpeg).encode()).hexdigest()


@dataclass(frozen=True)
class Observation:
    id: str
    digest: str
    authority: tuple[int, int]
    expires: float
    width: int
    height: int


class Pixels:
    def __init__(
        self,
        capture: Callable[[], Awaitable[Frame]],
        target: Callable[[int, int], Awaitable[str]],
        control_epoch: Callable[[], int],
    ) -> None:
        self._observation: Observation | None = None
        self._capture = capture
        self._target = target
        self._control_epoch = control_epoch

    def clear(self) -> None:
        self._observation = None

    async def observe(self, fence: int) -> BrowserObservation:
        """Capture a verified unchanged viewport, replacing the thirty-second one-use receipt."""
        self.clear()
        frame = await self._capture()
        if frame.digest != (await self._capture()).digest:
            raise ElementGone("The page is moving. Observe it again when it settles.")
        return self._remember(frame, (fence, self._control_epoch()))

    async def crop(self, id: str, bounds: CropBounds, fence: int) -> BrowserCrop:
        """Inspect a crop of the unchanged original viewport without consuming or renewing it."""
        frame = await self._capture()
        authority = (fence, self._control_epoch())
        self.validate(id, bounds.x, bounds.y, authority, frame)
        self.validate(
            id, bounds.x + bounds.width - 1, bounds.y + bounds.height - 1, authority, frame
        )
        state = json.loads(frame.state)
        jpeg = await asyncio.to_thread(crop_image, frame.jpeg, bounds)
        self.validate(id, bounds.x, bounds.y, (fence, self._control_epoch()), await self._capture())
        return BrowserCrop(
            url=state["url"],
            title=state["title"],
            jpeg=jpeg,
            observation_id=id,
            width=state["width"],
            height=state["height"],
            crop=bounds,
        )

    async def evidence(
        self,
        id: str,
        x: int,
        y: int,
        fence: int,
        *,
        mode: str = "click",
        modifiers: Sequence[str] = (),
        hold_ms: int | None = None,
    ) -> dict[str, object]:
        """Validate the receipt and capture live target/form evidence between freshness checks."""
        frame = await self._capture()
        authority = (fence, self._control_epoch())
        digest = self.validate(id, x, y, authority, frame)
        raw = await self._target(x, y)
        if not raw:
            raise NotAllowed(
                "What is at that point can't be checked from the page (an embedded frame, or "
                "nothing). Act on it by number from ReadPageElements, which reads frames too, or "
                "ask the user to Take over."
            )
        self.validate(id, x, y, (fence, self._control_epoch()), await self._capture())
        context = {
            **json.loads(raw),
            "x": x,
            "y": y,
            "observation_id": id,
            "visual_digest": digest,
            "pointer": {"mode": mode, "modifiers": sorted(set(modifiers)), "hold_ms": hold_ms},
        }
        return {
            "context": context,
            "digest": hashlib.sha256(json.dumps(context).encode()).hexdigest(),
        }

    async def path_evidence(
        self, id: str, path: Sequence[PixelPoint], duration: float, fence: int
    ) -> dict[str, object]:
        """Bind a complete bounded path and both endpoint facts to one unchanged receipt."""
        frame = await self._capture()
        authority = (fence, self._control_epoch())
        for point in path:
            self.validate(id, point.x, point.y, authority, frame)
        source = await self._target(path[0].x, path[0].y)
        destination = await self._target(path[-1].x, path[-1].y)
        frame = await self._capture()
        for point in path:
            self.validate(id, point.x, point.y, (fence, self._control_epoch()), frame)
        context = {
            "source": json.loads(source),
            "target": json.loads(destination),
            "path": [point.model_dump() for point in path],
            "duration": duration,
            "observation_id": id,
            "visual_digest": frame.digest,
        }
        return {
            "context": context,
            "digest": hashlib.sha256(json.dumps(context).encode()).hexdigest(),
        }

    def current(self, id: str, authority: tuple[int, int]) -> Observation:
        observed = self._observation
        if (
            observed is None
            or observed.id != id
            or observed.authority != authority
            or time.monotonic() > observed.expires
        ):
            self.clear()
            raise ElementGone(
                "The browser observation expired or changed. Use LocatePageTarget again."
            )
        return observed

    def consume(self, id: str, digest: str, fence: int) -> None:
        """Consume the unchanged authority/expiry after the caller's final bound-target checks.

        This internal continuation never renews a receipt or certifies changed canvas pixels.
        Native range hover may change paint while its verified control/geometry remain fixed.
        """
        observed = self.current(id, (fence, self._control_epoch()))
        if observed.digest != digest:
            self.clear()
            raise ElementGone(
                "The browser observation expired or changed. Use LocatePageTarget again."
            )
        self.clear()

    def _remember(self, frame: Frame, authority: tuple[int, int]) -> BrowserObservation:
        state = json.loads(frame.state)
        if (state["scale"], state["visualScale"], state["visualX"], state["visualY"]) != (
            1,
            1,
            0,
            0,
        ):
            raise NotAllowed("Reset browser zoom before observing a pixel target.")
        width, height = int(state["width"]), int(state["height"])
        observation = Observation(
            uuid.uuid4().hex, frame.digest, authority, time.monotonic() + 30, width, height
        )
        self._observation = observation
        return BrowserObservation(
            url=state["url"],
            title=state["title"],
            jpeg=frame.jpeg,
            observation_id=observation.id,
            width=width,
            height=height,
        )

    def validate(self, id: str, x: int, y: int, authority: tuple[int, int], frame: Frame) -> str:
        """Refuse stale, superseded or off-screen targets; never keep raw screenshots."""
        observed = self.current(id, authority)
        if observed.digest != frame.digest:
            self.clear()
            raise ElementGone(
                "The browser observation expired or changed. Use LocatePageTarget again."
            )
        if x >= observed.width or y >= observed.height:
            raise NotAllowed("The pixel target is outside the observed viewport.")
        return observed.digest
