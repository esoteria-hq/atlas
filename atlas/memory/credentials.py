"""The credentials memory never keeps: a value Atlas configured or a trusted transport saw
(`credential_values`), or a key by its shape (`credential_shapes`), which the user may paste though
Atlas never saw it. Memory goes into every new session's prompt and Auto Review never sees its
writes, so every memory writer and every daily record checks here."""

from atlas.credential_shapes import CREDENTIAL_PATTERN
from atlas.credential_values import contains, redact_values

# What stands where a credential was, the word `text_security` masks with too.
MASK = "[REDACTED]"


def holds_a_credential(text: str) -> bool:
    """True when `text` holds a credential Atlas knows or a key by its shape."""
    return contains(text) or CREDENTIAL_PATTERN.search(text) is not None


def masked(text: str) -> str:
    """`text` with every credential `holds_a_credential` finds in it replaced by `MASK`."""
    return CREDENTIAL_PATTERN.sub(MASK, redact_values(text))
