"""Reading a YAML settings file (config.yaml, models.yaml) as a mapping, kept parsed until the file
changes: every model request asks each tool whether it is configured, and each asking parsed it."""

import copy
import stat
import time
from pathlib import Path
from typing import Any, cast

import yaml


def load(path: Path) -> dict[str, Any]:
    """The YAML file's settings, parsed again only once the file is replaced or written: every
    model request asks each tool whether it is configured, and each asking parsed config.yaml."""
    try:
        status = path.stat()
    except OSError:
        return {}
    if not stat.S_ISREG(status.st_mode):
        return {}
    seen = (status.st_ino, status.st_size, status.st_mtime_ns, status.st_ctime_ns)
    kept = _parsed.get(path)
    if kept is not None and kept[0] == seen:
        return copy.deepcopy(kept[1])
    document = cast(dict[str, Any], yaml.safe_load(path.read_text()) or {})
    if status.st_mtime_ns <= time.time_ns() - _SETTLING_NS:
        if len(_parsed) >= 64:
            _parsed.clear()
        _parsed[path] = (seen, copy.deepcopy(document))
    return document


# Each file's last parse, with the inode, size and times it was parsed at.
_parsed: dict[Path, tuple[tuple[int, int, int, int], dict[str, Any]]] = {}
# File times move in coarse ticks, so a second same-size write in the tick of the first leaves
# them as they were: a file written this recently is parsed every time.
_SETTLING_NS = 2_000_000_000


def section(document: dict[str, Any], name: str) -> dict[str, Any]:
    """The document's mapping under `name`; empty when it has none."""
    return cast(dict[str, Any], document.get(name) or {})
