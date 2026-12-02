"""Page-sized and numbered screenshots rendered through the browser driver."""

import base64

from browser_use.actor.page import Page as TargetPage
from browser_use.browser.python_highlights import (
    create_highlighted_screenshot_async,  # pyright: ignore[reportUnknownVariableType] - browser_use leaves its CDP session argument untyped
)
from browser_use.dom.views import (  # pyright: ignore[reportMissingTypeStubs] - browser_use ships no type stubs
    EnhancedDOMTreeNode,
)
from cdp_use.cdp.page import CaptureScreenshotParameters

from cloud_computer.browser_startup import ReadySession as BrowserSession
from cloud_computer.contracts import CropBounds

# Words and charts remain readable at a fraction of a PNG's size.
JPEG_QUALITY = 70
# Chrome draws at most 16384 pixels in one capture.
_TALLEST = 16384


async def whole_page_image(page: TargetPage) -> str:
    """The page in front, all of it, as a base64 JPEG: its full laid-out size, captured beyond
    the window the way browser-use and Playwright take a full-page screenshot."""
    session_id = await page.session_id
    client = page._client  # pyright: ignore[reportPrivateUsage] - browser_use's page keeps its CDP client private
    size = (await client.send.Page.getLayoutMetrics(session_id=session_id))["cssContentSize"]
    params: CaptureScreenshotParameters = {
        "format": "jpeg",
        "quality": JPEG_QUALITY,
        "clip": {
            "x": 0,
            "y": 0,
            "width": max(1, int(size["width"])),
            "height": max(1, min(int(size["height"]), _TALLEST)),
            "scale": 1,
        },
        "captureBeyondViewport": True,
    }
    shot = await client.send.Page.captureScreenshot(params=params, session_id=session_id)
    return shot["data"]


async def numbered_image(
    jpeg: str, elements: dict[int, EnhancedDOMTreeNode], session: BrowserSession
) -> str:
    """`jpeg` with each element of `elements` in a box with its number, drawn by browser-use's
    own highlighter (its vision mode), back as a base64 JPEG."""
    import io

    from PIL import Image

    cdp = await session.get_or_create_cdp_session(focus=False)
    drawn = await create_highlighted_screenshot_async(jpeg, elements, cdp)
    with Image.open(io.BytesIO(base64.b64decode(drawn))) as image:
        out = io.BytesIO()
        image.convert("RGB").save(out, format="JPEG", quality=JPEG_QUALITY)
    return base64.b64encode(out.getvalue()).decode()


def crop_image(jpeg: str, bounds: CropBounds) -> str:
    """Keep the original unscaled viewport pixel mapping in a bounded transient JPEG."""
    import io

    from PIL import Image

    with Image.open(io.BytesIO(base64.b64decode(jpeg))) as image:
        cut = image.crop((bounds.x, bounds.y, bounds.x + bounds.width, bounds.y + bounds.height))
        out = io.BytesIO()
        cut.convert("RGB").save(out, format="JPEG", quality=JPEG_QUALITY)
    return base64.b64encode(out.getvalue()).decode()
