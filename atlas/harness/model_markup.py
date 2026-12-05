"""What a model wrote, made clean as it arrives: a call's arguments as JSON every reader takes, and
DeepSeek's tool-call markup (DSML) taken out of its words."""

import json
import re
from typing import Any, cast

# The full-width bar (U+FF5C) DeepSeek's special tokens use, or a plain one; doubled, spaced, or
# cut off where the words end.
_DSML_TAG = re.compile(r"<\s*/?\s*[｜|]+\s*DSML\s*[｜|]+[^<>]*(?:>|$)")


def json_cleaned(arguments: str) -> str:
    """A call's `arguments` as strict JSON with every DSML tag taken out of its words: unchanged,
    byte for byte, when they already are; unchanged when they aren't JSON at all, so the call is
    refused as before."""
    try:
        parsed: object = json.loads(arguments)
    except ValueError:
        try:
            parsed = json.loads(arguments, strict=False)
        except ValueError:
            return arguments
    else:
        if "DSML" not in arguments:
            return arguments
    return json.dumps(_cleaned(parsed), ensure_ascii=False)


def text_without_dsml(text: str) -> str:
    """The words of a reply with every DSML tag taken out."""
    return _DSML_TAG.sub("", text)


def _cleaned(value: object) -> object:
    if isinstance(value, str):
        return text_without_dsml(value)
    if isinstance(value, list):
        return [_cleaned(item) for item in cast(list[Any], value)]
    if isinstance(value, dict):
        return {key: _cleaned(item) for key, item in cast(dict[str, Any], value).items()}
    return value
