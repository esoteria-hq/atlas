"""The credentials memory never keeps: a value Atlas configured or a trusted transport saw
(`credential_values`), or a key by its shape (`credential_shapes`), which the user may paste though
Atlas never saw it."""

from atlas.credential_shapes import CREDENTIAL_PATTERN
from atlas.credential_values import contains, redact_values
from atlas.pci_scrub import (
    holds_pci,
    redact_pattern_through_invisible,
    scrub_pci,
    strip_invisible,
)

# What stands where a credential was, the word `text_security` masks with too.
MASK = "[REDACTED]"


def holds_a_credential(text: str) -> bool:
    """True when `text` holds a credential Atlas knows, a key by its shape, or PCI data."""
    if contains(text) or holds_pci(text):
        return True
    return (
        CREDENTIAL_PATTERN.search(text) is not None
        or CREDENTIAL_PATTERN.search(strip_invisible(text)) is not None
    )


def masked(text: str) -> str:
    """`text` with every credential or PCI token `holds_a_credential` finds replaced by `MASK`."""
    cleaned = redact_pattern_through_invisible(redact_values(text), CREDENTIAL_PATTERN, MASK)
    return scrub_pci(cleaned, MASK)
