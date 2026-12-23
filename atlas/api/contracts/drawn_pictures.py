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


class PictureParts(BaseModel):
    """What a user can point at in a picture Atlas drew: the things its page names, and which of
    them is on top at each cell of a grid laid over it, row by row. The `runs` are pairs: a name's
    place counted from one, or 0 for nothing named, then how many cells it goes on for. `within`
    gives, for each name, the place of the thing it is a piece of (a boy's T-shirt), or 0."""

    model_config = ConfigDict(extra="forbid")

    names: list[str] = Field(max_length=200)
    within: list[int] = Field(max_length=200)
    columns: int = Field(ge=1, le=240)
    rows: int = Field(ge=1, le=240)
    runs: list[int]
    # The lines of the picture that state something the user never said, as the engine found them
    # when the picture was kept (`tools.picture_facts`); a desktop app sends none.
    not_given: list[str] = Field(default_factory=list, max_length=12)


class PicturePartsResult(BaseModel):
    """A picture's parts; None for one not drawn in code, or drawn with nothing named."""

    model_config = ConfigDict(extra="forbid")

    parts: PictureParts | None


class PictureDraftParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1, max_length=100)


class PictureDraftView(BaseModel):
    """A drawing as it is so far, small: which draft it is, counted from one, a JPEG, and the chat's
    job that drew it, since what an earlier job drew is no draft of the picture waited for now."""

    model_config = ConfigDict(extra="forbid")

    number: int
    jpeg: str
    job: str


class PictureDraftResult(BaseModel):
    """What a chat is drawing now; None before its first draft and once the picture is kept."""

    model_config = ConfigDict(extra="forbid")

    draft: PictureDraftView | None


class PictureRenderResult(BaseModel):
    """The picture in base64 (a JPEG when its PNG is too big to send), what a user can point at in
    it, the `words` it shows, a line each, and what went wrong drawing it: the page's own `errors`,
    the words the picture's edge cuts off, and whether the page said it was still drawing
    (`window.drawing`) when time ran out."""

    model_config = ConfigDict(extra="forbid")

    media_type: DrawnPictureType
    data: str
    errors: list[str]
    cut_off: list[str]
    unfinished: bool
    parts: PictureParts | None = None
    words: list[str] = Field(default_factory=list, max_length=200)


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
