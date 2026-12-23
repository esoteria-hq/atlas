"""Pictures Atlas makes with OpenAI's image model when the user asks for one: published as the
task's file, shown in the chat, costed as a model call."""

import base64
import io
import json
import logging
from collections.abc import Iterator
from contextlib import closing

import httpx2
import pytest
from PIL import Image

from atlas import config, cost_report, log_lines, trace_view
from atlas.image_models import GPT_IMAGE_2
from atlas.integrations import image_providers
from atlas.proactive import run_metrics
from atlas.store import allowances, model_spend, runs
from atlas.store.db import connect
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_message_files import send, upload
from tests.api.tool_runs import run_tool, tool_output
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.fake_openai import Usage as ModelUsage
from tests.fakes.fake_openai_images import PNG, FakeImages, Usage

ICON = "An app icon for a note-taking app, minimal flat vector style, a blue notebook."
_NO_TOKENS = ModelUsage(input_tokens=0, output_tokens=0)


def _picture(kind: str) -> bytes:
    made = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(made, format=kind)
    return made.getvalue()


JPEG = _picture("JPEG")
GIF = _picture("GIF")


@pytest.fixture
def images(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeImages]:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-images")
    fake = FakeImages()
    monkeypatch.setattr(image_providers, "http_client", fake.client)
    yield fake


def test_a_described_picture_is_made_at_its_ratio_and_shows_in_the_chat(
    fake_openai: FakeOpenAI, rpc: Rpc, images: FakeImages
) -> None:
    images.made()

    made = run_tool(
        fake_openai,
        rpc,
        "GenerateImage",
        {"description": ICON, "aspect_ratio": "16:9", "filename": "notes icon"},
    )

    [sent] = images.requests
    assert sent.path == "/v1/images/generations"
    assert sent.fields["model"] == "gpt-image-2"
    assert sent.fields["prompt"] == ICON
    assert sent.fields["size"] == "1536x864"
    [shown] = rpc.call("artifact.list", {"session_id": made.session_id})["files"]
    assert (shown["name"], shown["kind"], shown["size"]) == ("notes icon.png", "image", len(PNG))
    assert made.result["file"]["id"] == shown["id"]
    assert made.step["summary"] == "Made notes icon.png; it shows in the chat."


def test_a_picture_openai_refuses_comes_back_with_its_reason_and_costs_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, images: FakeImages
) -> None:
    images.refuse("Your request was rejected by the safety system.")

    refused = run_tool(fake_openai, rpc, "GenerateImage", {"description": ICON})

    assert refused.result["error"] == (
        "OpenAI didn't make the picture: Your request was rejected by the safety system."
    )
    assert rpc.call("artifact.list", {"session_id": refused.session_id})["files"] == []
    [task] = rpc.call("task.list", {"session_id": refused.session_id})["tasks"]
    assert rpc.call("cost.read", {"task_id": task["id"]})["reserved_or_uncertain_usd"] == 0


def test_a_ratio_outside_the_five_is_refused_before_openai_is_asked(
    fake_openai: FakeOpenAI, rpc: Rpc, images: FakeImages
) -> None:
    refused = run_tool(
        fake_openai, rpc, "GenerateImage", {"description": ICON, "aspect_ratio": "21:9"}
    )

    assert (
        refused.result["error"] == "aspect_ratio is one of 1:1, 4:3, 3:4, 16:9, 9:16, not '21:9'."
    )
    assert images.requests == []


def test_a_picture_costs_what_its_usage_costs_at_the_models_list_price(
    fake_openai: FakeOpenAI, rpc: Rpc, images: FakeImages
) -> None:
    images.made(usage=Usage(text_in=40, picture_out=4_000))
    fake_openai.reply(
        ToolCall("GenerateImage", {"description": ICON}, call_id="call-1"), usage=_NO_TOKENS
    )
    fake_openai.reply("Here it is.", usage=_NO_TOKENS)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Make me an icon for my notes app")

    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    costs = rpc.call("cost.read", {"task_id": task["id"]})
    # gpt-image-2: 40 text tokens at $5 and 4,000 picture tokens at $30 per million.
    assert costs["model_billed_usd"] == pytest.approx(0.1202)
    assert costs["reserved_or_uncertain_usd"] == 0


def test_a_pictures_cost_counts_toward_a_free_weeks_model_allowance_and_a_paid_lookup_doesnt(
    fake_openai: FakeOpenAI, rpc: Rpc, images: FakeImages, clock: MovableClock
) -> None:
    # Model spend (docs/adr/2026-11-25-the-builder-enforces-a-free-weeks-model-allowance.md).
    images.made(usage=Usage(text_in=40, picture_out=4_000))
    fake_openai.reply(
        ToolCall("GenerateImage", {"description": ICON}, call_id="call-1"), usage=_NO_TOKENS
    )
    fake_openai.reply("Here it is.", usage=_NO_TOKENS)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Make me an icon for my notes app")

    with closing(connect()) as database:
        profile = allowances.ExecutionAllowance(database, None, clock)
        allowances.settle(allowances.reserve(2.0, profile=profile, kind="paid_tool"), 2.0)
        assert model_spend.spent_since(database, 0) == pytest.approx(0.1202)


def test_a_pictures_cost_shows_in_its_runs_trace_atlas_cost_and_the_spend_alarm(
    fake_openai: FakeOpenAI, rpc: Rpc, images: FakeImages
) -> None:
    images.made(usage=Usage(text_in=40, picture_out=4_000))

    _costs_of_one_picture(fake_openai, rpc)

    with closing(connect()) as database:
        [run] = runs.recent(database)
        shown = trace_view.shown(database, run)
        spent = run_metrics.said(database, "dana", since=0, until=4e9)
        report = cost_report.report(database, days=1, now=run.started_at + 60)
    # gpt-image-2: 40 text tokens at $5 and 4,000 picture tokens at $30 per million.
    [call] = [line for line in shown.splitlines() if "gpt-image-2" in line]
    assert " image " in call
    assert "40 in (0 cached) / 4,000 out  $0.1202" in call
    assert "atlas.spend_cents:12|c|#profile:dana" in spent
    [source] = [line for line in report if "side call: image" in line]
    assert source.split()[-2] == "0.12020"


def test_a_picture_openai_refuses_leaves_a_warning_in_its_run(
    fake_openai: FakeOpenAI, rpc: Rpc, images: FakeImages
) -> None:
    images.refuse("Your request was rejected by the safety system.")
    written = io.StringIO()
    handler = log_lines.configure(written, profile="dana")
    try:
        _costs_of_one_picture(fake_openai, rpc)
    finally:
        logging.getLogger().removeHandler(handler)

    [line] = [
        json.loads(each) for each in written.getvalue().splitlines() if "OpenAI image" in each
    ]
    assert line["level"] == "WARNING"
    assert "400" in line["message"]
    assert "Your request was rejected by the safety system." in line["message"]
    with closing(connect()) as database:
        [run] = runs.recent(database)
    assert line["run"] == run.id


def _costs_of_one_picture(fake_openai: FakeOpenAI, rpc: Rpc) -> Json:
    fake_openai.reply(
        ToolCall("GenerateImage", {"description": ICON}, call_id="call-1"), usage=_NO_TOKENS
    )
    fake_openai.reply("Here it is.", usage=_NO_TOKENS)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Make me an icon for my notes app")
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    return rpc.call("cost.read", {"task_id": task["id"]})


def test_the_model_picked_in_settings_makes_the_picture_on_the_users_key_at_its_cost(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XAI_API_KEY", "xai-the-users-own-key")
    config.save_value("image_model", "xai-grok-imagine-image-2.0")
    jpeg = _picture("JPEG")
    sent: list[httpx2.Request] = []

    def xai(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        picture = {"b64_json": base64.b64encode(jpeg).decode(), "mime_type": "image/jpeg"}
        return httpx2.Response(
            200, json={"data": [picture], "usage": {"cost_in_usd_ticks": 400_000_000}}
        )

    def client(_timeout: float = 0) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(transport=httpx2.MockTransport(xai))

    monkeypatch.setattr(image_providers, "http_client", client)
    fake_openai.reply(
        ToolCall("GenerateImage", {"description": ICON, "filename": "fox"}, call_id="call-1"),
        usage=_NO_TOKENS,
    )
    fake_openai.reply("Here it is.", usage=_NO_TOKENS)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Make me an icon for my notes app")

    [asked] = sent
    assert str(asked.url) == "https://api.x.ai/v1/images/generations"
    assert asked.headers["authorization"] == "Bearer xai-the-users-own-key"
    [shown] = rpc.call("artifact.list", {"session_id": session})["files"]
    assert (shown["name"], shown["kind"], shown["size"]) == ("fox.jpg", "image", len(jpeg))
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    # 400 million ticks, at xAI's 10 billion to the dollar.
    assert rpc.call("cost.read", {"task_id": task["id"]})["model_billed_usd"] == pytest.approx(0.04)


def test_a_picture_openai_never_answered_stays_uncertain_at_its_most(
    fake_openai: FakeOpenAI, rpc: Rpc, images: FakeImages
) -> None:
    images.unreachable()

    costs = _costs_of_one_picture(fake_openai, rpc)

    assert costs["model_billed_usd"] == 0
    assert costs["reserved_or_uncertain_usd"] == pytest.approx(
        image_providers.most_cost(GPT_IMAGE_2, ICON, 0)
    )


def test_a_picture_whose_answer_says_no_usage_stays_uncertain_at_its_most(
    fake_openai: FakeOpenAI, rpc: Rpc, images: FakeImages
) -> None:
    images.made(usage=None)

    costs = _costs_of_one_picture(fake_openai, rpc)

    assert costs["model_billed_usd"] == 0
    assert costs["reserved_or_uncertain_usd"] == pytest.approx(
        image_providers.most_cost(GPT_IMAGE_2, ICON, 0)
    )


# ICON's 78 characters as text tokens at $5 and 10,000 picture tokens at $30, per million.
_MOST = (78 * 5.00 + 10_000 * 30.00) / 1e6


def test_a_picture_delivered_without_usage_counts_at_what_it_was_held_at(
    fake_openai: FakeOpenAI, rpc: Rpc, images: FakeImages
) -> None:
    images.made(usage=None)

    _costs_of_one_picture(fake_openai, rpc)

    with closing(connect()) as database:
        [run] = runs.recent(database)
        shown = trace_view.shown(database, run)
        spent = run_metrics.said(database, "dana", since=0, until=4e9)
    [call] = [line for line in shown.splitlines() if "gpt-image-2" in line]
    assert f"${_MOST:.4f}" in call
    assert "atlas.spend_cents:30|c|#profile:dana" in spent


def test_a_picture_openai_never_answered_counts_nothing_in_the_spend_alarm(
    fake_openai: FakeOpenAI, rpc: Rpc, images: FakeImages
) -> None:
    images.unreachable()

    _costs_of_one_picture(fake_openai, rpc)

    with closing(connect()) as database:
        spent = run_metrics.said(database, "dana", since=0, until=4e9)
    assert "atlas.spend_cents:0|c|#profile:dana" in spent


def test_a_picture_is_made_from_the_users_photo_and_one_atlas_made(
    fake_openai: FakeOpenAI, rpc: Rpc, images: FakeImages
) -> None:
    images.made()
    images.made()
    session = rpc.call("session.create")["session_id"]
    photo = upload(rpc, session, "desk.jpg", JPEG, "image/jpeg")
    fake_openai.reply(ToolCall("GenerateImage", {"description": ICON}, call_id="call-1"))
    fake_openai.reply(
        ToolCall(
            "GenerateImage",
            lambda body: {
                "description": "The notebook from the icon on this desk, as a watercolour.",
                "reference_images": [photo, _output(body, "call-1")["file"]["id"]],
            },
            call_id="call-2",
        )
    )
    fake_openai.reply("Here it is.")

    send(rpc, session, "Paint the icon on my desk", [photo])

    made, painted = images.requests
    assert made.path == "/v1/images/generations"
    assert painted.path == "/v1/images/edits"
    assert painted.fields["prompt"] == "The notebook from the icon on this desk, as a watercolour."
    assert (painted.fields["model"], painted.fields["size"]) == ("gpt-image-2", "1024x1024")
    first = rpc.call("artifact.list", {"session_id": session})["files"][-1]["name"]
    assert painted.pictures == [("desk.jpg", "image/jpeg", JPEG), (first, "image/png", PNG)]


@pytest.mark.parametrize(
    ("name", "content", "media_type", "said"),
    [
        ("brief.pdf", b"%PDF-1.7 a brief", "application/pdf", "brief.pdf isn't a PNG"),
        ("wave.gif", GIF, "image/gif", "wave.gif isn't a PNG"),
        (None, b"", "", "No picture 'nothing-like-it'"),
    ],
)
def test_a_reference_that_isnt_a_users_or_atlass_picture_is_refused_by_name(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    images: FakeImages,
    name: str | None,
    content: bytes,
    media_type: str,
    said: str,
) -> None:
    session = rpc.call("session.create")["session_id"]
    sent = upload(rpc, session, name, content, media_type) if name else "nothing-like-it"
    fake_openai.reply(
        ToolCall(
            "GenerateImage",
            {"description": ICON, "reference_images": [sent]},
            call_id="call-1",
        )
    )
    fake_openai.reply("I couldn't.")

    send(rpc, session, "Make it from this", [sent] if name else [])

    assert tool_output(fake_openai, "call-1")["error"].startswith(said)
    assert images.requests == []


def test_an_image_model_asked_for_with_none_set_up_shows_a_model_setup_card_in_chat(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    asked = run_tool(
        fake_openai, rpc, "GenerateImage", {"description": ICON, "made_by": "image_model"}
    )

    assert asked.result["model_setup_card"]
    assert asked.result["capability"] == "image"
    [card] = rpc.call("model_setup_card.list", {"session_id": asked.session_id})["cards"]
    assert card["capability"] == "image"
    assert card["state"] == "waiting"


def _output(body: Json, call_id: str) -> Json:
    [item] = (
        each
        for each in conversation(body)
        if each.get("type") == "function_call_output" and each.get("call_id") == call_id
    )
    return json.loads(item["output"])
