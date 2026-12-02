"""A send to Langfuse that fails says whether Langfuse may have taken it all the same: certainly
not when the request never reached it or it answered that it didn't take it, and maybe when the
request went out and its answer was lost or broken, so the copier never sends it again."""

import asyncio
from collections.abc import Callable

import httpx
import pytest

from atlas.integrations.langfuse import Langfuse, LangfuseUnavailable
from atlas.langfuse_config import LangfuseSettings

type Handle = Callable[[httpx.Request], httpx.Response]


def _failure(handle: Handle) -> LangfuseUnavailable:
    async def send() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
            await Langfuse(LangfuseSettings("http://langfuse.test", "pk", "sk"), http).send_spans(
                {"resourceSpans": []}
            )

    with pytest.raises(LangfuseUnavailable) as raised:
        asyncio.run(send())
    return raised.value


def _raising(kind: type[httpx.TransportError]) -> Handle:
    def handle(request: httpx.Request) -> httpx.Response:
        raise kind("it went wrong", request=request)

    return handle


@pytest.mark.parametrize(
    ("kind", "uncertain"),
    [
        (httpx.ConnectError, False),
        (httpx.ConnectTimeout, False),
        (httpx.PoolTimeout, False),
        (httpx.ProxyError, False),
        (httpx.UnsupportedProtocol, False),
        (httpx.ReadTimeout, True),
        (httpx.WriteTimeout, True),
        (httpx.ReadError, True),
        (httpx.WriteError, True),
        (httpx.CloseError, True),
        (httpx.RemoteProtocolError, True),
        (httpx.LocalProtocolError, True),
    ],
)
def test_a_request_that_failed_on_its_way_says_whether_langfuse_may_have_taken_it(
    kind: type[httpx.TransportError], uncertain: bool
) -> None:
    failure = _failure(_raising(kind))

    assert failure.uncertain is uncertain
    assert not failure.refused


@pytest.mark.parametrize(
    ("status", "uncertain", "refused"),
    [
        (400, False, True),
        (401, False, False),
        (404, False, False),
        (408, False, False),
        (413, False, False),
        (422, False, True),
        (429, False, False),
        (503, False, False),
        (301, False, False),
        (308, False, False),
        (303, True, False),
        (500, True, False),
        (502, True, False),
        (504, True, False),
    ],
)
def test_an_answer_says_whether_langfuse_may_have_taken_it(
    status: int, uncertain: bool, refused: bool
) -> None:
    failure = _failure(lambda request: httpx.Response(status, text="answered so"))

    assert (failure.uncertain, failure.refused) == (uncertain, refused)


def test_a_success_that_is_not_json_was_not_taken_by_langfuse() -> None:
    failure = _failure(lambda request: httpx.Response(200, text="<html>a page</html>"))

    assert not failure.uncertain and not failure.refused
