"""Reading a YAML settings file (config.yaml, models.yaml) as a mapping, kept parsed until the file
changes: every model request asks each tool whether it is configured, and each asking parsed it."""

import copy
import stat
from pathlib import Path
from typing import Any, cast

import yaml


def load(path: Path) -> dict[str, Any]:
    """The YAML file's settings, parsed again only once its text changes: every model request asks
    each tool whether it is configured, and each asking parsed config.yaml."""
    try:
        status = path.stat()
    except OSError:
        return {}
    if not stat.S_ISREG(status.st_mode):
        return {}
    text = path.read_text()
    kept = _parsed.get(path)
    if kept is not None and kept[0] == text:
        return copy.deepcopy(kept[1])
    document = cast(dict[str, Any], yaml.safe_load(text) or {})
    if len(_parsed) >= 64:
        _parsed.clear()
    _parsed[path] = (text, copy.deepcopy(document))
    return document


# Each file's last parse, with the text it was parsed from. The text, not the file's status, tells
# a rewrite apart: Windows has no status change time, and a same-size write in one tick of the
# file times leaves the rest as they were. Reading a few KB costs well under a parse.
_parsed: dict[Path, tuple[str, dict[str, Any]]] = {}


def section(document: dict[str, Any], name: str) -> dict[str, Any]:
    """The document's mapping under `name`; empty when it has none."""
    return cast(dict[str, Any], document.get(name) or {})
