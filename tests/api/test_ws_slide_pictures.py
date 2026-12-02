"""A slide's picture, named by its id, as WriteDocument reads it: a picture the user sent in this
chat or one Atlas made goes in the slide's picture slot; another chat's file, an id nothing has
and a file that isn't a picture are refused, nothing made. Grok Bot's slides executor builds "the
text and pictures" of each slide (~/code/grok-re/bots/skills/managed/slides-executor/SKILL.md:55);
before, a slide's picture slot was only kept empty for the user (PR #262)."""

import base64
import hashlib
import io
import json
from contextlib import closing
from typing import Any, cast

import pytest
from PIL import Image
from pillow_heif import from_pillow
from pptx import Presentation

from atlas.store import published_files
from atlas.store.db import connect
from tests.api.message_uploads import upload
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_message_files import send
from tests.api.tool_results import result_item
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


def _photo() -> bytes:
    saved = io.BytesIO()
    Image.new("RGB", (400, 300), (30, 90, 160)).save(saved, "PNG")
    return saved.getvalue()


def _saved(picture: Image.Image, kind: str) -> bytes:
    saved = io.BytesIO()
    picture.save(saved, kind)
    return saved.getvalue()


def _heic(picture: Image.Image) -> bytes:
    saved = io.BytesIO()
    heic = from_pillow(picture)
    heic.save(saved, quality=90)  # pyright: ignore[reportUnknownMemberType] - pillow-heif leaves save's options untyped
    return saved.getvalue()


PHOTO = _photo()


def _deck(picture: str) -> Json:
    return {
        "name": "bottle.pptx",
        "source": {"skill": "pptx", "file_path": "templates/light.pptx"},
        "slides": [
            {
                "layout": "Picture with Caption",
                "title": "Our bottle",
                "body": ["Keeps drinks cold for 24 hours"],
                "picture": picture,
            }
        ],
    }


def _pictures(rpc: Rpc, made: Json) -> list[bytes]:
    """The pictures on the made deck's first slide, each in its slide's picture slot."""
    data = base64.b64decode(rpc.call("artifact.read", {"id": made["file"]["id"]})["data"])
    slide: Any = Presentation(io.BytesIO(data)).slides[0]
    return [
        shape.image.blob
        for shape in slide.placeholders
        if shape.placeholder_format.type.name == "PICTURE" and hasattr(shape, "image")
    ]


def _write_in(rpc: Rpc, fake_openai: FakeOpenAI, session: str, deck: Json, sent: str) -> Json:
    """WriteDocument's result, called in `session` after the user sends the file `sent`."""
    fake_openai.reply(ToolCall("WriteDocument", deck, call_id="write"))
    fake_openai.reply("Done.")
    send(rpc, session, "Make a one-slide deck with this", [sent])
    return json.loads(result_item(fake_openai, "write")["output"])


@pytest.mark.usefixtures("pages_look_fine")
def test_a_picture_the_user_sent_in_the_chat_goes_in_the_slides_picture_slot(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    sent = upload(rpc, session, "bottle.png", PHOTO, "image/png", chunk=1 << 16)

    made = _write_in(rpc, fake_openai, session, _deck(sent), sent)

    assert "file" in made, made
    assert _pictures(rpc, made) == [PHOTO]


@pytest.mark.usefixtures("pages_look_fine")
def test_a_picture_atlas_made_goes_in_the_slides_picture_slot(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    with closing(connect()) as database:
        drawn = published_files.publish(
            database,
            task_id="task-1",
            session_id="chat-1",
            name="bottle.png",
            content=PHOTO,
            digest=hashlib.sha256(PHOTO).hexdigest(),
            now=0,
        )
        database.commit()

    made = run_tool(fake_openai, rpc, "WriteDocument", _deck(drawn.id)).result

    assert "file" in made, made
    assert _pictures(rpc, made) == [PHOTO]


def test_a_picture_sent_in_another_chat_is_refused(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    other = rpc.call("session.create")["session_id"]
    sent = upload(rpc, other, "bottle.png", PHOTO, "image/png", chunk=1 << 16)

    refused = run_tool(fake_openai, rpc, "WriteDocument", _deck(sent)).result

    assert "file" not in refused, refused
    assert "Slide 1" in refused["error"] and "sent in this chat" in refused["error"], refused


def test_a_picture_id_nothing_has_is_refused(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    refused = run_tool(fake_openai, rpc, "WriteDocument", _deck("no-such-file")).result

    assert "file" not in refused, refused
    assert "'no-such-file'" in refused["error"], refused


def test_a_file_that_isnt_a_picture_is_refused_by_its_name(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    sent = upload(rpc, session, "notes.txt", b"Acme renews in March.", "text/plain")

    refused = _write_in(rpc, fake_openai, session, _deck(sent), sent)

    assert "file" not in refused, refused
    assert "notes.txt isn't a PNG, JPEG, GIF, WebP or HEIC picture" in refused["error"], refused


def _placed(rpc: Rpc, made: Json) -> Image.Image:
    """The one picture in the made deck's first slide's picture slot, opened."""
    [placed] = _pictures(rpc, made)
    return Image.open(io.BytesIO(placed))


@pytest.mark.usefixtures("pages_look_fine")
@pytest.mark.parametrize(
    ("name", "media_type", "content"),
    [
        ("bottle.webp", "image/webp", _saved(Image.new("RGB", (400, 300), (30, 90, 160)), "WEBP")),
        ("bottle.heic", "image/heic", _heic(Image.new("RGB", (400, 300), (30, 90, 160)))),
    ],
    ids=["webp", "heic"],
)
def test_a_webp_or_heic_photo_goes_in_the_slot_as_a_jpeg(
    fake_openai: FakeOpenAI, rpc: Rpc, name: str, media_type: str, content: bytes
) -> None:
    # python-pptx places no WebP or HEIC, and an iPhone's photos are HEIC: such a picture was
    # refused, though Atlas reads it everywhere else.
    session = rpc.call("session.create")["session_id"]
    sent = upload(rpc, session, name, content, media_type, chunk=1 << 16)

    made = _write_in(rpc, fake_openai, session, _deck(sent), sent)

    assert "file" in made, made
    placed = _placed(rpc, made)
    assert placed.format == "JPEG"
    assert placed.size == (400, 300)
    red, green, blue = cast(tuple[int, int, int], placed.convert("RGB").getpixel((200, 150)))
    assert abs(red - 30) < 12 and abs(green - 90) < 12 and abs(blue - 160) < 12


@pytest.mark.usefixtures("pages_look_fine")
def test_a_webp_with_transparency_goes_in_the_slot_as_a_png_keeping_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    logo = Image.new("RGBA", (300, 300), (0, 0, 0, 0))
    logo.paste((200, 30, 30, 255), (100, 100, 200, 200))
    session = rpc.call("session.create")["session_id"]
    sent = upload(rpc, session, "logo.webp", _saved(logo, "WEBP"), "image/webp", chunk=1 << 16)

    made = _write_in(rpc, fake_openai, session, _deck(sent), sent)

    assert "file" in made, made
    placed = _placed(rpc, made)
    assert placed.format == "PNG"
    assert cast(tuple[int, ...], placed.convert("RGBA").getpixel((10, 10)))[3] == 0


@pytest.mark.usefixtures("pages_look_fine")
def test_a_deck_rebuilt_in_another_chat_keeps_the_picture_sent_in_the_first(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # A rebuild read the picture again by its id, which reaches only the chat it was sent in, so
    # an edit of the deck from another chat was refused.
    session = rpc.call("session.create")["session_id"]
    sent = upload(rpc, session, "bottle.png", PHOTO, "image/png", chunk=1 << 16)
    made = _write_in(rpc, fake_openai, session, _deck(sent), sent)

    edit = {
        "name": "bottle.pptx",
        "mode": "edit",
        "source": {"published_id": made["file"]["id"]},
        "replacements": {"Our bottle": "The bottle"},
    }
    rebuilt = run_tool(fake_openai, rpc, "WriteDocument", edit).result
    again = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {**edit, "source": {"published_id": rebuilt["file"]["id"]}, "replacements": {"The": "A"}},
    ).result

    assert "file" in rebuilt, rebuilt
    assert _pictures(rpc, rebuilt) == [PHOTO]
    assert _pictures(rpc, again) == [PHOTO]
    with closing(connect()) as database:
        shown = [file.name for file in published_files.list_files(database)]
    assert shown == ["bottle.pptx"] * 3, shown


@pytest.mark.usefixtures("pages_look_fine")
def test_a_deck_keeps_its_picture_when_the_users_sent_file_is_gone(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    sent = upload(rpc, session, "bottle.png", PHOTO, "image/png", chunk=1 << 16)
    made = _write_in(rpc, fake_openai, session, _deck(sent), sent)
    rpc.call("session.delete", {"session_id": session})

    rebuilt = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "bottle.pptx",
            "mode": "edit",
            "source": {"published_id": made["file"]["id"]},
            "replacements": {"Our bottle": "The bottle"},
        },
    ).result

    assert "file" in rebuilt, rebuilt
    assert _pictures(rpc, rebuilt) == [PHOTO]
