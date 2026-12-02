"""A test client for the profile's API that carries the profile's token, as the desktop does,
and a token-free browser beside it."""

from collections.abc import Generator
from contextlib import contextmanager

from fastapi.testclient import TestClient
from starlette.types import ASGIApp

from atlas.api import auth

REP_TOKEN = "rep-token"


def rep_client(app: ASGIApp) -> TestClient:
    """Store REP_TOKEN as the profile's token and send it on every request."""
    auth.save_token(REP_TOKEN)
    return TestClient(app, headers={"Authorization": f"Bearer {REP_TOKEN}"})


@contextmanager
def browser_beside(client: TestClient) -> Generator[TestClient]:
    """A token-free browser (a sign-in's return, a shared link) served on the event loop of the
    engine `client` runs, as a real browser's requests are. A TestClient of its own would serve
    each request on a new event loop in another thread, using the engine's one SQLite connection
    from two threads at once."""
    browser = TestClient(client.app)
    browser.portal = client.portal
    try:
        yield browser
    finally:
        browser.close()
