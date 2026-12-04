"""The address of the user's own model server as they type it (`model_providers.server_address`):
http or https only, never a sign-in or a query in it, kept without a trailing slash, and plain
http to another computer flagged so the user is warned."""

import pytest

from atlas.model_providers import AddressRefused, server_address


@pytest.mark.parametrize(
    ("typed", "kept"),
    [
        ("http://127.0.0.1:11434", "http://127.0.0.1:11434"),
        ("http://localhost:11434/", "http://localhost:11434"),
        ("  http://localhost:1234/v1/  ", "http://localhost:1234/v1"),
        ("localhost:11434", "http://localhost:11434"),
        ("http://[::1]:8080", "http://[::1]:8080"),
        ("https://models.example.com/v1", "https://models.example.com/v1"),
    ],
)
def test_an_address_is_kept_plain(typed: str, kept: str) -> None:
    assert server_address(typed).url == kept


@pytest.mark.parametrize(
    ("typed", "exposed"),
    [
        ("http://127.0.0.1:11434", False),
        ("http://localhost:11434", False),
        ("http://[::1]:8080", False),
        ("https://192.168.1.20:11434", False),
        ("http://192.168.1.20:11434", True),
        ("http://gpu-box.local:8000/v1", True),
    ],
)
def test_plain_http_to_another_computer_is_flagged(typed: str, *, exposed: bool) -> None:
    assert server_address(typed).exposed is exposed


@pytest.mark.parametrize(
    ("typed", "words"),
    [
        ("", "Type the address of your model server"),
        ("ftp://192.168.1.20", "starting with http:// or https://"),
        ("http://", "Type the address of your model server"),
        ("http://dana:secret@192.168.1.20:11434", "Leave the sign-in out of the address"),
        ("http://192.168.1.20:11434/v1?key=abc", "Leave anything after ? or # out"),
        ("http://192.168.1.20:11434/#top", "Leave anything after ? or # out"),
        ("http://192.168.1.20:11434/v 1", "one line with no spaces"),
        ("http://192.168.1.20:99999", "That address's port isn't a number Atlas can reach"),
    ],
)
def test_an_address_atlas_cant_use_is_refused_in_plain_words(typed: str, words: str) -> None:
    with pytest.raises(AddressRefused, match=words.replace("?", r"\?")):
        server_address(typed)
