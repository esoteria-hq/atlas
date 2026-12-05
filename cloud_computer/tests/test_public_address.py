"""Which addresses are public, as the Cloud route and the feed reader judge them: exactly the
shared examples in `tests/public_addresses.json`, which the desktop's Mac route passes too."""

import ipaddress
import json
from pathlib import Path

import pytest

from cloud_computer.public_address import is_public

_EXAMPLES = json.loads((Path(__file__).parent / "public_addresses.json").read_text())
_TWINS = (
    "change public_address.py and desktop/src/main/mac-route/public-address.ts together, and"
    " tests/public_addresses.json with them: both sides pass that file"
)


@pytest.mark.parametrize(
    "address", [each["address"] for each in _EXAMPLES["public"]], ids=lambda a: str(a)
)
def test_a_public_address_is_taken(address: str) -> None:
    assert is_public(ipaddress.ip_address(address)), _TWINS


@pytest.mark.parametrize(
    "address", [each["address"] for each in _EXAMPLES["refused"]], ids=lambda a: str(a)
)
def test_a_private_reserved_or_wrapped_address_is_refused(address: str) -> None:
    assert not is_public(ipaddress.ip_address(address)), _TWINS
