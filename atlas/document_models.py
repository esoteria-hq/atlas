"""Validated document requests and explicit independent verification outcomes."""

from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

type CheckStatus = Literal["passed", "failed", "unavailable", "not_applicable"]

# The pictures a slide holds, by their first bytes: what python-pptx places and PowerPoint and
# LibreOffice both draw (python-pptx can't place a WebP).
_SLIDE_PICTURES = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a")


def a_slide_picture(content: bytes) -> bool:
    """Whether `content` is a PNG, JPEG or GIF, the pictures a slide holds."""
    return content.startswith(_SLIDE_PICTURES)


class Block(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["paragraph", "heading", "table", "page_break", "image"] = "paragraph"
    text: str = Field(default="", max_length=100000)
    level: int = Field(default=1, ge=1, le=6)
    rows: list[list[str]] = Field(default_factory=list[list[str]], max_length=10000)
    image: str = Field(default="", max_length=2000000)


class Sheet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=31)
    rows: list[list[str | float | bool | None]] = Field(
        default_factory=list[list[str | float | bool | None]], max_length=10000
    )
    cells: dict[str, str | float | bool | None] = Field(default_factory=dict)
    expected: dict[str, str | float | bool | None] = Field(default_factory=dict)
    charts: list[dict[str, Any]] = Field(default_factory=list[dict[str, Any]], max_length=25)
    header: bool = True


class ChartSeries(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=200)
    # A chart can't draw NaN or infinity (xlsxwriter, which writes its data, raised a TypeError).
    values: list[Annotated[float, Field(allow_inf_nan=False)]] = Field(max_length=100)


class SlideChart(BaseModel):
    """A chart drawn from its data, as the deck's own (PowerPoint's native chart, in the deck's
    theme colours)."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["column", "bar", "line", "pie"] = "column"
    categories: list[str] = Field(min_length=1, max_length=100)
    series: list[ChartSeries] = Field(min_length=1, max_length=10)

    @model_validator(mode="after")
    def _one_value_per_category(self) -> Self:
        for series in self.series:
            if len(series.values) != len(self.categories):
                raise ValueError(
                    f"The chart's series {series.name!r} has {len(series.values)} values for "
                    f"{len(self.categories)} categories: give it one value per category."
                )
        if self.kind == "pie" and len(self.series) > 1:
            raise ValueError(
                "A pie chart draws one series: give it one, or draw several as a column or bar "
                "chart."
            )
        return self


class Slide(BaseModel):
    """One slide on a layout of the deck it is built in: its title, the text of each of the
    layout's placeholders, at most one table or chart in a placeholder left empty, at most one
    picture in the layout's picture placeholder, and its speaker notes."""

    model_config = ConfigDict(extra="forbid")
    layout: str = Field(
        default="",
        max_length=200,
        description="The name of one of the deck's layouts, as a deck's result lists them; "
        "empty for its title-and-content one.",
    )
    title: str = Field(default="", max_length=10000)
    body: list[str] = Field(
        default_factory=list[str],
        max_length=100,
        description="The lines of the layout's first placeholder, as its result lists them.",
    )
    placeholders: list[list[str]] = Field(
        default_factory=list[list[str]],
        max_length=10,
        description="The lines of each of the layout's next placeholders, in the order its "
        "result lists them; [] leaves one empty.",
    )
    table: list[list[str]] = Field(
        default_factory=list[list[str]],
        max_length=50,
        description="A table's rows, header first, in the first body placeholder left empty.",
    )
    chart: SlideChart | None = Field(
        default=None, description="A chart from data, in the first body placeholder left empty."
    )
    picture: str = Field(
        default="",
        max_length=200,
        description="One picture in the layout's picture placeholder (a layout whose result "
        "says picture: true), cropped to fill it: the id of a picture the user sent in this "
        "chat (the file_id its message names; a PNG, JPEG, GIF, WebP or HEIC) or one Atlas made "
        "(its published_id).",
    )
    notes: str = Field(
        default="", max_length=10000, description="Speaker notes: the sources of its claims."
    )

    @model_validator(mode="after")
    def _a_table_has_cells(self) -> Self:
        # A row of empty cells drew an empty header band over a slide's figures (PR #262's run).
        if self.table and not all(any(cell.strip() for cell in row) for row in self.table):
            raise ValueError(
                "Each of a table's rows needs at least one cell with text: leave out a row "
                "with none."
            )
        if self.table and self.chart:
            raise ValueError("A slide holds a table or a chart, not both: give each its own slide.")
        return self


class SlideLayout(BaseModel):
    """A layout a deck's slides can go on: its name, its placeholders besides its title, each
    by its role and side, in the order a slide's `body` and `placeholders` fill them (such as
    "left heading", "left body", "right heading", "right body"), and whether it has a picture
    placeholder, which a slide's `picture` goes in."""

    name: str
    placeholders: list[str]
    picture: bool = False


class DocumentSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    title: str = Field(default="", max_length=10000)
    blocks: list[Block] = Field(default_factory=list[Block], max_length=500)
    sheets: list[Sheet] = Field(default_factory=list[Sheet], max_length=100)
    slides: list[Slide] = Field(default_factory=list[Slide], max_length=100)
    content: str = Field(default="", max_length=2000000)
    replacements: dict[str, str] = Field(default_factory=dict)
    source: dict[str, str] | None = None
    overwrite: bool = False
    font_size: int = Field(default=11, ge=6, le=40)
    mode: Literal["create", "edit", "inspect", "convert"] = "create"
    # A deck's storyboard: its slides say what goes in each placeholder, which its look never
    # fails it for (the storyboard the user approved showed as "Unfinished: its checks failed").
    storyboard: bool = False

    @model_validator(mode="after")
    def _a_decks_text_size_is_its_layouts(self) -> Self:
        # Atlas told the user a deck's body text was "a point larger": font_size did nothing.
        if "font_size" in self.model_fields_set and self.name.lower().endswith(".pptx"):
            raise ValueError(
                "font_size sizes a PDF's or Word file's body text; a deck's text takes its sizes "
                "from its layouts, so leave font_size out. To fit a slide's text, shorten it or "
                "choose a layout with more room."
            )
        return self

    @model_validator(mode="after")
    def _a_storyboard_is_only_its_plan(self) -> Self:
        # Its look is spared the checks a deck gets, so a finished deck marked a storyboard
        # would skip them (PR #262's re-review).
        if not self.storyboard:
            return self
        if not self.name.lower().endswith(".pptx"):
            raise ValueError("storyboard is for a deck (.pptx) only.")
        for number, slide in enumerate(self.slides, 1):
            lines = [slide.body, *slide.placeholders]
            if (
                any(len(each) > 1 for each in lines)
                or slide.chart is not None
                or slide.picture
                or len(slide.table) > 1
                or any(len(row) > 1 for row in slide.table)
            ):
                raise ValueError(
                    f"Slide {number} holds more than a storyboard's plan: a storyboard gives each "
                    "placeholder one line on what goes there, a table's or chart's place a "
                    "one-cell table that names it, and a picture a line that names it (Photo: "
                    "the product) instead of the picture. To write the deck itself, leave "
                    "storyboard out, so its look checks every slide."
                )
        return self

    @property
    def page_title(self) -> str:
        """The title a PDF or Word file prints at its top: `title`, unless the blocks open with a
        level-1 heading, which then stands as the title on the page (the file keeps `title` as its
        own), so the page never opens with two."""
        opening = self.blocks[0] if self.blocks else None
        if opening is not None and opening.kind == "heading" and opening.level == 1:
            return ""
        return self.title


class Verification(BaseModel):
    model_config = ConfigDict(extra="forbid")
    structure: CheckStatus = "passed"
    content: CheckStatus = "passed"
    layout: CheckStatus = "not_applicable"
    calculation: CheckStatus = "not_applicable"
    pages: int = 0
    warnings: list[str] = Field(default_factory=list)

    @property
    def outcome(self) -> Literal["passed", "failed", "not_run"]:
        """The file's checks as one outcome: `failed` when any failed, `not_run` when any that
        applies couldn't run, else `passed`. Only `passed` is a finished file."""
        statuses = (self.structure, self.content, self.layout, self.calculation)
        if "failed" in statuses:
            return "failed"
        return "not_run" if "unavailable" in statuses else "passed"


class Generated(BaseModel):
    content: str
    verification: Verification
    images: list[str] = Field(default_factory=list)
    preview: str = ""
    # A deck's layouts, which its slides are built on.
    layouts: list[SlideLayout] = Field(default_factory=list[SlideLayout])
    # Each of a deck's slides' own text as it reads back, a paragraph a line, its speaker notes
    # left out: what the placeholder check reads (`document_looks`).
    slide_text: list[str] = Field(default_factory=list[str])
