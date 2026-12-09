"""The words of the formats people still send that need no converter: RTF, OpenDocument text,
presentations and spreadsheets, calendar invites (.ics) and contact cards (.vcf), and a zip's list
of files. Run only inside the disposable parser process (`file_parse`), on bytes already within its
limits."""

import io
import re
import zipfile
from collections.abc import Iterator

from defusedxml import ElementTree

_TEXT = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
_TABLE = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
# RTF groups whose words are the file's machinery, never its text.
_HIDDEN = ("fonttbl", "colortbl", "stylesheet", "info", "pict", "header", "footer")
_RTF_TOKEN = re.compile(r"\\([a-z]+)(-?\d+)? ?|\\'([0-9a-f]{2})|\\([^a-z])|([{}])|([^\\{}]+)", re.I)


def rtf_text(content: bytes) -> str:
    """An RTF file's words: its paragraphs and tabs kept, its control words, font and colour
    tables and pictures dropped."""
    source = content.decode("latin-1")
    out: list[str] = []
    hidden: list[bool] = [False]
    for word, number, hexed, symbol, brace, plain in _RTF_TOKEN.findall(source):
        if brace == "{":
            hidden.append(hidden[-1])
        elif brace == "}":
            if len(hidden) > 1:
                hidden.pop()
        elif hidden[-1]:
            continue
        elif word:
            if word in _HIDDEN or word == "*":
                hidden[-1] = True
            elif word in ("par", "line", "sect", "page"):
                out.append("\n")
            elif word == "tab":
                out.append("\t")
            elif word == "u" and number:
                codepoint = int(number) % 65536
                if not 0xD800 <= codepoint <= 0xDFFF:
                    out.append(chr(codepoint))
        elif symbol == "*":
            hidden[-1] = True
        elif symbol in ("\\", "{", "}"):
            out.append(symbol)
        elif hexed:
            out.append(bytes([int(hexed, 16)]).decode("cp1252", "replace"))
        elif plain:
            out.append(plain.replace("\r", "").replace("\n", ""))
    lines = "".join(out).splitlines()
    return "\n".join(line.strip() for line in lines if line.strip())


def odf_text(content: bytes) -> str:
    """An OpenDocument file's words: headings and paragraphs a line each, a spreadsheet's
    tables as CSV under their names."""
    with zipfile.ZipFile(io.BytesIO(content)) as package:
        root = ElementTree.fromstring(package.read("content.xml"))
    lines: list[str] = []
    # A table's paragraphs are its cells', read with its rows.
    in_tables = {id(each) for table in root.iter(_TABLE + "table") for each in table.iter()}
    for element in root.iter():
        if element.tag == _TABLE + "table":
            lines.append(f"# {element.get(_TABLE + 'name') or 'Sheet'}")
            for row in element.iter(_TABLE + "table-row"):
                cells = [_words(cell) for cell in row.iter(_TABLE + "table-cell")]
                if any(cells):
                    lines.append(",".join(_csv(cell) for cell in cells))
        elif element.tag in (_TEXT + "h", _TEXT + "p") and id(element) not in in_tables:
            if words := _words(element):
                lines.append(words)
    return "\n".join(lines)


def _words(element: object) -> str:
    return " ".join("".join(element.itertext()).split())  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType, reportAttributeAccessIssue] - an ElementTree element from either XML parser, untyped


def _csv(cell: str) -> str:
    return f'"{cell.replace(chr(34), chr(34) * 2)}"' if any(c in cell for c in ',"\n') else cell


def zip_listing(content: bytes, name: str) -> str:
    """What a zip holds: each file with its size, and how to read one."""
    with zipfile.ZipFile(io.BytesIO(content)) as package:
        members = [member for member in package.infolist() if not member.is_dir()]
    lines = [f"{name} holds {len(members)} file{'s' if len(members) != 1 else ''}:"]
    lines.extend(f"- {member.filename} ({member.file_size} bytes)" for member in members)
    lines.append("Read one with inside, by its name as listed.")
    return "\n".join(lines)


def calendar_text(content: bytes) -> str:
    """A calendar invite's events: each one's title, start and end, where, who organizes and who
    is invited, and what it says."""
    lines: list[str] = []
    for event in _blocks(content, "VEVENT"):
        lines.append(f"Event: {_value(event, 'SUMMARY') or '(no title)'}")
        for label, key in (("Starts", "DTSTART"), ("Ends", "DTEND")):
            if found := _first(event, key):
                lines.append(f"{label}: {_moment(*found)}")
        if where := _value(event, "LOCATION"):
            lines.append(f"Where: {where}")
        if organizer := _first(event, "ORGANIZER"):
            lines.append(f"Organizer: {_person(*organizer)}")
        invited = [_person(*each) for each in event if each[0] == "ATTENDEE"]
        if invited:
            lines.append("Invited: " + "; ".join(invited))
        if said := _value(event, "DESCRIPTION"):
            lines.append(f"Says: {said}")
        lines.append("")
    return "\n".join(lines).strip()


def contacts_text(content: bytes) -> str:
    """A contact card's contacts: each one's name, organization, title, emails, phones and
    address."""
    labels = (
        ("FN", "Name"),
        ("ORG", "Organization"),
        ("TITLE", "Title"),
        ("EMAIL", "Email"),
        ("TEL", "Phone"),
        ("ADR", "Address"),
        ("NOTE", "Note"),
    )
    lines: list[str] = []
    for card in _blocks(content, "VCARD"):
        for key, label in labels:
            for prop, _, value in card:
                if prop == key and value.strip(" ;"):
                    lines.append(f"{label}: {' '.join(value.replace(';', ' ').split())}")
        lines.append("")
    return "\n".join(lines).strip()


type _Prop = tuple[str, dict[str, str], str]


def _blocks(content: bytes, kind: str) -> Iterator[list[_Prop]]:
    """Each BEGIN:`kind` … END:`kind` block's properties, unfolded."""
    unfolded: list[str] = []
    for line in content.decode("utf-8", "replace").splitlines():
        if line[:1] in (" ", "\t") and unfolded:
            unfolded[-1] += line[1:]
        else:
            unfolded.append(line)
    block: list[_Prop] | None = None
    for line in unfolded:
        if line.upper() == f"BEGIN:{kind}":
            block = []
        elif line.upper() == f"END:{kind}" and block is not None:
            yield block
            block = None
        elif block is not None and ":" in line:
            head, _, value = line.partition(":")
            name, *params = head.split(";")
            given = dict(p.split("=", 1) for p in params if "=" in p)
            block.append(
                (name.upper(), {k.upper(): v for k, v in given.items()}, _unescaped(value))
            )


def _unescaped(value: str) -> str:
    return value.replace("\\n", "\n").replace("\\N", "\n").replace("\\,", ",").replace("\\;", ";")


def _first(props: list[_Prop], key: str) -> tuple[str, dict[str, str], str] | None:
    return next((each for each in props if each[0] == key), None)


def _value(props: list[_Prop], key: str) -> str:
    found = _first(props, key)
    return " ".join(found[2].split()) if found else ""


def _moment(_: str, params: dict[str, str], value: str) -> str:
    """An iCalendar date or time as people read it: `2026-11-04 15:00 UTC`."""
    digits = value.strip()
    if len(digits) >= 8 and digits[:8].isdigit():
        day = f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
        if len(digits) >= 13 and digits[8] == "T":
            moment = f"{day} {digits[9:11]}:{digits[11:13]}"
            zone = "UTC" if digits.endswith("Z") else params.get("TZID", "")
            return f"{moment} {zone}".strip()
        return day
    return digits


def _person(_: str, params: dict[str, str], value: str) -> str:
    address = value.removeprefix("mailto:").removeprefix("MAILTO:")
    name = params.get("CN", "").strip('"')
    return f"{name} <{address}>" if name else address
