"""Where Atlas browses, read from the profile's config: its cloud computer, Atlas's Chrome on the
user's own computer, or nowhere; and the client the engine is given for it."""

from atlas import paths
from atlas.integrations.cloud_computer_config import (
    browser_configured,
    cloud_computer_configured,
    cloud_computer_from_config,
    where_atlas_browses,
)
from tests.api.cloud_computers import name_atlas_chrome, name_cloud_computer


def test_a_profile_with_neither_browses_nowhere_and_is_given_no_client() -> None:
    assert where_atlas_browses() == "none"
    assert not browser_configured()
    assert not cloud_computer_configured()
    assert cloud_computer_from_config() is None


def test_a_profile_with_atlas_chrome_browses_there_with_no_whole_cloud_computer() -> None:
    name_atlas_chrome("http://127.0.0.1:8791")

    assert where_atlas_browses() == "atlas_chrome"
    assert browser_configured()
    assert not cloud_computer_configured()
    client = cloud_computer_from_config()
    assert client is not None
    assert client.address == "http://127.0.0.1:8791"
    # Nothing wakes Atlas's Chrome: it runs beside the engine.
    assert not client.wake_recovery.enabled


def test_atlas_chrome_named_without_its_key_is_no_browser() -> None:
    name_atlas_chrome()
    paths.atlas_chrome_key().unlink()

    assert where_atlas_browses() == "none"
    assert cloud_computer_from_config() is None


def test_a_cloud_computer_wins_when_both_are_set() -> None:
    name_atlas_chrome()
    name_cloud_computer("http://10.0.1.23:8790")

    assert where_atlas_browses() == "cloud_computer"
    assert cloud_computer_configured()
    client = cloud_computer_from_config()
    assert client is not None
    assert client.address == "http://10.0.1.23:8790"
