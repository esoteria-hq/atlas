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
    text = path.read_text(encoding="utf-8")
    kept = _parsed.get(path)
    if kept is not None and kept[0] == text:
        return copy.deepcopy(kept[1])
    document = cast(dict[str, Any], yaml.safe_load(text) or {})
    if len(_parsed) >= 64:
        _parsed.clear()
    _parsed[path] = (text, copy.deepcopy(document))
    return document


# Each file's last parse, with the text it was parsed from: Windows has no status change time, and a
# same-size write in one tick leaves the file times as they were.
_parsed: dict[Path, tuple[str, dict[str, Any]]] = {}


def section(document: dict[str, Any], name: str) -> dict[str, Any]:
    """The document's mapping under `name`; empty when it has none."""
    return cast(dict[str, Any], document.get(name) or {})


# Changes to what the model is sent, each off until config.yaml's `token_trials:` switches it on.
TOKEN_TRIALS = (
    "task_note_definitions_in_prompt",
    "browser_history_compaction",
    "parallel_subscription_tools",
    "compact_skills_catalog",
    "lean_eager_tools",
    "compact_tool_results",
    "compact_system_prompt",
)
