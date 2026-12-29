"""ParkedPages.show turns every non-200 response into CloudComputerError, even without JSON."""

import httpx
import pytest

from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize(
    ("status", "body", "headers", "expected"),
    [
        (502, b"<html>Bad Gateway</html>", {"content-type": "text/html"}, "That page is gone."),
        (503, b"", {}, "That page is gone."),
        (500, b'["not-an-object"]', {"content-type": "application/json"}, "That page is gone."),
        (
            404,
            b'{"error": "Tab was closed."}',
            {"content-type": "application/json"},
            "Tab was closed.",
        ),
    ],
)
async def test_parked_show_raises_cloud_computer_error_on_non_200_responses(
    status: int, body: bytes, headers: dict[str, str], expected: str
) -> None:
    def respond(_: httpx.Request) -> httpx.Response:
        return httpx.Response(status, content=body, headers=headers)

    computer = CloudComputer(
        "http://cloud.test", "test-key", transport=httpx.MockTransport(respond)
    )
    try:
        with pytest.raises(CloudComputerError, match=expected):
            await computer.parked.show("parked-1", task_id="task-1")
    finally:
        await computer.aclose()
