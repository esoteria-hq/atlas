"""Mask known values in a notebook's reading copy before its parser shortens cell output."""

import json
from typing import cast

from atlas.text_security import redact


def reading_copy(content: bytes) -> bytes:
    """Keep the original upload intact; never send the credential registry to the parser."""
    try:
        original: object = json.loads(content)
        masked = _masked(original)
        return content if masked == original else json.dumps(masked, ensure_ascii=False).encode()
    except (ValueError, RecursionError):
        return content  # The normal parser returns the malformed-file failure.


def _masked(value: object) -> object:
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, list):
        parts = cast(list[object], value)
        # Notebook text can be one string or a list of fragments joined by its reader.
        if all(isinstance(part, str) for part in parts):
            joined = "".join(str(part) for part in parts)
            scrubbed = redact(joined)
            return [scrubbed] if scrubbed != joined else parts
        return [_masked(part) for part in parts]
    if isinstance(value, dict):
        return {key: _masked(part) for key, part in cast(dict[str, object], value).items()}
    return value
