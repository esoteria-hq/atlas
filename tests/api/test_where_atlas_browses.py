"""The desktop hears where Atlas browses, on `screen.state` for a chat and on `browser.health`
with none: Atlas's Chrome, nowhere, or its cloud computer, which the wire leaves unsaid."""

from collections.abc import Callable

import pytest

from tests.api.cloud_computers import name_atlas_chrome, name_cloud_computer
from tests.api.rpc import Rpc


def _nothing_named() -> None:
    pass


@pytest.mark.parametrize(
    ("named", "heard"),
    [
        (_nothing_named, "none"),
        (name_atlas_chrome, "atlas_chrome"),
        (name_cloud_computer, None),
    ],
)
def test_the_desktop_hears_where_atlas_browses(
    rpc: Rpc, named: Callable[[], None], heard: str | None
) -> None:
    named()

    assert rpc.call("screen.state", {"session_id": "a-chat"}).get("browser") == heard
    assert rpc.call("browser.health").get("browser") == heard
