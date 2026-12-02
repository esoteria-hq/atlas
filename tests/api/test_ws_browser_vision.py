"""Atlas looks at a picture of the page in front: LookAtPage, which its computerUse Subagent
calls, shows the model one picture with the question, in a side call, and only the answer goes
back into the run."""

import base64
import io
import json
from contextlib import closing

from PIL import Image

from atlas.harness.vision import VISION_INSTRUCTIONS
from atlas.store.db import connect
from atlas.store.usage import model_calls
from atlas.tools.cloud_computer import NUMBERED_PICTURE as NUMBERED
from atlas.tools.untrusted import FROM_THE_WEB
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.test_ws_browser import PRICING, PRICING_SNAPSHOT
from tests.api.tool_runs import Called, browse, subagent_steps, tool_output
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, prompt_sent
from tests.fakes.side_calls import is_vision_call


def page_picture(kind: str = "JPEG") -> str:
    """A picture of the page, base64, saved as `kind` (a Pillow format name)."""
    saved = io.BytesIO()
    Image.new("RGB", (64, 40), (240, 240, 240)).save(saved, kind)
    return base64.b64encode(saved.getvalue()).decode()


# The page in front, as the cloud computer's Chrome pictures it: a JPEG, base64, small enough that
# it goes to the model as it is.
JPEG = page_picture()
QUESTION = "How many seats does the chart show for March?"
ANSWER = "The chart shows 42 seats in March."


def looked(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    picture: str = JPEG,
) -> Called:
    """A run that opens the pricing page, then looks at it (a picture saved as `picture`) with
    QUESTION, in the chat's computerUse Subagent: its call, step and session."""
    name_cloud_computer()
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot=PRICING_SNAPSHOT)
    fake_cloud_computer.picture = picture
    fake_openai.reply(ANSWER, when=is_vision_call)
    browse(
        fake_openai,
        rpc,
        QUESTION,
        ToolCall("OpenUrl", {"url": PRICING}, call_id="call-0"),
        ToolCall("LookAtPage", {"question": QUESTION}, call_id="call-1"),
    )
    [child] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    return Called(tool_output(fake_openai, "call-1"), subagent_steps(rpc)[-1], child["session_id"])


def test_browser_vision_shows_the_model_one_picture_of_the_page_with_the_question(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    called = looked(fake_openai, rpc, fake_cloud_computer)

    (vision,) = [body for body in fake_openai.side_requests if is_vision_call(body)]
    assert prompt_sent(vision) == VISION_INSTRUCTIONS
    assert conversation(vision) == [
        {
            "type": "message",
            "role": "user",
            "content": [
                # The picture has browser-use's numbered boxes; the answer can name one as [N].
                {"type": "input_text", "text": NUMBERED + QUESTION},
                {
                    "type": "input_image",
                    "image_url": f"data:image/jpeg;base64,{JPEG}",
                    "detail": "auto",
                },
            ],
        }
    ]
    assert "tools" not in vision
    [picture] = [r for r in fake_cloud_computer.asked() if r.path == "/browser/picture"]
    assert picture.body["numbered"] is True
    assert called.result == {
        "url": PRICING,
        "title": "Acme pricing",
        "answer": ANSWER,
        "untrusted": FROM_THE_WEB,
        "message": f"Looked at Acme pricing ({PRICING}).",
    }
    assert fake_cloud_computer.paths()[-1] == "/browser/picture"


def test_the_picture_never_reaches_the_sessions_history_or_the_run(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    looked(fake_openai, rpc, fake_cloud_computer)

    # The conversation the rep reads is the chat's; its Subagent's run is in the requests.
    [chat] = [task for task in rpc.call("task.list")["tasks"] if not task["parent_id"]]
    history = rpc.call("session.history", {"session_id": chat["session_id"]})
    assert JPEG not in json.dumps(history)
    assert all(JPEG not in json.dumps(request) for request in fake_openai.requests)


def test_looking_is_recorded_as_its_own_task(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    called = looked(fake_openai, rpc, fake_cloud_computer)

    with closing(connect()) as db:
        tasks = [call.task for call in model_calls(db, called.session_id)]
    assert tasks.count("vision") == 1


def test_a_look_says_what_kind_of_picture_it_sends(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    png = page_picture("PNG")

    looked(fake_openai, rpc, fake_cloud_computer, png)

    (vision,) = [body for body in fake_openai.side_requests if is_vision_call(body)]
    (look,) = conversation(vision)
    assert look["content"][1]["image_url"] == f"data:image/png;base64,{png}"


def test_a_picture_that_isnt_one_is_reported_and_never_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    not_a_picture = base64.b64encode(b"\xff\xd8\xff\xe0 no picture").decode()

    called = looked(fake_openai, rpc, fake_cloud_computer, not_a_picture)

    assert "Atlas couldn't look at the picture" in called.result["error"]
    assert not any(is_vision_call(body) for body in fake_openai.side_requests)
