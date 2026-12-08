"""The engine's log never keeps a credential: each record is scrubbed before any handler sees it."""

import logging
from collections.abc import Iterator

import pytest

from atlas import credential_logging
from atlas.connect_command import code

CONNECT_CODE = code("http://192.168.1.20:8700", "Zq8mVvK2pN7xR4tW9yL3aBcDeFgHiJkLmNoP")


@pytest.fixture
def logged(caplog: pytest.LogCaptureFixture) -> Iterator[pytest.LogCaptureFixture]:
    before = logging.getLogRecordFactory()
    credential_logging.install()
    caplog.set_level(logging.INFO, logger="atlas.test")
    yield caplog
    logging.setLogRecordFactory(before)


@pytest.mark.parametrize(
    ("line", "secret"),
    [
        ("GET /oauth/callback?state=s1&code=4/0AfJohXkqXYZ123abc HTTP/1.1", "4/0AfJohXkqXYZ123abc"),
        ("returned to https://127.0.0.1:8700/?code=sekrit-code_9&scope=mail", "sekrit-code_9"),
        ("token=Zq8mVvK2pN7xR4tW9yL3", "Zq8mVvK2pN7xR4tW9yL3"),
        ("GET /verify?token=8f3a91c2d4e5&utm_source=mail HTTP/1.1", "8f3a91c2d4e5"),
        ("client wrote token: Zq8mVvK2pN7xR4tW9yL3", "Zq8mVvK2pN7xR4tW9yL3"),
        ('{"server_url": "http://127.0.0.1:8700", "token": "Zq8mVvK2pN7x"}', "Zq8mVvK2pN7x"),
        (f"pasted {CONNECT_CODE} into the app", CONNECT_CODE.removeprefix("atlas1_")),
    ],
)
def test_a_credential_in_a_log_line_is_scrubbed(
    logged: pytest.LogCaptureFixture, line: str, secret: str
) -> None:
    logging.getLogger("atlas.test").info("%s", line)

    (record,) = logged.records
    assert secret not in record.getMessage()
    assert "[REDACTED]" in record.getMessage()


def test_a_scrubbed_token_leaves_the_rest_of_its_link(logged: pytest.LogCaptureFixture) -> None:
    logging.getLogger("atlas.test").info("GET /verify?token=8f3a91c2d4e5&utm_source=mail HTTP/1.1")

    (record,) = logged.records
    assert record.getMessage() == "GET /verify?token=[REDACTED]&utm_source=mail HTTP/1.1"
