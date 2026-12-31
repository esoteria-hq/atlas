"""What a model wrote, made clean as it arrives: a call's arguments as JSON every reader takes, and
model-internal markup (DeepSeek DSML tags and OpenAI/Codex PUA citation markers) taken out of its
words."""

import json
import re
from typing import Any, cast

# DeepSeek's special tokens use the full-width bar (U+FF5C), or a plain one.
_DSML_TAG = re.compile(r"<\s*/?\s*[｜|]+\s*DSML\s*[｜|]+[^<>]*(?:>|$)")
# OpenAI / Codex native web search emits Private Use Area citation markers (\ue200cite...\ue201).
_PUA_MARKERS = re.compile(r"\ue200[^\ue200\ue201]*\ue201|[\ue200-\ue206]")
_SPACE_BEFORE_PUNCT = re.compile(r"[ \t]+([,.;:!?\)\]])")
_DOUBLE_SPACE = re.compile(r" {2,}")


def _has_pua_in_json(raw: str) -> bool:
    return any("\ue200" <= ch <= "\ue206" for ch in raw) or "\\ue20" in raw.lower()


def _strip_pua(text: str) -> str:
    if not any("\ue200" <= ch <= "\ue206" for ch in text):
        return text
    lines: list[str] = []
    for line in text.split("\n"):
        if any("\ue200" <= ch <= "\ue206" for ch in line):
            cleaned = _PUA_MARKERS.sub("", line)
            cleaned = _SPACE_BEFORE_PUNCT.sub(r"\1", cleaned)
            cleaned = _DOUBLE_SPACE.sub(" ", cleaned)
            lines.append(cleaned)
        else:
            lines.append(line)
    return "\n".join(lines)


def json_cleaned(arguments: str) -> str:
    """A call's `arguments` as strict JSON with model-internal markup taken out of its words:
    unchanged, byte for byte, when they already are; unchanged when they aren't JSON at all, so the
    call is refused as before."""
    try:
        parsed: object = json.loads(arguments)
    except ValueError:
        try:
            parsed = json.loads(arguments, strict=False)
        except ValueError:
            return arguments
    else:
        if "DSML" not in arguments and not _has_pua_in_json(arguments):
            return arguments
    return json.dumps(_cleaned(parsed), ensure_ascii=False)


def text_without_dsml(text: str) -> str:
    """The words of a reply with DeepSeek DSML tags and OpenAI/Codex PUA citation markers taken
    out."""
    return _strip_pua(_DSML_TAG.sub("", text))


def _cleaned(value: object) -> object:
    if isinstance(value, str):
        return text_without_dsml(value)
    if isinstance(value, list):
        return [_cleaned(item) for item in cast(list[Any], value)]
    if isinstance(value, dict):
        return {key: _cleaned(item) for key, item in cast(dict[str, Any], value).items()}
    return value
