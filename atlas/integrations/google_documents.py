"""A Google Doc, Sheet or Slides file read through its own app's API, for one Drive doesn't show
Atlas (it holds `drive.file`, so Drive shows only the files Atlas made): the id a link names, the
file as its app knows it, and a Doc's or Slides file's words. A Sheet's cells are read through the
Sheets API as for any Sheet (`google_drive.sheet_values`)."""

import importlib
import io
import json
import math
import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal, cast

import httpx

from atlas.integrations.errors import ProviderError, provider_refusal, reasons
from atlas.integrations.file_types import FileItem
from atlas.integrations.google_drive import GOOGLE_DOC, GOOGLE_SHEET, GOOGLE_SLIDES
from atlas.integrations.url_parts import segment

type Json = dict[str, Any]
type ReferenceSourceKind = Literal["html", "image", "pdf", "google_slides"]

_DEFAULT_BG_HEX = "#FFFFFF"
_DEFAULT_LIGHT_TEXT_HEX = "#1F2937"
_DEFAULT_DARK_TEXT_HEX = "#FFFFFF"
_DEFAULT_LIGHT_PRIMARY_HEX = "#0B57D0"
_DEFAULT_DARK_PRIMARY_HEX = "#4FC3F7"
_DEFAULT_ACCENT_HEX = "#0F766E"
_DEFAULT_FONT = "Inter"
_IMAGE_MAGIC = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a", b"RIFF")
_GENERIC_FONTS = frozenset(
    {"sans-serif", "serif", "monospace", "system-ui", "cursive", "fantasy", "ui-sans-serif"}
)
_HEX_COLOR_RE = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
_RGB_COLOR_RE = re.compile(r"rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})")
_CSS_PROP_RE = re.compile(r"([a-zA-Z0-9_-]+)\s*:\s*([^;{}]+)")
_STYLE_BLOCK_RE = re.compile(r"<style[^>]*>(.*?)</style>", re.IGNORECASE | re.DOTALL)
_CSS_RULE_RE = re.compile(r"([^{}]+)\{([^{}]+)\}")
_INLINE_STYLE_RE = re.compile(
    r"<(?P<tag>[a-zA-Z0-9]+)[^>]*\bstyle\s*=\s*[\"'](?P<style>[^\"']+)[\"']",
    re.IGNORECASE,
)
_PDF_RGB_RE = re.compile(r"(\d*\.?\d+)\s+(\d*\.?\d+)\s+(\d*\.?\d+)\s+(?:rg|RG)\b")
_PDF_CMYK_RE = re.compile(r"(\d*\.?\d+)\s+(\d*\.?\d+)\s+(\d*\.?\d+)\s+(\d*\.?\d+)\s+(?:k|K)\b")
_PDF_GRAY_RE = re.compile(r"(?<![.\d])(\d*\.?\d+)\s+(?:g|G)\b")
_SAFE_OBJECT_ID_RE = re.compile(r"[^A-Za-z0-9_]")


@dataclass(frozen=True)
class ReferenceDeckStyle:
    """Extracted palette and typography from a reference deck, page, image, or PDF."""

    background_hex: str
    primary_hex: str
    accent_hex: str
    text_hex: str
    heading_font: str
    body_font: str
    source_kind: ReferenceSourceKind


# Each app, where its API reads a file, the fields naming it, and the type Drive keeps it as.
_APPS: tuple[tuple[str, str, str, str], ...] = (
    ("document", "https://docs.googleapis.com/v1/documents", "title", GOOGLE_DOC),
    (
        "spreadsheets",
        "https://sheets.googleapis.com/v4/spreadsheets",
        "properties.title",
        GOOGLE_SHEET,
    ),
    ("presentation", "https://slides.googleapis.com/v1/presentations", "title", GOOGLE_SLIDES),
)
# A Google link's file id: docs.google.com/<app>/d/<id>/…, drive.google.com/file/d/<id>/…, or
# …?id=<id>.
_LINKED = re.compile(r"^https?://(?:docs|drive)\.google\.com/.*?(?:/d/|[?&]id=)([\w-]+)")


def file_id(named: str) -> str:
    """The id of the file a Google Docs, Sheets, Slides or Drive link names; `named` itself when
    it is no such link."""
    linked = _LINKED.match(named.strip())
    return linked.group(1) if linked else named


async def item(http: httpx.AsyncClient, access_token: str, file_id: str) -> FileItem | None:
    """The file as Docs, Sheets or Slides knows it, asking each in turn; None when none of them
    has it (or lets the user see it). Raises ProviderError for any other refusal."""
    for app, url, fields, mime_type in _APPS:
        found = await _read(
            http, access_token, f"{url}/{segment(file_id)}", {"fields": fields}, probing=True
        )
        if found is None:
            continue
        properties = cast(Json, found.get("properties") or {})
        name = str(found.get("title") or properties.get("title") or "")
        link = f"https://docs.google.com/{app}/d/{file_id}/edit"
        return FileItem(file_id, name, mime_type, "", "", link, drive_hides=True)
    return None


async def doc_text(http: httpx.AsyncClient, access_token: str, doc_id: str) -> str:
    """A Doc's words, every tab's: headings marked with #, a table's rows as | cells |. Raises
    ProviderError."""
    url = f"https://docs.googleapis.com/v1/documents/{segment(doc_id)}"
    found = await _read(http, access_token, url, {"includeTabsContent": "true"})
    if found is None:
        raise ProviderError("not_found", "Google has no such document.")
    tabs = _tabs(cast(list[Json], found.get("tabs") or []))
    if not tabs:
        return _body(cast(Json, found.get("body") or {}))
    return "\n\n".join(
        f"Tab: {title}\n{words}" if len(tabs) > 1 else words for title, words in tabs
    ).strip()


async def slides_text(http: httpx.AsyncClient, access_token: str, deck_id: str) -> str:
    """A Slides file's words, slide by slide: its text boxes, tables and speaker notes. Raises
    ProviderError."""
    url = f"https://slides.googleapis.com/v1/presentations/{segment(deck_id)}"
    found = await _read(http, access_token, url, {})
    if found is None:
        raise ProviderError("not_found", "Google has no such presentation.")
    slides: list[str] = []
    for number, slide in enumerate(cast(list[Json], found.get("slides") or []), 1):
        words = "\n".join(_shown(cast(list[Json], slide.get("pageElements") or [])))
        notes = _notes(slide)
        said = "\n".join(part for part in (words, f"Notes: {notes}" if notes else "") if part)
        slides.append(f"Slide {number}\n{said}".strip())
    return "\n\n".join(slides)


async def _read(
    http: httpx.AsyncClient,
    access_token: str,
    url: str,
    params: Json,
    *,
    probing: bool = False,
) -> Json | None:
    """The app's answer; None when it has no such file, when probing finds one of another app's
    kind (400), or when it is one the user can't see (a 403 giving no reason). A 403 that gives
    one, such as the API being off for the Google Cloud app Atlas signs in with, is an error in
    Google's words."""
    bearer = {"Authorization": f"Bearer {access_token}"}
    response = await http.get(url, params=params, headers=bearer)
    if not response.is_error:
        return cast(Json, response.json()) if response.content else {}
    error = provider_refusal("Google", response)
    if error.kind == "not_found" or (probing and error.kind == "failed" and error.status == 400):
        return None
    if error.kind == "failed" and error.status == 403:
        if not reasons(response):
            return None
        said = f": {error.said}" if error.said else "."
        raise ProviderError("failed", f"Google refused Atlas this file (403){said}", status=403)
    raise error


def _tabs(tabs: list[Json]) -> list[tuple[str, str]]:
    """Each tab's title and words, a tab's child tabs after it."""
    found: list[tuple[str, str]] = []
    for tab in tabs:
        title = str(cast(Json, tab.get("tabProperties") or {}).get("title") or "")
        body = cast(Json, cast(Json, tab.get("documentTab") or {}).get("body") or {})
        found.append((title, _body(body)))
        found.extend(_tabs(cast(list[Json], tab.get("childTabs") or [])))
    return found


def _body(body: Json) -> str:
    lines: list[str] = []
    for element in cast(list[Json], body.get("content") or []):
        if "paragraph" in element:
            lines.append(_paragraph(cast(Json, element["paragraph"])))
        elif "table" in element:
            rows = cast(list[Json], cast(Json, element["table"]).get("tableRows") or [])
            for row in rows:
                cells = [
                    _body(cell).replace("\n", " ").strip()
                    for cell in cast(list[Json], row.get("tableCells") or [])
                ]
                lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines).strip()


def _paragraph(paragraph: Json) -> str:
    words = "".join(
        str(cast(Json, element.get("textRun") or {}).get("content") or "")
        for element in cast(list[Json], paragraph.get("elements") or [])
    ).rstrip("\n")
    style = str(cast(Json, paragraph.get("paragraphStyle") or {}).get("namedStyleType") or "")
    level = {"TITLE": 1, "HEADING_1": 1, "HEADING_2": 2, "HEADING_3": 3}.get(style)
    return f"{'#' * level} {words}" if level and words else words


def _shown(elements: list[Json]) -> list[str]:
    """The words of a slide's elements, in order: text boxes, tables row by row, groups' own."""
    words: list[str] = []
    for element in elements:
        if "shape" in element:
            text = _text(cast(Json, cast(Json, element["shape"]).get("text") or {}))
            if text:
                words.append(text)
        elif "table" in element:
            for row in cast(list[Json], cast(Json, element["table"]).get("tableRows") or []):
                cells = [
                    _text(cast(Json, cell.get("text") or {})).replace("\n", " ")
                    for cell in cast(list[Json], row.get("tableCells") or [])
                ]
                words.append("| " + " | ".join(cells) + " |")
        elif "elementGroup" in element:
            group = cast(Json, element["elementGroup"])
            words.extend(_shown(cast(list[Json], group.get("children") or [])))
    return words


def _notes(slide: Json) -> str:
    notes = cast(Json, cast(Json, slide.get("slideProperties") or {}).get("notesPage") or {})
    speaker = cast(Json, notes.get("notesProperties") or {}).get("speakerNotesObjectId")
    return "\n".join(
        _text(cast(Json, cast(Json, element.get("shape") or {}).get("text") or {}))
        for element in cast(list[Json], notes.get("pageElements") or [])
        if element.get("objectId") == speaker
    ).strip()


def _text(text: Json) -> str:
    return "".join(
        str(cast(Json, element.get("textRun") or {}).get("content") or "")
        for element in cast(list[Json], text.get("textElements") or [])
    ).strip()


def should_skip_outline(edited_slide_count: int) -> bool:
    """Return True when a targeted edit touches only 1 or 2 slides and needs no outline step."""
    return 1 <= edited_slide_count <= 2


def _copy_object_id(object_id: str, insertion_index: int | None) -> str:
    cleaned = _SAFE_OBJECT_ID_RE.sub("_", object_id).strip("_") or "slide"
    suffix = f"_copy_{insertion_index}" if insertion_index is not None else "_copy"
    candidate = f"{cleaned}{suffix}"
    return candidate if len(candidate) >= 5 else f"slide_{candidate}"


def build_duplicate_slide_request(
    object_id: str,
    insertion_index: int | None = None,
    *,
    new_object_id: str | None = None,
) -> list[Json]:
    """Build Google Slides `batchUpdate` request(s) to duplicate a slide and optionally place it."""
    source_id = object_id.strip()
    if not source_id:
        raise ValueError("object_id must not be empty.")
    if insertion_index is not None and insertion_index < 0:
        raise ValueError("insertion_index must be non-negative.")
    copy_id = (new_object_id or _copy_object_id(source_id, insertion_index)).strip()
    requests: list[Json] = [
        {
            "duplicateObject": {
                "objectId": source_id,
                "objectIds": {source_id: copy_id},
            }
        }
    ]
    if insertion_index is not None:
        requests.append(
            {
                "updateSlidesPosition": {
                    "slideObjectIds": [copy_id],
                    "insertionIndex": insertion_index,
                }
            }
        )
    return requests


def build_in_place_slide_edit_requests(
    slide_object_id: str,
    text_replacements: Mapping[str, str] | None = None,
    *,
    element_updates: Mapping[str, str] | None = None,
    duplicate_at: int | None = None,
    new_slide_object_id: str | None = None,
) -> list[Json]:
    """Build `batchUpdate` requests to edit targeted placeholders/elements on a slide in place."""
    source_id = slide_object_id.strip()
    if not source_id:
        raise ValueError("slide_object_id must not be empty.")
    requests: list[Json] = []
    if duplicate_at is not None or new_slide_object_id is not None:
        target_slide_id = (new_slide_object_id or _copy_object_id(source_id, duplicate_at)).strip()
        requests.extend(
            build_duplicate_slide_request(source_id, duplicate_at, new_object_id=target_slide_id)
        )
    else:
        target_slide_id = source_id

    for placeholder, replacement in (text_replacements or {}).items():
        if not placeholder:
            continue
        requests.append(
            {
                "replaceAllText": {
                    "containsText": {"text": placeholder, "matchCase": True},
                    "replaceText": replacement,
                    "pageObjectIds": [target_slide_id],
                }
            }
        )
    for element_id, new_text in (element_updates or {}).items():
        if not element_id.strip():
            continue
        requests.append({"deleteText": {"objectId": element_id, "textRange": {"type": "ALL"}}})
        if new_text:
            requests.append(
                {
                    "insertText": {
                        "objectId": element_id,
                        "insertionIndex": 0,
                        "text": new_text,
                    }
                }
            )
    return requests


async def batch_update_slides(
    http: httpx.AsyncClient,
    access_token: str,
    deck_id: str,
    requests: list[Json],
    *,
    required_revision_id: str | None = None,
) -> Json:
    """Apply `batchUpdate` requests to a Google Slides deck with optional revision guard."""
    url = f"https://slides.googleapis.com/v1/presentations/{segment(deck_id)}:batchUpdate"
    payload: Json = {"requests": requests}
    if required_revision_id:
        payload["writeControl"] = {"requiredRevisionId": required_revision_id}
    headers = {"Authorization": f"Bearer {access_token}"}
    response = await http.post(url, json=payload, headers=headers)
    if response.is_error:
        raise provider_refusal("Google", response)
    return cast(Json, response.json()) if response.content else {}


def extract_deck_style_from_reference(
    reference: str | bytes | Mapping[str, Any],
    *,
    source_kind: ReferenceSourceKind | None = None,
) -> ReferenceDeckStyle:
    """Extract a typed palette and font style from HTML, image bytes, PDF bytes, or Slides JSON."""
    resolved = source_kind or _detect_reference_kind(reference)
    if resolved == "google_slides":
        data = _coerce_slides_mapping(reference)
        return _style_from_google_slides(data)
    if resolved == "image":
        if not isinstance(reference, bytes):
            raise ValueError("Image reference must be raw bytes.")
        return _style_from_image(reference)
    if resolved == "pdf":
        if not isinstance(reference, bytes):
            raise ValueError("PDF reference must be raw bytes.")
        return _style_from_pdf(reference)
    html_text = (
        reference.decode("utf-8", errors="replace")
        if isinstance(reference, bytes)
        else str(reference)
    )
    return _style_from_html(html_text)


def _detect_reference_kind(reference: str | bytes | Mapping[str, Any]) -> ReferenceSourceKind:
    if isinstance(reference, Mapping):
        return "google_slides"
    if isinstance(reference, bytes):
        if reference.startswith(b"%PDF"):
            return "pdf"
        return "image" if reference.startswith(_IMAGE_MAGIC) else "html"
    stripped = reference.lstrip()
    if stripped.startswith("{"):
        try:
            parsed = json.loads(stripped)
        except ValueError:
            parsed = None
        if isinstance(parsed, dict) and any(
            key in parsed for key in ("masters", "layouts", "slides", "presentationId")
        ):
            return "google_slides"
    return "html"


def _coerce_slides_mapping(reference: str | bytes | Mapping[str, Any]) -> Mapping[str, Any]:
    if isinstance(reference, Mapping):
        return reference
    raw = reference.decode("utf-8") if isinstance(reference, bytes) else reference
    parsed = json.loads(raw)
    if not isinstance(parsed, Mapping):
        raise ValueError("Google Slides reference JSON must be an object.")
    return cast(Mapping[str, Any], parsed)


def _rgb_to_hex(red: int, green: int, blue: int) -> str:
    r = max(0, min(255, int(red)))
    g = max(0, min(255, int(green)))
    b = max(0, min(255, int(blue)))
    return f"#{r:02X}{g:02X}{b:02X}"


def _hex_to_rgb(value: str) -> tuple[int, int, int]:
    cleaned = value.lstrip("#")
    return int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16)


def _relative_luminance(hex_color: str) -> float:
    r, g, b = (channel / 255.0 for channel in _hex_to_rgb(hex_color))
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast_ratio(first: str, second: str) -> float:
    l1, l2 = _relative_luminance(first), _relative_luminance(second)
    bright, dark = (l1, l2) if l1 >= l2 else (l2, l1)
    return (bright + 0.05) / (dark + 0.05)


def _color_distance(first: str, second: str) -> float:
    r1, g1, b1 = _hex_to_rgb(first)
    r2, g2, b2 = _hex_to_rgb(second)
    return math.sqrt((r1 - r2) ** 2 + (g1 - g2) ** 2 + (b1 - b2) ** 2)


def _saturation(hex_color: str) -> float:
    r, g, b = (c / 255.0 for c in _hex_to_rgb(hex_color))
    hi, lo = max(r, g, b), min(r, g, b)
    return 0.0 if hi == 0 else (hi - lo) / hi


def _normalize_css_color(value: str) -> str | None:
    if hex_match := _HEX_COLOR_RE.search(value):
        digits = hex_match.group(1)
        if len(digits) == 3:
            digits = "".join(ch * 2 for ch in digits)
        return f"#{digits.upper()}"
    if rgb_match := _RGB_COLOR_RE.search(value):
        return _rgb_to_hex(
            int(rgb_match.group(1)), int(rgb_match.group(2)), int(rgb_match.group(3))
        )
    return None


def _first_font(font_family_value: str) -> str | None:
    for part in font_family_value.split(","):
        cleaned = part.strip().strip("\"'").strip()
        if cleaned and cleaned.lower() not in _GENERIC_FONTS:
            return cleaned
    return None


def _default_text_for(background_hex: str) -> str:
    return (
        _DEFAULT_DARK_TEXT_HEX
        if _relative_luminance(background_hex) < 0.35
        else _DEFAULT_LIGHT_TEXT_HEX
    )


def _default_primary_for(background_hex: str) -> str:
    return (
        _DEFAULT_DARK_PRIMARY_HEX
        if _relative_luminance(background_hex) < 0.35
        else _DEFAULT_LIGHT_PRIMARY_HEX
    )


def _pick_distinct_chromatic(
    candidates: list[str], excluded: set[str], *, min_distance: float = 55.0
) -> str | None:
    for color in candidates:
        if (
            all(_color_distance(color, other) >= min_distance for other in excluded)
            and _saturation(color) >= 0.2
        ):
            return color
    for color in candidates:
        if all(_color_distance(color, other) >= min_distance for other in excluded):
            return color
    return None


def _resolve_palette(
    bg_hex: str, ordered: list[str], overrides: Mapping[str, str] | None = None
) -> tuple[str, str, str]:
    """Return `(primary_hex, accent_hex, text_hex)` honoring overrides and WCAG text contrast."""
    given = overrides or {}
    text_hex = given.get("text")
    if not text_hex:
        readable = [
            c for c in ordered if _contrast_ratio(c, bg_hex) >= 4.5 and _saturation(c) < 0.35
        ]
        text_hex = readable[0] if readable else _default_text_for(bg_hex)
    elif _contrast_ratio(bg_hex, text_hex) < 4.5:
        text_hex = _default_text_for(bg_hex)
    primary_hex = (
        given.get("primary")
        or _pick_distinct_chromatic(ordered, {bg_hex, text_hex})
        or _default_primary_for(bg_hex)
    )
    accent_hex = (
        given.get("accent")
        or _pick_distinct_chromatic(ordered, {bg_hex, text_hex, primary_hex}, min_distance=50.0)
        or primary_hex
    )
    return primary_hex, accent_hex, text_hex


_CSS_DIRECT_ROLES = {
    "--bg": "bg",
    "--background": "bg",
    "--surface-bg": "bg",
    "--primary": "primary",
    "--brand": "primary",
    "--accent": "accent",
    "--secondary": "accent",
    "--text": "text",
    "--foreground": "text",
}


def _record_css_color_role(found: dict[str, str], selector: str, color: str) -> None:
    if any(tok in selector for tok in ("body", ":root", "section", "p")):
        found.setdefault("text", color)
    elif any(tok in selector for tok in ("h1", "h2", ".title")):
        found.setdefault("primary", color)
    elif any(tok in selector for tok in ("a", "button", ".accent", ".badge")):
        found.setdefault("accent", color)


def _record_css_declaration(
    found: dict[str, str], all_colors: Counter[str], selector: str, prop: str, val: str
) -> None:
    if color := _normalize_css_color(val):
        all_colors[color] += 1
        if direct := _CSS_DIRECT_ROLES.get(prop):
            found.setdefault(direct, color)
        elif prop in ("background", "background-color") and any(
            tok in selector for tok in ("body", ":root", "section", "html", ".slide")
        ):
            found.setdefault("bg", color)
        elif prop == "color":
            _record_css_color_role(found, selector, color)
        return
    if prop in ("font-family", "--font-heading", "--font-body") and (font := _first_font(val)):
        is_head = prop == "--font-heading" or any(tok in selector for tok in ("h1", "h2", "h3"))
        found.setdefault("heading_font" if is_head else "body_font", font)


def _style_from_html(html: str) -> ReferenceDeckStyle:
    rules = [
        (sel.strip().lower(), body)
        for block in _STYLE_BLOCK_RE.findall(html)
        for sel, body in _CSS_RULE_RE.findall(block)
    ]
    rules.extend(
        (m.group("tag").lower(), m.group("style")) for m in _INLINE_STYLE_RE.finditer(html)
    )
    found: dict[str, str] = {}
    all_colors: Counter[str] = Counter()
    for selector, body in rules:
        for prop_raw, val_raw in _CSS_PROP_RE.findall(body):
            _record_css_declaration(
                found, all_colors, selector, prop_raw.strip().lower(), val_raw.strip()
            )
    ordered = [color for color, _ in all_colors.most_common()]
    bg_hex = found.get("bg") or (ordered[0] if ordered else _DEFAULT_BG_HEX)
    primary_hex, accent_hex, text_hex = _resolve_palette(bg_hex, ordered, found)
    body_font = found.get("body_font") or found.get("heading_font") or _DEFAULT_FONT
    heading_font = found.get("heading_font") or body_font
    return ReferenceDeckStyle(
        bg_hex, primary_hex, accent_hex, text_hex, heading_font, body_font, "html"
    )


def _quantize_pixels(rgb_array: Any) -> Counter[str]:
    quantized = (((rgb_array >> 3) << 3) + 4).clip(0, 255).reshape(-1, 3)
    return Counter(_rgb_to_hex(r, g, b) for r, g, b in quantized.tolist())


def _style_from_image(raw: bytes) -> ReferenceDeckStyle:
    av_mod: Any = importlib.import_module("av")
    with av_mod.open(io.BytesIO(raw)) as container:
        arr = next(container.decode(video=0)).to_ndarray(format="rgb24")
    step = max(1, int(math.sqrt((int(arr.shape[0]) * int(arr.shape[1])) / 8000)))
    sampled = arr[::step, ::step]
    br, bc = max(1, sampled.shape[0] // 10), max(1, sampled.shape[1] // 10)
    border_counts: Counter[str] = Counter()
    for edge in (sampled[:br, :], sampled[-br:, :], sampled[:, :bc], sampled[:, -bc:]):
        border_counts.update(_quantize_pixels(edge))
    ordered = [color for color, _ in _quantize_pixels(sampled).most_common(32)]
    bg_hex = (
        border_counts.most_common(1)[0][0]
        if border_counts
        else (ordered[0] if ordered else _DEFAULT_BG_HEX)
    )
    primary_hex, accent_hex, text_hex = _resolve_palette(bg_hex, ordered)
    return ReferenceDeckStyle(
        bg_hex, primary_hex, accent_hex, text_hex, _DEFAULT_FONT, _DEFAULT_FONT, "image"
    )


def _clean_pdf_font_name(raw_name: str) -> tuple[str, bool]:
    stripped = raw_name.lstrip("/").split("+", 1)[-1]
    is_bold = any(tag in stripped.lower() for tag in ("bold", "black", "heavy", "display"))
    base = re.sub(
        r"[-,](?:Bold|Italic|Oblique|Regular|Medium|Light|Semibold|BoldItalic|MT)+$",
        "",
        stripped,
        flags=re.IGNORECASE,
    )
    return (base or _DEFAULT_FONT), is_bold


def _extract_pdf_page_colors(stream_text: str) -> list[str]:
    found = [
        _rgb_to_hex(round(float(r) * 255), round(float(g) * 255), round(float(b) * 255))
        for r, g, b in _PDF_RGB_RE.findall(stream_text)
    ]
    found.extend(
        _rgb_to_hex(
            round(255 * (1 - float(c)) * (1 - float(k))),
            round(255 * (1 - float(m)) * (1 - float(k))),
            round(255 * (1 - float(y)) * (1 - float(k))),
        )
        for c, m, y, k in _PDF_CMYK_RE.findall(stream_text)
    )
    found.extend(
        _rgb_to_hex(round(float(g) * 255), round(float(g) * 255), round(float(g) * 255))
        for g in _PDF_GRAY_RE.findall(stream_text)
    )
    return found


def _extract_pdf_page_fonts(page: Any, heading_fonts: list[str], body_fonts: list[str]) -> None:
    resources: Any = page.get("/Resources")
    fonts: Any = resources.get("/Font") if resources is not None else None
    if fonts is None:
        return
    for font_ref in fonts.values():
        font_obj: Any = font_ref.get_object() if hasattr(font_ref, "get_object") else font_ref
        if base_font := str(font_obj.get("/BaseFont", "")):
            name, is_bold = _clean_pdf_font_name(base_font)
            (heading_fonts if is_bold else body_fonts).append(name)


def _style_from_pdf(raw: bytes) -> ReferenceDeckStyle:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(raw))
    colors: Counter[str] = Counter()
    heading_fonts: list[str] = []
    body_fonts: list[str] = []
    for page in reader.pages[:5]:
        if (contents := page.get_contents()) is not None:
            colors.update(
                _extract_pdf_page_colors(contents.get_data().decode("latin-1", errors="ignore"))
            )
        _extract_pdf_page_fonts(page, heading_fonts, body_fonts)
    ordered = [color for color, _ in colors.most_common()]
    bg_hex = next((c for c in ordered if _relative_luminance(c) > 0.85), _DEFAULT_BG_HEX)
    primary_hex, accent_hex, text_hex = _resolve_palette(bg_hex, ordered)
    body_font = (
        body_fonts[0] if body_fonts else (heading_fonts[0] if heading_fonts else _DEFAULT_FONT)
    )
    heading_font = heading_fonts[0] if heading_fonts else body_font
    return ReferenceDeckStyle(
        bg_hex, primary_hex, accent_hex, text_hex, heading_font, body_font, "pdf"
    )


def _slides_rgb_to_hex(color_obj: Json) -> str | None:
    rgb = cast(Json, color_obj.get("rgbColor") or {})
    if not rgb:
        return None
    return _rgb_to_hex(
        round(float(rgb.get("red", 0.0)) * 255),
        round(float(rgb.get("green", 0.0)) * 255),
        round(float(rgb.get("blue", 0.0)) * 255),
    )


def _slides_color_scheme(presentation: Mapping[str, Any]) -> dict[str, str]:
    scheme: dict[str, str] = {}
    pages: list[Json] = [
        *cast(list[Json], presentation.get("masters") or []),
        *cast(list[Json], presentation.get("layouts") or []),
        *cast(list[Json], presentation.get("slides") or []),
    ]
    for page in pages:
        color_scheme = cast(
            Json, cast(Json, page.get("pageProperties") or {}).get("colorScheme") or {}
        )
        for entry in cast(list[Json], color_scheme.get("colors") or []):
            role = str(entry.get("type") or "")
            color = _slides_rgb_to_hex(cast(Json, entry.get("color") or {}))
            if role and color and role not in scheme:
                scheme[role] = color
    return scheme


def _collect_shape_style(
    shape: Json, colors: Counter[str], fonts: list[tuple[float, str, bool]]
) -> None:
    ph_type = str(cast(Json, shape.get("placeholder") or {}).get("type") or "")
    is_heading = ph_type in ("TITLE", "CENTERED_TITLE", "SUBTITLE")
    shape_fill = cast(
        Json, cast(Json, shape.get("shapeProperties") or {}).get("shapeBackgroundFill") or {}
    )
    solid = cast(Json, shape_fill.get("solidFill") or {})
    if color := _slides_rgb_to_hex(cast(Json, solid.get("color") or {})):
        colors[color] += 1
    for te in cast(list[Json], cast(Json, shape.get("text") or {}).get("textElements") or []):
        style = cast(Json, cast(Json, te.get("textRun") or {}).get("style") or {})
        fg_obj = cast(Json, style.get("foregroundColor") or {})
        if color := _slides_rgb_to_hex(cast(Json, fg_obj.get("opaqueColor") or {})):
            colors[color] += 1
        if family := str(style.get("fontFamily") or "").strip():
            size_mag = float(cast(Json, style.get("fontSize") or {}).get("magnitude") or 14.0)
            fonts.append((size_mag, family, is_heading or size_mag >= 22.0))


def _style_from_google_slides(presentation: Mapping[str, Any]) -> ReferenceDeckStyle:
    scheme = _slides_color_scheme(presentation)
    bg_hex: str | None = None
    colors: Counter[str] = Counter()
    fonts: list[tuple[float, str, bool]] = []
    pages: list[Json] = [
        *cast(list[Json], presentation.get("slides") or []),
        *cast(list[Json], presentation.get("layouts") or []),
        *cast(list[Json], presentation.get("masters") or []),
    ]
    for page in pages:
        bg_fill = cast(
            Json, cast(Json, page.get("pageProperties") or {}).get("pageBackgroundFill") or {}
        )
        solid = cast(Json, bg_fill.get("solidFill") or {})
        if bg_hex is None and (color := _slides_rgb_to_hex(cast(Json, solid.get("color") or {}))):
            bg_hex = color
        for element in cast(list[Json], page.get("pageElements") or []):
            if shape := cast(Json, element.get("shape") or {}):
                _collect_shape_style(shape, colors, fonts)

    resolved_bg = bg_hex or scheme.get("LIGHT1") or _DEFAULT_BG_HEX
    overrides: dict[str, str] = {}
    if "ACCENT1" in scheme:
        overrides["primary"] = scheme["ACCENT1"]
    if "ACCENT2" in scheme:
        overrides["accent"] = scheme["ACCENT2"]
    text_role = "LIGHT1" if _relative_luminance(resolved_bg) < 0.35 else "DARK1"
    if text_role in scheme:
        overrides["text"] = scheme[text_role]
    ordered = [color for color, _ in colors.most_common()]
    primary_hex, accent_hex, text_hex = _resolve_palette(resolved_bg, ordered, overrides)
    heading_candidates = [family for _, family, is_head in sorted(fonts, reverse=True) if is_head]
    body_candidates = [family for _, family, is_head in fonts if not is_head]
    body_font = (
        body_candidates[0]
        if body_candidates
        else (heading_candidates[0] if heading_candidates else _DEFAULT_FONT)
    )
    heading_font = heading_candidates[0] if heading_candidates else body_font
    return ReferenceDeckStyle(
        resolved_bg, primary_hex, accent_hex, text_hex, heading_font, body_font, "google_slides"
    )
