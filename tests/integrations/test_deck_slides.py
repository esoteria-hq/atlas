"""A deck's slides are built the way Grok Bot's slides executor builds them: each slide on a layout
chosen from the start deck's own (its title, its placeholders, a table or a chart in one left
empty),
with the sources in its speaker notes, so a deck is more than titles and bullets ("Layout
variety", ~/code/atlas-studies/grokbot/skills/managed/slides-executor/SKILL.md). The deck's
layouts are listed back so the storyboard can pick from them."""

import io
from pathlib import Path
from typing import Any

import pytest
from pptx import Presentation
from pptx.util import Inches
from pydantic import ValidationError

from atlas.document_models import ChartSeries, DocumentSpec, Slide, SlideChart
from atlas.integrations import document_office
from atlas.integrations.document_modern import deck_layouts, powerpoint, words
from atlas.integrations.document_worker import check

TEMPLATE = (Path(__file__).resolve().parents[2] / "skills/pptx/templates/light.pptx").read_bytes()


def _deck(*slides: Slide, source: bytes = TEMPLATE, mode: str = "create") -> Any:
    spec = DocumentSpec.model_validate(
        {"name": "Recap.pptx", "mode": mode, "slides": [s.model_dump() for s in slides]}
    )
    return Presentation(io.BytesIO(powerpoint(spec, source)))


def _texts(slide: Any) -> list[str]:
    return [shape.text_frame.text for shape in slide.shapes if shape.has_text_frame]


def test_a_slide_goes_on_the_layout_it_names() -> None:
    deck = _deck(
        Slide(layout="Title Slide", title="Pipeline recap", body=["Week of 2 Nov"]),
        Slide(layout="Section Header", title="What moved", body=["Three deals advanced"]),
    )

    assert [s.slide_layout.name for s in deck.slides] == ["Title Slide", "Section Header"]
    assert _texts(deck.slides[0]) == ["Pipeline recap", "Week of 2 Nov"]


def test_a_slide_without_a_layout_keeps_the_title_and_content_one() -> None:
    deck = _deck(Slide(title="Next steps", body=["Send the proposal"]))

    assert deck.slides[0].slide_layout.name == "Title and Content"


def test_a_layout_the_deck_lacks_is_refused_with_the_ones_it_has() -> None:
    with pytest.raises(ValueError, match="Big Number") as refused:
        _deck(Slide(layout="Big Number", title="42"))

    assert "Two Content" in str(refused.value) and "Section Header" in str(refused.value)


def test_each_placeholder_of_a_layout_takes_its_text_in_order() -> None:
    deck = _deck(
        Slide(
            layout="Comparison",
            title="Where we win",
            body=["Us"],
            placeholders=[["Two-week setup"], ["Them"], ["Six-week setup"]],
        )
    )

    assert _texts(deck.slides[0]) == [
        "Where we win",
        "Us",
        "Two-week setup",
        "Them",
        "Six-week setup",
    ]


def test_more_text_than_the_layout_has_placeholders_is_refused() -> None:
    with pytest.raises(ValueError, match="2 placeholders"):
        _deck(
            Slide(
                layout="Two Content",
                title="Two sides",
                body=["Left"],
                placeholders=[["Right"], ["X"]],
            )
        )


def test_a_placeholder_left_empty_is_taken_off_the_slide() -> None:
    # An empty placeholder shows "Click to add text" in PowerPoint and Keynote.
    deck = _deck(Slide(layout="Two Content", title="One side", body=["Only the left"]))

    assert _texts(deck.slides[0]) == ["One side", "Only the left"]


def test_speaker_notes_carry_the_slides_sources() -> None:
    deck = _deck(Slide(title="Win rate", body=["31%"], notes="Source: HubSpot deals, 2 Nov"))

    assert deck.slides[0].notes_slide.notes_text_frame.text == "Source: HubSpot deals, 2 Nov"


def test_a_table_takes_the_place_of_the_first_empty_placeholder() -> None:
    deck = _deck(
        Slide(
            layout="Two Content",
            title="Deals that moved",
            body=["Three moved forward"],
            table=[["Deal", "Stage"], ["Acme", "Proposal"], ["Globex", "Negotiation"]],
        )
    )
    slide = deck.slides[0]
    [table] = [shape for shape in slide.shapes if shape.has_table]

    assert table.table.cell(2, 1).text == "Negotiation"
    assert _texts(slide) == ["Deals that moved", "Three moved forward"]
    assert table.left > deck.slide_width // 2
    # Rows as tall as a line, not stretched to fill the placeholder (seen on a render: three
    # rows each a third of the placeholder, mostly empty).
    assert all(row.height <= Inches(0.5) for row in table.table.rows)


def test_a_chart_is_drawn_from_its_data_under_the_title() -> None:
    chart = SlideChart(
        kind="column",
        categories=["Discovery", "Proposal", "Negotiation"],
        series=[ChartSeries(name="Pipeline ($k)", values=[120, 340, 90])],
    )
    deck = _deck(Slide(layout="Title Only", title="Pipeline by stage", chart=chart))
    [frame] = [shape for shape in deck.slides[0].shapes if shape.has_chart]

    plot = frame.chart.plots[0]
    assert list(plot.categories) == ["Discovery", "Proposal", "Negotiation"]
    assert list(plot.series[0].values) == [120, 340, 90]
    assert frame.top > deck.slides[0].shapes.title.top


def test_a_slide_holds_a_table_or_a_chart_not_both() -> None:
    chart = SlideChart(categories=["A"], series=[ChartSeries(name="n", values=[1])])
    with pytest.raises(ValueError, match="table or a chart"):
        _deck(Slide(title="Both", table=[["a"]], chart=chart))


def test_a_new_deck_from_a_template_deck_keeps_its_layouts_not_its_slides() -> None:
    template = _deck(Slide(title="Sample slide: Lorem ipsum", body=["Replace me"]))
    saved = io.BytesIO()
    template.save(saved)

    made = _deck(Slide(title="Our recap", body=["Real text"]), source=saved.getvalue())
    edited = _deck(Slide(title="Added", body=["More"]), source=saved.getvalue(), mode="edit")

    assert [s.shapes.title.text for s in made.slides] == ["Our recap"]
    assert [s.shapes.title.text for s in edited.slides] == ["Sample slide: Lorem ipsum", "Added"]


def test_the_decks_layouts_are_listed_with_each_placeholders_role_and_side() -> None:
    # Told only the count of Comparison's placeholders, a builder put a slide's first line in
    # the small left heading and three more lines ran over the title, the right half left
    # empty (PR #262's run).
    listed = {layout.name: layout.placeholders for layout in deck_layouts(TEMPLATE)}

    assert listed["Title Slide"] == ["subtitle"]
    assert listed["Title and Content"] == ["body"]
    assert listed["Two Content"] == ["left body", "right body"]
    assert listed["Comparison"] == ["left heading", "left body", "right heading", "right body"]
    assert listed["Content with Caption"] == ["right body", "left body"]
    assert listed["Title Only"] == []


def test_the_words_a_deck_reads_back_include_its_placeholders_tables_and_notes() -> None:
    deck = _deck(
        Slide(
            layout="Two Content",
            title="T",
            body=["Left words"],
            table=[["Cell words"]],
            notes="Note words",
        )
    )
    saved = io.BytesIO()
    deck.save(saved)
    said = words(saved.getvalue(), ".pptx")

    assert all(w in said for w in ("Left words", "Cell words", "Note words"))


def test_a_written_deck_reads_back_its_layouts_and_every_text_it_was_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def undrawn(*_args: object, **_kw: object) -> tuple[bytes, list[str]]:
        return b"", []

    monkeypatch.setattr(document_office, "render", undrawn)
    slide = Slide(
        layout="Two Content", title="T", body=["Left"], placeholders=[["Right"]], notes="N"
    )
    spec = DocumentSpec(name="Recap.pptx", slides=[slide])

    checked = check(spec, powerpoint(spec, TEMPLATE), tmp_path)

    assert "Two Content" in [layout.name for layout in checked.layouts]
    lost = spec.model_copy(
        update={"slides": [slide.model_copy(update={"placeholders": [["Gone"]]})]}
    )
    with pytest.raises(ValueError, match="readback"):
        check(lost, powerpoint(spec, TEMPLATE), tmp_path)


def _shapes(slide: Any) -> list[str]:
    """Every shape's text, an empty placeholder's too (PowerPoint shows it as "Click to add
    text"; LibreOffice's drawing hides it, so the look can't catch it)."""
    return [shape.text_frame.text for shape in slide.shapes if shape.has_text_frame]


def test_every_placeholder_left_empty_is_taken_off_the_slide() -> None:
    deck = _deck(
        Slide(layout="Two Content", title="Right only", body=[], placeholders=[["Right"]]),
        Slide(layout="Comparison", title="Given empty", body=["Us"], placeholders=[[], [""]]),
        Slide(layout="Section Header", title="", body=["A section with no title"]),
    )

    assert [_shapes(slide) for slide in deck.slides] == [
        ["Right only", "Right"],
        ["Given empty", "Us"],
        ["A section with no title"],
    ]


def test_a_table_goes_in_a_placeholder_given_empty() -> None:
    deck = _deck(
        Slide(
            layout="Two Content",
            title="Deals",
            body=[],
            placeholders=[["Three moved forward"]],
            table=[["Deal", "Stage"], ["Acme", "Proposal"]],
        )
    )
    [table] = [shape for shape in deck.slides[0].shapes if shape.has_table]

    assert table.left < deck.slide_width // 2
    assert _shapes(deck.slides[0]) == ["Deals", "Three moved forward"]


def test_a_chart_with_no_placeholder_left_empty_is_refused() -> None:
    # On Title and Content, body lines and a chart overlapped: the chart was drawn under the
    # title, over the text.
    chart = SlideChart(categories=["Q2", "Q3"], series=[ChartSeries(name="n", values=[1, 2])])
    with pytest.raises(ValueError, match="no place"):
        _deck(Slide(title="Growth", body=["Doubled since Q2"], chart=chart))


def test_a_line_under_a_table_on_a_slide_with_no_placeholders() -> None:
    # On Title Only a builder wrote its caption as a table row, having nowhere else to put it.
    deck = _deck(
        Slide(
            layout="Title Only",
            title="Deals",
            body=["Source: CRM, 2 Nov"],
            table=[["Deal", "Stage"], ["Acme", "Proposal"]],
        )
    )
    slide = deck.slides[0]
    [table] = [shape for shape in slide.shapes if shape.has_table]
    [caption] = [
        s for s in slide.shapes if s.has_text_frame and s.text_frame.text.startswith("Source")
    ]

    assert caption.top >= table.top + table.height
    assert caption.top + caption.height <= deck.slide_height


def test_a_heading_placeholder_takes_one_line() -> None:
    with pytest.raises(ValueError, match="left heading takes one short line"):
        _deck(
            Slide(
                layout="Comparison",
                title="Where we win",
                body=["Us", "Two-week setup", "Named owner"],
                placeholders=[[], ["Them"]],
            )
        )


def test_a_table_with_an_empty_row_is_refused_with_what_to_fix() -> None:
    with pytest.raises(ValidationError, match="at least one cell"):
        Slide(title="Deals", table=[[]])


def test_a_charts_series_gives_one_finite_value_per_category() -> None:
    with pytest.raises(ValidationError, match="one value per category"):
        SlideChart(categories=["Q2", "Q3"], series=[ChartSeries(name="n", values=[1, 2, 3])])
    with pytest.raises(ValidationError, match="finite"):
        ChartSeries(name="n", values=[float("nan")])
    with pytest.raises(ValidationError, match="finite"):
        ChartSeries(name="n", values=[float("inf")])


def test_a_deck_refuses_a_font_size_it_cant_apply() -> None:
    # Atlas told the user a deck's body text was "a point larger": font_size did nothing.
    with pytest.raises(ValidationError, match="layouts"):
        DocumentSpec(name="Recap.pptx", font_size=12)
    assert DocumentSpec(name="Recap.docx", font_size=12).font_size == 12


def _table_of(slide: Any) -> Any:
    [table] = [shape for shape in slide.shapes if shape.has_table]
    return table


def test_a_table_goes_in_the_first_empty_body_never_a_heading() -> None:
    # On Comparison with its left heading left empty, a table landed in that 0.64-inch heading
    # (PR #262's re-review).
    deck = _deck(
        Slide(
            layout="Comparison",
            title="Where we win",
            body=[],
            placeholders=[[], ["Them"], ["Six-week setup"]],
            table=[["Deal", "Stage"], ["Acme", "Proposal"]],
        )
    )
    table = _table_of(deck.slides[0])

    assert table.top > deck.slide_height * 0.3
    assert table.left < deck.slide_width // 2


def test_a_table_with_only_a_heading_left_empty_is_refused() -> None:
    with pytest.raises(ValueError, match="no body placeholder left empty"):
        _deck(
            Slide(
                layout="Comparison",
                title="Where we win",
                body=[],
                placeholders=[["Two-week setup"], ["Them"], ["Six-week setup"]],
                table=[["Deal", "Stage"], ["Acme", "Proposal"]],
            )
        )


def test_a_picture_placeholder_takes_no_text_and_is_kept_for_the_users_picture() -> None:
    # On Picture with Caption the caption went into the picture's placeholder (PR #262's
    # re-review), so it takes no text; but taken off, the slot the user asked to leave for their
    # product photo was blank space (PR #262's third run). PowerPoint shows it as "add picture".
    listed = {layout.name: layout.placeholders for layout in deck_layouts(TEMPLATE)}
    deck = _deck(Slide(layout="Picture with Caption", title="Our team", body=["Six of us"]))
    slide = deck.slides[0]
    [caption] = [s for s in slide.shapes if s.has_text_frame and s.text_frame.text == "Six of us"]
    [picture] = [s for s in slide.placeholders if s.placeholder_format.type.name == "PICTURE"]

    assert listed["Picture with Caption"] == ["body"]
    assert caption.top > deck.slide_height * 0.7
    assert picture.text_frame.text == ""


def test_a_heading_takes_one_line_however_the_lines_are_given() -> None:
    # One list item holding two lines, or one line too long for the heading, still ran over
    # the title (PR #262's re-review).
    for heading in ("Left\nRight", "A heading far too long to sit on one line of its slot"):
        with pytest.raises(ValueError, match="left heading takes one short line"):
            _deck(
                Slide(
                    layout="Comparison",
                    title="Where we win",
                    body=[heading],
                    placeholders=[["Two-week setup"]],
                )
            )


def test_a_table_row_with_only_empty_cells_is_refused() -> None:
    # "Make slide 2 shorter" drew an empty blue header row over the figures (PR #262's run).
    with pytest.raises(ValidationError, match="at least one cell with text"):
        Slide(title="Wins", table=[["", "", ""], ["14", "$2.2M", "118%"]])


def test_a_pie_chart_draws_one_series() -> None:
    with pytest.raises(ValidationError, match="one series"):
        SlideChart(
            kind="pie",
            categories=["A", "B"],
            series=[
                ChartSeries(name="2025", values=[1, 2]),
                ChartSeries(name="2026", values=[3, 4]),
            ],
        )


def test_a_deck_refuses_any_font_size_given_the_default_too() -> None:
    with pytest.raises(ValidationError, match="layouts"):
        DocumentSpec(name="Recap.pptx", font_size=11)
    assert DocumentSpec(name="Recap.pptx").font_size == 11


def test_a_storyboard_is_a_plan_of_one_line_a_placeholder() -> None:
    # Marked a storyboard, a finished deck would be spared the checks a deck gets (PR #262's
    # re-review): a storyboard holds only its plan.
    plan = Slide(layout="Two Content", title="Deals", body=["What moved"], table=[["Table: deals"]])
    assert DocumentSpec(name="d.pptx", storyboard=True, slides=[plan]).storyboard

    chart = SlideChart(categories=["A"], series=[ChartSeries(name="n", values=[1])])
    for slide in (
        Slide(title="Deals", body=["Acme moved", "Globex stalled"]),
        Slide(layout="Two Content", title="Deals", placeholders=[["One", "Two"]]),
        Slide(layout="Title Only", title="Pipeline", chart=chart),
        Slide(layout="Title Only", title="Deals", table=[["Deal", "Stage"], ["Acme", "Proposal"]]),
    ):
        with pytest.raises(ValidationError, match="storyboard"):
            DocumentSpec(name="d.pptx", storyboard=True, slides=[slide])
    with pytest.raises(ValidationError, match="storyboard"):
        DocumentSpec(name="d.docx", storyboard=True)


def _photo(width: int = 400, height: int = 100, kind: str = "PNG") -> bytes:
    from PIL import Image

    saved = io.BytesIO()
    Image.new("RGB", (width, height), (200, 40, 40)).save(saved, kind)
    return saved.getvalue()


def _pictured(*slides: Slide, pictures: dict[int, bytes], source: bytes = TEMPLATE) -> Any:
    spec = DocumentSpec.model_validate(
        {"name": "Recap.pptx", "slides": [s.model_dump() for s in slides]}
    )
    return Presentation(io.BytesIO(powerpoint(spec, source, pictures)))


def test_a_slides_picture_fills_its_layouts_picture_slot_keeping_its_shape() -> None:
    # Grok Bot's slides executor builds "the text and pictures" of each slide
    # (~/code/grok-re/bots/skills/managed/slides-executor/SKILL.md:55); a slide's picture
    # placeholder was kept empty for the user (PR #262).
    photo = _photo(400, 100)
    deck = _pictured(
        Slide(
            layout="Picture with Caption", title="Our bottle", body=["Keeps cold 24h"], picture="p1"
        ),
        pictures={0: photo},
    )
    [slot] = [
        s
        for s in deck.slide_layouts.get_by_name("Picture with Caption").placeholders
        if s.placeholder_format.type.name == "PICTURE"
    ]
    [picture] = [s for s in deck.slides[0].shapes if hasattr(s, "image")]

    assert picture.image.blob == photo
    assert picture.placeholder_format.type.name == "PICTURE"
    assert (picture.left, picture.top, picture.width, picture.height) == (
        slot.left,
        slot.top,
        slot.width,
        slot.height,
    )
    shown = (1 - picture.crop_left - picture.crop_right) * 400
    tall = (1 - picture.crop_top - picture.crop_bottom) * 100
    assert shown / tall == pytest.approx(slot.width / slot.height, rel=0.01)
    assert "Keeps cold 24h" in _texts(deck.slides[0])


def test_a_picture_on_a_layout_without_a_picture_slot_is_refused_naming_ones_with_one() -> None:
    with pytest.raises(ValueError, match="no picture placeholder") as refused:
        _pictured(
            Slide(layout="Two Content", title="Bottle", body=["Cold"], picture="p1"),
            pictures={0: _photo()},
        )

    assert "Picture with Caption" in str(refused.value)


def test_a_slides_picture_that_isnt_a_png_jpeg_or_gif_is_refused() -> None:
    with pytest.raises(ValueError, match="PNG, JPEG or GIF"):
        _pictured(
            Slide(layout="Picture with Caption", title="Bottle", picture="p1"),
            pictures={0: b"%PDF-1.7 not a picture"},
        )


def test_a_jpeg_picture_goes_in_its_slot_too() -> None:
    photo = _photo(300, 400, "JPEG")
    deck = _pictured(
        Slide(layout="Picture with Caption", title="Bottle", picture="p1"), pictures={0: photo}
    )

    assert [s.image.blob for s in deck.slides[0].shapes if hasattr(s, "image")] == [photo]


def test_a_storyboard_names_its_picture_in_a_line_never_holds_one() -> None:
    plan = Slide(layout="Picture with Caption", title="Bottle", body=["Photo: the bottle"])
    assert DocumentSpec(name="d.pptx", storyboard=True, slides=[plan]).storyboard

    with pytest.raises(ValidationError, match="storyboard"):
        DocumentSpec(
            name="d.pptx",
            storyboard=True,
            slides=[plan.model_copy(update={"picture": "p1"})],
        )


def test_the_decks_layouts_say_which_hold_a_picture() -> None:
    listed = {layout.name: layout.picture for layout in deck_layouts(TEMPLATE)}

    assert listed["Picture with Caption"] is True
    assert listed["Two Content"] is False


def test_a_decks_check_reads_back_each_slides_own_text_in_order_without_its_notes(
    tmp_path: Path,
) -> None:
    # A finished deck's slide text is what its placeholder check reads ("[quantities]" left on
    # PR #276's last slide passed its look); a speaker note's "[1]" source is not slide text.
    spec = DocumentSpec(
        name="Recap.pptx",
        slides=[
            Slide(layout="Title Slide", title="Pipeline recap", body=["Week of 2 Nov"]),
            Slide(
                layout="Two Content",
                title="Order",
                body=["Ship [quantities] by March"],
                placeholders=[[]],
                table=[["Item", "Price"], ["Bottle", "[unit price]"]],
                notes="Source: [1] the order sheet",
            ),
        ],
    )

    checked = check(spec, powerpoint(spec, TEMPLATE), tmp_path)

    first, second = checked.slide_text
    assert "Pipeline recap" in first and "Week of 2 Nov" in first
    assert "Ship [quantities] by March" in second and "[unit price]" in second
    assert "[1]" not in second and "Pipeline recap" not in second
