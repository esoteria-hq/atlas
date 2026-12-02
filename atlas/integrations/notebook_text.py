"""A Jupyter notebook as the words a reader sees: each cell in order, Markdown as written, code
fenced with the notebook's language, each text output cut to 2,000 characters and a picture output
named, not read. Runs only in `file_parse`'s disposable process."""

import json
import re
from typing import cast

from atlas.integrations.json_shapes import json_list, json_object

type Json = dict[str, object]

OUTPUT_CHARS = 2_000
# The colours a kernel writes into tracebacks and printed text.
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def notebook_text(content: bytes) -> str:
    """Raises ValueError for a file that isn't a notebook Atlas reads (format 4 or later)."""
    try:
        notebook: object = json.loads(content)
    except ValueError as error:
        raise ValueError("This notebook isn't valid JSON.") from error
    cells = json_object(notebook).get("cells")
    if not isinstance(cells, list):
        raise ValueError("Atlas reads Jupyter notebooks saved in format 4 or later.")
    language = _language(json_object(notebook).get("metadata"))
    parts: list[str] = []
    for cell in map(json_object, cast(list[object], cells)):
        source = _joined(cell.get("source")).strip("\n")
        if cell.get("cell_type") != "code":
            parts.append(source)
            continue
        if source.strip():
            parts.append(_fenced(source, language))
        parts.extend(_output(json_object(output)) for output in json_list(cell.get("outputs")))
    return "\n\n".join(part for part in parts if part.strip())


def _output(output: Json) -> str:
    kind = output.get("output_type")
    if kind == "stream":
        text = _joined(output.get("text"))
    elif kind == "error":
        traceback = json_list(output.get("traceback"))
        text = (
            "\n".join(str(line) for line in traceback)
            if traceback
            else f"{output.get('ename', 'Error')}: {output.get('evalue', '')}"
        )
    else:
        data = json_object(output.get("data"))
        picture = next((key for key in data if key.startswith("image/")), None)
        if picture is not None:
            return f"Output: a picture ({picture}), not read."
        text = _joined(data.get("text/plain"))
    text = _ANSI.sub("", text)
    if not text.strip():
        return ""
    if len(text) > OUTPUT_CHARS:
        left_out = len(text) - OUTPUT_CHARS
        text = f"{text[:OUTPUT_CHARS].rstrip(chr(10))}\n[{left_out:,} more characters left out]"
    return "Output:\n" + _fenced(text.rstrip("\n"), "")


def _fenced(text: str, language: str) -> str:
    """Fenced longer than any run of backticks inside, so the text can't close it."""
    fence = "```"
    while fence in text:
        fence += "`"
    return f"{fence}{language}\n{text}\n{fence}"


def _language(metadata: object) -> str:
    for key, field in (("language_info", "name"), ("kernelspec", "language")):
        found = json_object(json_object(metadata).get(key)).get(field)
        if isinstance(found, str):
            return found
    return ""


def _joined(source: object) -> str:
    """A notebook keeps text as one string or a list of lines."""
    if isinstance(source, str):
        return source
    return "".join(str(line) for line in json_list(source))
