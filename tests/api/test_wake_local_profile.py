"""Only the profile created by local setup follows the host's sleep clock."""

from atlas import paths
from atlas.api.wake_catch_up import local_sleep_gauge


def test_the_desktop_connection_marks_a_self_hosted_install() -> None:
    assert local_sleep_gauge() is None
    paths.client_file().write_text('{"server_url":"https://hosted.example"}')
    assert local_sleep_gauge() is None
    paths.client_file().write_text('{"server_url":"http://127.0.0.1:8000","self_hosted":true}')
    assert local_sleep_gauge() is not None


def test_unreadable_connection_data_never_blocks_engine_startup() -> None:
    for text in ("{", "[]", '{"self_hosted":"true"}'):
        paths.client_file().write_text(text)
        assert local_sleep_gauge() is None
