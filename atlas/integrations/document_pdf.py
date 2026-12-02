"""ReportLab PDF and UTF-8/CSV creation from validated document content."""

import base64
import csv
import importlib
import io
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from atlas.document_models import DocumentSpec


def pdf(spec: DocumentSpec) -> bytes:
    styles_module: Any = importlib.import_module("reportlab.lib.styles")
    platypus: Any = importlib.import_module("reportlab.platypus")
    styles = styles_module.getSampleStyleSheet()
    reportlab: Any = importlib.import_module("reportlab")
    fonts: Any = importlib.import_module("reportlab.pdfbase.pdfmetrics")
    ttfonts: Any = importlib.import_module("reportlab.pdfbase.ttfonts")
    font = Path(reportlab.__file__).parent / "fonts" / "Vera.ttf"
    fonts.registerFont(ttfonts.TTFont("AtlasText", str(font)))
    for style in styles.byName.values():
        style.fontName = "AtlasText"
    styles["BodyText"].fontSize = spec.font_size
    styles["BodyText"].leading = spec.font_size * 1.4
    out = io.BytesIO()
    flow: list[Any] = []
    if spec.page_title:
        flow.append(platypus.Paragraph(escape(spec.page_title), styles["Title"]))
    for block in spec.blocks:
        if block.kind == "page_break":
            flow.append(platypus.PageBreak())
        elif block.kind == "table":
            rows = [
                [platypus.Paragraph(escape(cell), styles["BodyText"]) for cell in row]
                for row in block.rows
            ]
            if rows:
                columns = max(map(len, rows))
                table = platypus.Table(
                    rows, repeatRows=1, hAlign="LEFT", colWidths=[499 / columns] * columns
                )
                table.setStyle(
                    platypus.TableStyle(
                        [
                            ("GRID", (0, 0), (-1, -1), 0.5, "#cccccc"),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("BACKGROUND", (0, 0), (-1, 0), "#eeeeee"),
                        ]
                    )
                )
                flow.append(table)
        elif block.kind == "image":
            flow.append(
                platypus.Image(
                    io.BytesIO(base64.b64decode(block.image, validate=True)),
                    width=400,
                    height=250,
                    kind="proportional",
                )
            )
        else:
            style = (
                styles[f"Heading{min(block.level, 3)}"]
                if block.kind == "heading"
                else styles["BodyText"]
            )
            flow.append(platypus.Paragraph(escape(block.text).replace("\n", "<br/>"), style))
        flow.append(platypus.Spacer(1, 8))
    if spec.content:
        flow.append(
            platypus.Paragraph(escape(spec.content).replace("\n", "<br/>"), styles["BodyText"])
        )
    if not flow:
        raise ValueError("Provide document content.")
    platypus.SimpleDocTemplate(
        out, title=spec.title, rightMargin=48, leftMargin=48, topMargin=48, bottomMargin=48
    ).build(flow)
    return out.getvalue()


def text(spec: DocumentSpec, suffix: str) -> bytes:
    if suffix in {".csv", ".tsv"} and spec.sheets:
        out = io.StringIO()
        writer = csv.writer(out, delimiter="\t" if suffix == ".tsv" else ",", lineterminator="\n")
        writer.writerows(spec.sheets[0].rows)
        return out.getvalue().encode()
    return spec.content.encode()
