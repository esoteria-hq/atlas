"""Offscreen visual preview for Canvases: renders a compiled Canvas in a hidden sandboxed desktop
window, inspects the captured PNG visually, and optionally saves it so Atlas can attach a
screenshot on request."""

import base64
import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field

from atlas.devices.devices import NotAnswered, Refused
from atlas.pictures import Picture
from atlas.store import canvas_images, canvas_values, canvases, published_files
from atlas.tools import canvas_sources
from atlas.tools.arguments import text
from atlas.tools.registry import (
    JsonObject,
    LookFailed,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)
from atlas.tools.tool_context import LookUnavailable

type Viewport = Literal["desktop", "narrow"]
type Theme = Literal["light", "dark"]

_VIEWPORTS: dict[Viewport, tuple[int, int]] = {
    "desktop": (1280, 800),
    "narrow": (420, 800),
}
_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')
_RENDER_TIMEOUT_S = 35.0
_CANVAS_LOOK = (
    "This is a rendered screenshot of an Atlas Canvas at {width}x{height} px in {theme} mode "
    "(full content height {content_height} px). Describe what is actually rendered on screen and "
    "flag concrete visual defects: overlapping or unreadable text, missing labels on nodes or "
    "data marks, clipped elements, awkward proportions, low contrast, cramped or unbalanced "
    "layout, or empty regions. "
)
_DEFAULT_QUESTION = (
    "Evaluate the visual layout, typography, contrast, clipping, and readability, and list any "
    "specific fixes needed."
)


class PreviewCanvasParams(BaseModel):
    canvas_id: str = Field(
        min_length=1,
        description="The Canvas, from WriteCanvas, EditCanvas, ReadCanvas, or ListCanvases.",
    )
    version: int | None = Field(
        default=None,
        ge=1,
        description="Version to render (omit for the newest compiled version).",
    )
    viewport: Viewport = Field(
        default="desktop",
        description="desktop (1280x800) for wide/side-pane review, or narrow (420x800).",
    )
    theme: Theme | None = Field(
        default=None,
        description="light or dark (omit to match the user's current Atlas theme).",
    )
    question: str | None = Field(
        default=None,
        description="Specific visual check to perform on the rendered image.",
    )
    save_image: bool = Field(
        default=False,
        description=(
            "Save the rendered PNG and return its image_file_id so it can be attached with "
            "SendToUser when the user explicitly asked for a screenshot."
        ),
    )


def _preview_name(title: str, viewport: Viewport) -> str:
    clean = _UNSAFE.sub(" ", title).strip(" .") or "Canvas"
    suffix = " narrow preview.png" if viewport == "narrow" else " preview.png"
    return clean[:100] + suffix


def _sources_payload(
    context: ToolContext, canvas_id: str, source_code: str
) -> dict[str, JsonObject]:
    try:
        declared = canvas_sources.declared(source_code)
    except canvas_sources.Refused:
        return {}
    if not declared:
        return {}
    stored = canvas_values.kept(context.database, canvas_id)
    out: dict[str, JsonObject] = {}
    for each in declared:
        kept = stored.get(each.id)
        if kept is not None and kept.declared == canvas_sources.declaration(each):
            out[each.id] = {"value": kept.value, "asOf": kept.as_of}
        else:
            out[each.id] = {"value": each.snapshot, "asOf": None}
    return out


def _pictures_payload(context: ToolContext, canvas_id: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for each in canvas_images.listed(context.database, canvas_id):
        held = canvas_images.content(context.database, canvas_id, each.name)
        if held is None:
            continue
        media_type, raw = held
        out[each.name] = f"data:{media_type};base64,{base64.b64encode(raw).decode()}"
    return out


def _resolve_target(
    args: JsonObject, context: ToolContext
) -> tuple[canvases.Canvas, canvases.Version] | str:
    found = canvases.find(context.database, text(args, "canvas_id") or "")
    if found is None:
        return tool_error("No Canvas has this canvas_id. List them with ListCanvases.")
    raw_version = args.get("version")
    version_num = raw_version if isinstance(raw_version, int) else None
    target = (
        found.current
        if version_num is None
        else canvases.version(context.database, found.id, version_num)
    )
    if target is None:
        return tool_error(
            "This Canvas has no compiled version to preview yet. Fix its compile errors first."
            if version_num is None
            else f"No compiled version {version_num} exists on this Canvas."
        )
    return found, target


@dataclass(frozen=True)
class _Rendered:
    data_b64: str
    width: int
    height: int
    content_height: int
    theme: str
    runtime_error: str | None


async def _inspect_png(context: ToolContext, rendered: _Rendered, question: str | None) -> str:
    if not context.services.look_at:
        return "Visual inspection is unavailable outside a run."
    if not rendered.data_b64:
        return ""
    prompt = _CANVAS_LOOK.format(
        width=rendered.width,
        height=rendered.height,
        theme=rendered.theme,
        content_height=rendered.content_height,
    ) + (question or _DEFAULT_QUESTION)
    try:
        return await context.services.look_at(Picture("image/png", rendered.data_b64), prompt)
    except LookUnavailable as error:
        return f"Visual inspection is unavailable: {error}"
    except LookFailed as error:
        return f"Visual inspection failed: {error}"


def _save_preview(
    context: ToolContext, title: str, viewport: Viewport, data_b64: str
) -> published_files.PublishedFile | str:
    task = context.run_state.task
    if task is None:
        return tool_error("Saving a Canvas screenshot requires a running task.")
    raw_png = base64.b64decode(data_b64)
    return published_files.publish(
        context.database,
        task_id=task.id,
        session_id=task.session_id,
        name=_preview_name(title, viewport),
        content=raw_png,
        digest=hashlib.sha256(raw_png).hexdigest(),
        now=context.clock().timestamp(),
        on_a_reply=False,
    )


async def preview(args: JsonObject, context: ToolContext) -> str:
    resolved = _resolve_target(args, context)
    if isinstance(resolved, str):
        return resolved
    found, target = resolved
    devices = context.services.devices
    if devices is None:
        return tool_error("No Atlas desktop app is connected right now to render this Canvas.")
    viewport: Viewport = "narrow" if args.get("viewport") == "narrow" else "desktop"
    width, height = _VIEWPORTS[viewport]
    raw_theme = args.get("theme")
    theme: Theme | None = raw_theme if raw_theme in ("light", "dark") else None
    params: JsonObject = {
        "module": target.module,
        "width": width,
        "height": height,
        "sources": _sources_payload(context, found.id, target.source),
        "pictures": _pictures_payload(context, found.id),
    }
    if theme is not None:
        params["theme"] = theme
    try:
        answered = await devices.ask_any_desktop(
            "canvas.render",
            params,
            within_s=_RENDER_TIMEOUT_S,
            stopped=context.run_state.stopped,
        )
    except (NotAnswered, Refused) as error:
        return tool_error(str(error))

    result = answered.result
    raw_error = result.get("error")
    rendered = _Rendered(
        data_b64=str(result.get("data") or ""),
        width=int(result.get("width") or width),
        height=int(result.get("height") or height),
        content_height=int(result.get("content_height") or result.get("height") or height),
        theme=str(result.get("theme") or theme or "light"),
        runtime_error=raw_error if isinstance(raw_error, str) and raw_error else None,
    )
    description = await _inspect_png(context, rendered, text(args, "question"))
    payload: dict[str, Any] = {
        "canvas_id": found.id,
        "title": found.title,
        "version": target.version,
        "viewport": viewport,
        "width": rendered.width,
        "height": rendered.height,
        "content_height": rendered.content_height,
        "clipped": rendered.content_height > rendered.height,
        "theme": rendered.theme,
        "description": description,
    }
    if rendered.runtime_error is not None:
        payload["runtime_error"] = rendered.runtime_error
    if args.get("save_image") is True and rendered.data_b64:
        saved = _save_preview(context, found.title, viewport, rendered.data_b64)
        if isinstance(saved, str):
            return saved
        payload["image_file_id"] = saved.id
        payload["image_name"] = saved.name
    payload["message"] = (
        f"Rendered {found.title} v{target.version} ({viewport}, {rendered.theme}, "
        f"{rendered.width}x{rendered.height}, content height {rendered.content_height}px)."
    )
    return json.dumps(payload, ensure_ascii=False)


register(
    "PreviewCanvas",
    schema_from_model(
        "Render a compiled Canvas offscreen in Atlas's own sandboxed viewer to inspect how it "
        "actually looks (overlap, clipping, contrast, typography, runtime errors), or save the "
        "PNG (save_image=true) to attach as a screenshot when the user asks to see one. Not for "
        "reading a Canvas's source (ReadCanvas) or capturing other apps (userComputerUse). "
        "Returns the rendered dimensions, content height, clipping state, theme, visual "
        "inspection description, any runtime error, and image_file_id when save_image is true.",
        PreviewCanvasParams,
    ),
    preview,
    makes_file=True,
    namespace="atlas",
    step=("look", "at a Canvas"),
    status="reading",
)
