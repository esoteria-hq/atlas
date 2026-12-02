"""Modern editable Word and PowerPoint generation and conservative template edits."""

import base64
import importlib
import io
import zipfile
from collections.abc import Mapping
from typing import Any

from atlas.document_models import DocumentSpec, Slide, SlideChart, SlideLayout, a_slide_picture


def replace_runs(paragraph: Any, replacements: dict[str, str]) -> None:
    """Each old text replaced inside the runs that hold it whole, so their formatting stays.
    Raises ValueError when any place it appears spans differently formatted runs: replacing only
    the others would leave that place unchanged under a result that says it changed."""
    for old, new in replacements.items():
        if not old or old not in paragraph.text:
            continue
        if paragraph.text.count(old) != sum(run.text.count(old) for run in paragraph.runs):
            raise ValueError(
                f"{old!r} runs across differently formatted text in one place, so Atlas can't"
                " replace it there without losing that formatting. Nothing was changed: use a"
                " format-aware custom helper, or ask the user to change that place."
            )
        for run in paragraph.runs:
            run.text = run.text.replace(old, new)


def word(spec: DocumentSpec, source: bytes) -> bytes:
    module: Any = importlib.import_module("docx")
    document = module.Document(io.BytesIO(source)) if source else module.Document()
    if not source:
        # A new file's body text is the size asked for; one from a source keeps its own sizes.
        shared: Any = importlib.import_module("docx.shared")
        document.styles["Normal"].font.size = shared.Pt(spec.font_size)
    for paragraph in document.paragraphs:
        replace_runs(paragraph, spec.replacements)
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    replace_runs(paragraph, spec.replacements)
    for section in document.sections:
        for part in (section.header, section.footer):
            for paragraph in part.paragraphs:
                replace_runs(paragraph, spec.replacements)
    if spec.title:
        document.core_properties.title = spec.title
    if spec.page_title:
        document.add_heading(spec.page_title, 0)
    for block in spec.blocks:
        if block.kind == "heading":
            document.add_heading(block.text, block.level)
        elif block.kind == "page_break":
            document.add_page_break()
        elif block.kind == "image":
            document.add_picture(io.BytesIO(base64.b64decode(block.image, validate=True)))
        elif block.kind == "table":
            if block.rows:
                table = document.add_table(rows=len(block.rows), cols=max(map(len, block.rows)))
                for row, values in zip(table.rows, block.rows, strict=True):
                    for cell, text in zip(row.cells, values, strict=False):
                        cell.text = text
        else:
            document.add_paragraph(block.text)
    if spec.content:
        document.add_paragraph(spec.content)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def powerpoint(
    spec: DocumentSpec, source: bytes, pictures: Mapping[int, bytes] | None = None
) -> bytes:
    """The deck `spec` asks for, started from `source`; `pictures` holds the bytes of each slide's
    picture by the slide's place in `spec.slides`, read for it by the tool that asked."""
    module: Any = importlib.import_module("pptx")
    presentation = module.Presentation(io.BytesIO(source)) if source else module.Presentation()
    if spec.mode == "create" and spec.slides:
        # A new deck from a template deck keeps its layouts, masters and theme, not its sample
        # slides; an edit of a deck adds to it.
        _drop_slides(presentation)
    for slide in presentation.slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                for paragraph in shape.text_frame.paragraphs:
                    replace_runs(paragraph, spec.replacements)
    if not spec.slides and not source:
        raise ValueError("Provide slides for the presentation.")
    if spec.title:
        # The deck's own title, as PowerPoint and Keynote show it; the slides keep their own.
        presentation.core_properties.title = spec.title
    for number, item in enumerate(spec.slides):
        _add_slide(presentation, item, (pictures or {}).get(number))
    out = io.BytesIO()
    presentation.save(out)
    return out.getvalue()


# The placeholders a slide gets from its layout that hold none of its text: a picture's too,
# since text written there sat in the picture's frame; it holds the slide's picture, or stays on
# the slide, empty, for the user's.
_CHROME = {"DATE", "FOOTER", "SLIDE_NUMBER", "PICTURE"}
_TITLES = {"TITLE", "CENTER_TITLE", "VERTICAL_TITLE"}
# A text placeholder shorter than this share of the slide is a heading: one short line over the
# body beside it (Comparison's). Given a second line, its text ran up over the slide's title.
_HEADING = 0.1
# About as many characters of a heading's 24-point bold as fit an inch of its width: a longer
# line wraps to a second.
_HEADING_CHARACTERS_AN_INCH = 5.5
# A placeholder narrower than this share of the slide sits on its left or right half.
_HALF = 0.6


def _placeholders(placeholders: Any) -> list[Any]:
    """A slide's or layout's placeholders besides its title, in the layout's order."""
    return sorted(
        (
            shape
            for shape in placeholders
            if shape.placeholder_format.type.name not in _CHROME | _TITLES
        ),
        key=lambda shape: shape.placeholder_format.idx,
    )


def _role(shape: Any, width: int, height: int) -> str:
    """What a placeholder is for, as a builder fills it: its side (left or right) and its kind
    (subtitle, heading or body)."""
    kind = shape.placeholder_format.type.name
    if kind == "SUBTITLE":
        role = "subtitle"
    elif shape.height is not None and shape.height < height * _HEADING:
        role = "heading"
    else:
        role = "body"
    if shape.width is None or shape.left is None or shape.width >= width * _HALF:
        return role
    side = "left" if shape.left + shape.width / 2 < width / 2 else "right"
    return f"{side} {role}"


def deck_layouts(content: bytes) -> list[SlideLayout]:
    """The layouts a deck's slides can go on, each with its placeholders' roles."""
    module: Any = importlib.import_module("pptx")
    presentation = module.Presentation(io.BytesIO(content))
    width, height = presentation.slide_width, presentation.slide_height
    return [
        SlideLayout(
            name=layout.name,
            placeholders=[
                _role(shape, width, height) for shape in _placeholders(layout.placeholders)
            ],
            picture=bool(_picture_slots(layout.placeholders)),
        )
        for layout in presentation.slide_layouts
    ]


def _picture_slots(placeholders: Any) -> list[Any]:
    """A slide's or layout's picture placeholders, in the layout's order."""
    return sorted(
        (shape for shape in placeholders if shape.placeholder_format.type.name == "PICTURE"),
        key=lambda shape: shape.placeholder_format.idx,
    )


def _drop_slides(presentation: Any) -> None:
    listed = presentation.slides._sldIdLst  # python-pptx has no slide delete
    for entry in list(listed):
        presentation.part.drop_rel(entry.rId)
        listed.remove(entry)


def _layout(presentation: Any, name: str) -> Any:
    layouts = list(presentation.slide_layouts)
    if not name:
        return layouts[1] if len(layouts) > 1 else layouts[0]
    for layout in layouts:
        if layout.name == name:
            return layout
    raise ValueError(
        f"This deck has no layout {name!r}. Its layouts: "
        + ", ".join(layout.name for layout in layouts)
        + "."
    )


def _said(lines: list[str]) -> bool:
    return any(line.strip() for line in lines)


# The most lines under a table or chart on a slide with no placeholder for them.
_CAPTION_LINES = 2


def _add_slide(presentation: Any, item: Slide, picture: bytes | None) -> None:
    """`item` as a new slide on its layout: its title, each placeholder's text in order, a table
    or a chart in the first body placeholder left empty, its `picture` (the bytes of the picture
    it names) in the first picture placeholder, and its notes. Every text placeholder left empty
    is taken off, its title's too, since PowerPoint shows each as "Click to add text"; a
    picture's given no picture stays for the user's. A slide
    whose layout has no placeholder besides its title (Title Only) takes its table or chart under
    the title, and its body lines, at most two, under that."""
    util: Any = importlib.import_module("pptx.util")
    layout = _layout(presentation, item.layout)
    slide = presentation.slides.add_slide(layout)
    title = slide.shapes.title
    if title is not None:
        title.text = item.title
    elif item.title:
        slide.shapes.add_textbox(
            util.Inches(0.5), util.Inches(0.3), util.Inches(9), util.Inches(1)
        ).text = item.title
    texts = [item.body, *item.placeholders]
    while texts and not _said(texts[-1]):
        texts.pop()
    areas = _placeholders(slide.placeholders)
    width, height = presentation.slide_width, presentation.slide_height
    visual = bool(item.table or item.chart)
    if areas and len(texts) > len(areas):
        roles = ", ".join(_role(area, width, height) for area in areas)
        raise ValueError(
            f"The layout {layout.name!r} has {len(areas)} placeholders besides its title "
            f"({roles}), but the slide gives text for {len(texts)}: choose a layout with more."
        )
    if not areas and len(texts) > 1:
        raise ValueError(
            f"The layout {layout.name!r} has no placeholder besides its title: give its text as "
            "body, or choose a layout with placeholders."
        )
    empty: list[Any] = []
    for number, area in enumerate(areas):
        lines = texts[number] if number < len(texts) else []
        if not _said(lines):
            empty.append(area)
            continue
        role = _role(area, width, height)
        if role.endswith("heading"):
            _one_line(layout.name, role, lines, area.width)
        area.text = "\n".join(lines)
    bodies = [area for area in empty if _role(area, width, height).endswith("body")]
    if visual and areas and not bodies:
        raise ValueError(
            f"The layout {layout.name!r} has no body placeholder left empty, so the slide's "
            "table or chart has no place and would be drawn over text or in a heading: leave a "
            "body placeholder empty ([]) for it, or choose a layout with one more, such as Two "
            "Content."
        )
    caption = texts[0] if not areas and texts else []
    if caption and visual and len(caption) > _CAPTION_LINES:
        raise ValueError(
            f"The layout {layout.name!r} has no placeholder for text, so a table or chart takes "
            f"at most {_CAPTION_LINES} lines under it: choose a layout with a placeholder for "
            "the rest, such as Two Content."
        )
    free = _free(presentation, slide)
    if visual:
        place = _area_of(bodies[0]) if bodies else _above_caption(free, len(caption))
        if item.table:
            bottom = _table(slide, item.table, place)
        else:
            assert item.chart is not None
            _chart(slide, item.chart, place)
            bottom = place[1] + place[3]
        if caption:
            left, _, wide, _ = free
            slide.shapes.add_textbox(
                left, bottom, wide, util.Inches(0.4) * len(caption)
            ).text = "\n".join(caption)
    elif caption:
        slide.shapes.add_textbox(*free).text = "\n".join(caption)
    if title is not None and not item.title.strip():
        empty.append(title)
    if item.picture:
        _place_picture(presentation, layout, slide, picture)
    # A picture's placeholder given no picture stays, empty: the slot the user puts their picture
    # in, which PowerPoint offers as "add picture" (taken off, the photo slot a user asked for was
    # gone).
    for area in empty:
        area._element.getparent().remove(area._element)  # python-pptx has no shape delete
    if item.notes:
        slide.notes_slide.notes_text_frame.text = item.notes


def _place_picture(presentation: Any, layout: Any, slide: Any, picture: bytes | None) -> None:
    """`picture` in the slide's first picture placeholder, cropped to fill it with its shape
    kept. Raises ValueError for bytes that aren't a slide's picture and for a layout with no
    picture placeholder, naming the deck's layouts that have one."""
    if picture is None:
        raise ValueError("The slide's picture wasn't read, so it can't go on the slide.")
    if not a_slide_picture(picture):
        raise ValueError(
            "The slide's picture isn't a PNG, JPEG or GIF picture, so it can't go on a slide: "
            "name one that is."
        )
    slots = _picture_slots(slide.placeholders)
    if not slots:
        having = [
            each.name for each in presentation.slide_layouts if _picture_slots(each.placeholders)
        ]
        raise ValueError(
            f"The layout {layout.name!r} has no picture placeholder, so the slide's picture has "
            "no place: "
            + (
                f"choose a layout with one: {', '.join(having)}."
                if having
                else "this deck has no layout with one, so leave the picture out or start the "
                "deck from a template whose layouts have one."
            )
        )
    slots[0].insert_picture(io.BytesIO(picture))


def _one_line(layout: str, role: str, lines: list[str], wide: int) -> None:
    """Refuse a heading's text unless it is one line that fits its width: two lines, given as two
    items or one holding a line break, or a line that wraps, ran up over the slide's title."""
    util: Any = importlib.import_module("pptx.util")
    said = [part for line in lines for part in line.split("\n") if part.strip()]
    most = int(wide / util.Inches(1) * _HEADING_CHARACTERS_AN_INCH)
    if len(said) > 1 or any(len(line) > most for line in said):
        raise ValueError(
            f"The layout {layout!r}'s {role} takes one short line of at most {most} characters, "
            f"but the slide gives it {len(said)} line(s) of up to "
            f"{max(map(len, said))} characters: put the rest in the body placeholder under it."
        )


def _area_of(shape: Any) -> tuple[int, int, int, int]:
    return shape.left, shape.top, shape.width, shape.height


def _free(presentation: Any, slide: Any) -> tuple[int, int, int, int]:
    """The slide's space under its title (or the title text a layout without one is given),
    inside its margins."""
    util: Any = importlib.import_module("pptx.util")
    margin = presentation.slide_width // 20
    title = slide.shapes.title
    top = (title.top + title.height) if title is not None else util.Inches(1.3)
    return (
        margin,
        top + margin // 2,
        presentation.slide_width - 2 * margin,
        presentation.slide_height - top - margin * 3 // 2,
    )


def _above_caption(free: tuple[int, int, int, int], lines: int) -> tuple[int, int, int, int]:
    """The free space with room for `lines` caption lines kept under it."""
    util: Any = importlib.import_module("pptx.util")
    left, top, width, height = free
    return left, top, width, height - util.Inches(0.4) * lines


def _table(slide: Any, rows: list[list[str]], place: tuple[int, int, int, int]) -> int:
    """The table drawn at `place`; where its bottom is."""
    util: Any = importlib.import_module("pptx.util")
    columns = max(len(row) for row in rows)
    left, top, width, height = place
    # A row is a line tall (a cell's text grows it), never stretched to fill the placeholder.
    height = min(height, len(rows) * util.Inches(0.4))
    table = slide.shapes.add_table(len(rows), columns, left, top, width, height).table
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            table.cell(r, c).text = value
    return top + height


def _chart(slide: Any, chart: SlideChart, place: tuple[int, int, int, int]) -> None:
    data_module: Any = importlib.import_module("pptx.chart.data")
    enums: Any = importlib.import_module("pptx.enum.chart")
    kinds = {
        "column": enums.XL_CHART_TYPE.COLUMN_CLUSTERED,
        "bar": enums.XL_CHART_TYPE.BAR_CLUSTERED,
        "line": enums.XL_CHART_TYPE.LINE_MARKERS,
        "pie": enums.XL_CHART_TYPE.PIE,
    }
    data = data_module.CategoryChartData()
    data.categories = chart.categories
    for series in chart.series:
        data.add_series(series.name, series.values)
    left, top, width, height = place
    drawn = slide.shapes.add_chart(kinds[chart.kind], left, top, width, height, data).chart
    drawn.has_legend = chart.kind == "pie" or len(chart.series) > 1
    if drawn.has_legend:
        drawn.legend.include_in_layout = False
    if chart.kind != "pie":
        # LibreOffice may start an axis below zero otherwise (Grok Bot's office-pptx skill).
        drawn.value_axis.minimum_scale = 0
    if len(chart.series) == 1:
        drawn.plots[0].has_data_labels = True


def deck_title(content: bytes) -> str:
    module: Any = importlib.import_module("pptx")
    return str(module.Presentation(io.BytesIO(content)).core_properties.title or "")


def slide_text(content: bytes) -> list[str]:
    """Each slide's own text in the deck's order, a paragraph a line: its title, placeholders,
    text boxes and table cells, never its speaker notes (a chart's words are the chart's)."""
    module: Any = importlib.import_module("pptx")
    paragraph, run = (module.oxml.ns.qn(tag) for tag in ("a:p", "a:t"))
    return [
        "\n".join(
            "".join(each.text or "" for each in said.iter(run))
            for said in slide.element.iter(paragraph)
        )
        for slide in module.Presentation(io.BytesIO(content)).slides
    ]


def words(content: bytes, suffix: str) -> str:
    """The file's own text, as written: every text run of a Word document's body, headers and
    footers, or of a deck's slides and notes. Not a Markdown rendering, which escapes what it
    reads (`_` as `\\_`) and so never matches the text Atlas asked for."""
    from defusedxml.ElementTree import fromstring

    parts = ("word/",) if suffix == ".docx" else ("ppt/slides/", "ppt/notesSlides/")
    texts: list[str] = []
    with zipfile.ZipFile(io.BytesIO(content)) as package:
        for name in sorted(package.namelist()):
            if name.startswith(parts) and name.endswith(".xml"):
                for element in fromstring(package.read(name)).iter():
                    if element.tag.rpartition("}")[2] == "t" and element.text:
                        texts.append(element.text)
    return "\n".join(texts)
