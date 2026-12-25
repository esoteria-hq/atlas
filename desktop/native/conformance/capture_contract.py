"""Validate the native capture reply against the shared helper contract."""

import base64
from typing import Any, cast

NO_IMAGE_REASONS = (
    "secure_input",
    "blocked_app",
    "private_window",
    "unchecked_browser",
    "no_window",
    "screen_recording_denied",
    "capture_failed",
)


def is_bounds(value: Any) -> bool:
    """A window's place on screen: x, y, width and height in points, the size above zero."""
    if not isinstance(value, dict):
        return False
    fields = cast(dict[str, Any], value)
    numbers = [fields.get(name) for name in ("x", "y", "width", "height")]
    if not all(isinstance(n, int | float) and not isinstance(n, bool) for n in numbers):
        return False
    return fields["width"] > 0 and fields["height"] > 0


def is_capture(reply: dict[str, Any]) -> bool:
    """What's in front, with exactly one of a JPEG `image` (with the window's `bounds`) or a known
    `no_image` reason."""
    if reply.get("ok") is not True:
        return reply in (
            {"ok": False, "error": "no_frontmost_app"},
            {"ok": False, "error": "target_changed"},
        )
    if not isinstance(reply.get("app"), str) or not isinstance(reply.get("pid"), int):
        return False
    optional = ("bundle_id", "title", "url", "selection", "target", "selection_target")
    if any(
        name in reply and not (isinstance(reply[name], str) and reply[name]) for name in optional
    ):
        return False
    if "url" in reply and not reply["url"].startswith(("http://", "https://")):
        return False
    if ("image" in reply) == ("no_image" in reply):
        return False
    if "window_id" in reply and (
        "image" not in reply
        or type(reply["window_id"]) is not int
        or not 0 < reply["window_id"] <= 0xFFFF_FFFF
    ):
        return False
    if "no_image" in reply:
        if reply["no_image"] in ("private_window", "unchecked_browser") and any(
            name in reply for name in ("title", "url", "selection", "target", "selection_target")
        ):
            return False
        return reply["no_image"] in NO_IMAGE_REASONS and "bounds" not in reply
    if not is_bounds(reply.get("bounds")):
        return False
    image: Any = reply["image"]
    if not isinstance(image, dict):
        return False
    fields = cast(dict[str, Any], image)
    data = fields.get("data")
    if fields.get("media_type") != "image/jpeg" or not isinstance(data, str):
        return False
    try:
        return base64.b64decode(data, validate=True)[:2] == b"\xff\xd8"
    except ValueError:
        return False
