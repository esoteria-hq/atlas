"""A page holding a filled password or payment field Atlas didn't type is refused to the model as
final, in its own category, whichever step meets it: Grok Bot's "a structural preflight refusal is
final" (`box-prompt.ts:40`). Approval can't lift it and retrying won't help; the way on is the
user on the Screen, each field named by its visible label, never its value. The look Atlas takes
at a click's or typing's target before it acts meets it too, and says it the same way."""

import json

import pytest

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI

# The cloud computer's words for the page (`cloud_computer/credentials.py`).
FILLED = (
    "This page contains filled credential or payment fields. "
    "Use Take over to handle private input, then explicitly Hand back."
)


@pytest.mark.parametrize(
    ("tool", "arguments", "refused_at"),
    [
        ("OpenUrl", {"url": "https://portal.example/"}, "/browser/navigate"),
        ("ReadPageElements", {}, "/browser/snapshot"),
        ("ClickElement", {"ref": 5}, "/browser/click"),
        ("ClickElement", {"ref": 5}, "/browser/evidence"),
        ("TypeIntoElement", {"ref": 2, "text": "dana@example.com"}, "/browser/evidence"),
    ],
)
def test_a_page_holding_filled_private_fields_is_refused_as_final(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    tool: str,
    arguments: dict[str, object],
    refused_at: str,
) -> None:
    name_cloud_computer()
    fake_cloud_computer.page(
        "https://portal.example/",
        title="Portal",
        snapshot='[2]<input type="email" />\n[5]<button>Continue</button>',
    )
    fake_cloud_computer.refuse_next(refused_at, 409, FILLED, fields="filled")

    called = run_tool(fake_openai, rpc, tool, arguments)

    said = called.result
    assert said.get("category") == "filled_private_fields", said
    words = str(said["error"])
    for meant in ("final", "approval can't lift it", "RequestTakeOver", "never its value"):
        assert meant in words, (meant, words)
    # Grok Bot's "Never route around the check" (`system-prompt.ts:793`): live, a chat curled the
    # refused page, pressed its button with a POST and read its password from the source.
    for meant in ("Never route around it", "Shell", "CDP", "the page's source"):
        assert meant in words, (meant, words)
    assert "Tool execution failed" not in json.dumps(said), said
