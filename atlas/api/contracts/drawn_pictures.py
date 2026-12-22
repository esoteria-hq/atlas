"""A picture Atlas drew in code, on the wire: the page it wrote goes to the desktop app, which draws
it in a hidden, sandboxed window and answers the still picture."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.canvases import CanvasRenderParams, CanvasRenderResult
from atlas.api.contracts.registry_types import MethodContract

type DrawnPictureType = Literal["image/png", "image/jpeg"]


class PictureRenderParams(BaseModel):
    """Draw `html`, one page that loads nothing, at `width` by `height` CSS pixels; the picture has
    twice as many on each side."""

    model_config = ConfigDict(extra="forbid")

    html: str = Field(min_length=1)
    width: int = Field(ge=320, le=1920)
    height: int = Field(ge=320, le=1920)


class PictureRenderResult(BaseModel):
    """The picture in base64 (a JPEG when its PNG is too big to send), and what went wrong drawing
    it: the page's own `errors`, the words the picture's edge cuts off, and whether the page said it
    was still drawing (`window.drawing`) when time ran out."""

    model_config = ConfigDict(extra="forbid")

    media_type: DrawnPictureType
    data: str
    errors: list[str]
    cut_off: list[str]
    unfinished: bool


# What a desktop app draws offscreen for the engine: a Canvas or a picture.
type DrawingMethod = Literal["canvas.render", "picture.render"]
type DrawingParams = CanvasRenderParams | PictureRenderParams
type DrawingResult = CanvasRenderResult | PictureRenderResult

DRAWN_PICTURE_DEVICE_METHODS: tuple[MethodContract[Any, Any], ...] = (
    MethodContract(
        "picture.render",
        PictureRenderParams,
        PictureRenderResult,
        "Draw a page Atlas wrote in a hidden sandboxed window and return it as a still picture.",
    ),
)
