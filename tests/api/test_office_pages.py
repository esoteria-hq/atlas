"""An Office file published with no pages to show gets them the first time its preview asks
(`atlas/api/office_pages.py`): drawn once at a time, within the desktop's wait, and never again for
a file that can't be drawn."""

import asyncio
import base64
import threading
from contextlib import closing
from typing import Any

import pytest

from atlas.api import office_pages
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.document_models import DocumentSpec, Generated, Verification
from atlas.integrations import document_runtime
from atlas.one_off_tasks import OneOffTasks
from atlas.store import db, document_checks
from atlas.store.published_files import PublishedFile
from atlas.tools import published_results
from atlas.tools.registry import ToolContext
from tests.api.cloud_computers import name_cloud_computer
from tests.api.drive_file_reads import make, previewed
from tests.api.rpc import Rpc, RpcError
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.office_pages import pdf_of


def renders(monkeypatch: pytest.MonkeyPatch, pdf: bytes) -> list[DocumentSpec]:
    """The document worker makes files as it does where LibreOffice is missing (no pages), and
    renders `pdf` when it is asked to look at a published file, as it does where it is installed.
    Returns what it was asked to look at."""
    made = document_runtime.generate
    looked: list[DocumentSpec] = []

    async def generate(spec: DocumentSpec, source: bytes = b"", *_: object) -> Generated:
        if spec.mode != "inspect":
            result = await made(spec, source)
            result.preview = ""
            return result
        if spec.source is not None:
            # Publishing checks the file; here its pages couldn't be kept, so the preview draws
            # them when first asked.
            return Generated(
                content=base64.b64encode(source).decode(),
                verification=Verification(content="not_applicable", layout="unavailable"),
            )
        looked.append(spec)
        return Generated(
            content=base64.b64encode(source).decode(),
            verification=Verification(content="unavailable", layout="unavailable"),
            preview=base64.b64encode(pdf).decode() if pdf else "",
        )

    monkeypatch.setattr(document_runtime, "generate", generate)
    return looked


def test_a_published_deck_with_no_pdf_copy_gets_its_pages_when_first_previewed(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    looked = renders(monkeypatch, pdf_of(2))
    name_cloud_computer()
    fake_cloud_computer.file("work/Acme deck.pptx", b"slides")
    run_tool(fake_openai, rpc, "PublishFile", {"path": "work/Acme deck.pptx"})
    [deck] = rpc.call("artifact.list")["files"]

    assert previewed(rpc, deck["id"]) == (pdf_of(2), None)
    assert previewed(rpc, deck["id"]) == (pdf_of(2), None)
    assert [spec.name for spec in looked] == ["Acme deck.pptx"]
    # Drawing its pages later changes nothing of the checks publishing kept: unfinished, its
    # layout not looked at.
    checks = rpc.call("artifact.get", {"id": deck["id"]})["file"]["verification"]
    assert checks["layout"] == "unavailable"


def test_making_the_pages_later_keeps_the_checks_atlas_made_the_document_with(
    monkeypatch: pytest.MonkeyPatch, fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    renders(monkeypatch, pdf_of(1))
    file_id = make(fake_openai, rpc, {"name": "plan.docx", "content": "The plan"})
    checks = rpc.call("artifact.get", {"id": file_id})["file"]["verification"]

    assert previewed(rpc, file_id) == (pdf_of(1), None)
    assert rpc.call("artifact.get", {"id": file_id})["file"]["verification"] == checks


def test_a_deck_the_engine_cannot_draw_either_says_its_preview_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    renders(monkeypatch, b"")
    name_cloud_computer()
    fake_cloud_computer.file("work/plan.pptx", b"slides")
    run_tool(fake_openai, rpc, "PublishFile", {"path": "work/plan.pptx"})
    [plan] = rpc.call("artifact.list")["files"]

    with pytest.raises(RpcError, match="preview is unavailable"):
        rpc.call("artifact.preview", {"id": plan["id"]})


def test_a_deck_that_cant_be_drawn_isnt_drawn_again(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    looked = renders(monkeypatch, b"")
    deck = published(monkeypatch, fake_openai, rpc, fake_cloud_computer, "work/plan.pptx")

    for _ in range(2):
        with pytest.raises(RpcError, match="preview is unavailable"):
            rpc.call("artifact.preview", {"id": deck})

    assert len(looked) == 1


def test_an_opendocument_file_the_worker_refuses_is_never_sent_to_be_drawn(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    looked = renders(monkeypatch, pdf_of(1))
    deck = published(monkeypatch, fake_openai, rpc, fake_cloud_computer, "work/plan.odp")

    with pytest.raises(RpcError, match="preview is unavailable"):
        rpc.call("artifact.preview", {"id": deck})

    assert looked == []


def test_an_old_powerpoint_file_is_drawn_too(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    renders(monkeypatch, pdf_of(1))
    deck = published(monkeypatch, fake_openai, rpc, fake_cloud_computer, "work/plan.ppt")

    assert previewed(rpc, deck) == (pdf_of(1), None)


def test_a_drawing_that_failed_is_tried_again_after_a_while_not_at_once(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    asked: list[str] = []

    async def generate(spec: DocumentSpec, source: bytes = b"", *_: object) -> Generated:
        asked.append(spec.name)
        if len(asked) == 1:
            raise ValueError("The document worker stopped before finishing.")
        return Generated(content="", verification=Verification(), preview=b64(pdf_of(1)))

    monkeypatch.setattr(document_runtime, "generate", generate)
    deck = published(monkeypatch, fake_openai, rpc, fake_cloud_computer, "work/plan.pptx")

    for _ in range(2):
        with pytest.raises(RpcError, match="preview is unavailable"):
            rpc.call("artifact.preview", {"id": deck})
    assert len(asked) == 1
    monkeypatch.setattr(office_pages, "RETRY_AFTER_SECONDS", 0.0)

    assert previewed(rpc, deck) == (pdf_of(1), None)


def test_pages_that_cant_be_kept_arent_drawn_again_at_once(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    asked: list[str] = []

    async def generate(spec: DocumentSpec, source: bytes = b"", *_: object) -> Generated:
        asked.append(spec.name)
        # Not a PDF: the checks store refuses to keep it.
        return Generated(content="", verification=Verification(), preview=b64(b"pages"))

    monkeypatch.setattr(document_runtime, "generate", generate)
    deck = published(monkeypatch, fake_openai, rpc, fake_cloud_computer, "work/plan.pptx")

    for _ in range(2):
        with pytest.raises(RpcError, match="preview is unavailable"):
            rpc.call("artifact.preview", {"id": deck})

    assert len(asked) == 1


def test_pages_still_being_drawn_answer_that_atlas_cant_show_them_yet(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    drawn = threading.Event()

    async def generate(spec: DocumentSpec, source: bytes = b"", *_: object) -> Generated:
        await asyncio.to_thread(drawn.wait)
        return Generated(content="", verification=Verification(), preview=b64(pdf_of(1)))

    monkeypatch.setattr(document_runtime, "generate", generate)
    monkeypatch.setattr(office_pages, "WAIT_SECONDS", 0.05)
    deck = published(monkeypatch, fake_openai, rpc, fake_cloud_computer, "work/plan.pptx")

    try:
        with pytest.raises(RpcError, match="still drawing") as refused:
            rpc.call("artifact.preview", {"id": deck})
        assert refused.value.code == RpcErrorCode.UNAVAILABLE
    finally:
        drawn.set()


def test_two_reads_at_once_draw_the_pages_once(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    held = drawing_held(monkeypatch, pdf_of(2))
    deck = published(monkeypatch, fake_openai, rpc, fake_cloud_computer, "work/Acme deck.pptx")

    async def both() -> list[tuple[bytes, str]]:
        held["gate"] = asyncio.Event()
        with closing(db.connect()) as database:
            one_offs = OneOffTasks()
            reads = [
                asyncio.create_task(office_pages.pages(database, deck, one_offs)) for _ in range(2)
            ]
            await asyncio.sleep(0.05)
            held["gate"].set()
            return list(await asyncio.gather(*reads))

    first, second = asyncio.run(both())

    assert first == second and first[0] == pdf_of(2)
    assert held["drawn"] == 1


def test_pages_still_drawing_past_the_wait_are_there_for_the_next_read(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    held = drawing_held(monkeypatch, pdf_of(3))
    deck = published(monkeypatch, fake_openai, rpc, fake_cloud_computer, "work/Acme deck.pptx")

    async def twice() -> tuple[bytes, str]:
        held["gate"] = asyncio.Event()
        with closing(db.connect()) as database:
            one_offs = OneOffTasks()
            with pytest.raises(ValueError, match="still drawing"):
                await office_pages.pages(database, deck, one_offs, wait=0.05)
            held["gate"].set()
            # The next read waits as the desktop's does, however long keeping the pages takes.
            return await office_pages.pages(database, deck, one_offs)

    assert asyncio.run(twice())[0] == pdf_of(3)
    assert held["drawn"] == 1


def test_forget_everything_leaves_the_pages_being_drawn_to_finish(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    # The user's files are kept (`store.forget_everything_tables`), so a preview open as Forget
    # everything starts still gets its pages, not a cancelled read.
    held = drawing_held(monkeypatch, pdf_of(2))
    deck = published(monkeypatch, fake_openai, rpc, fake_cloud_computer, "work/Acme deck.pptx")

    async def forgotten_meanwhile() -> tuple[list[asyncio.Future[Any]], tuple[bytes, str]]:
        held["gate"] = asyncio.Event()
        with closing(db.connect()) as database:
            one_offs = OneOffTasks()
            read = asyncio.create_task(office_pages.pages(database, deck, one_offs))
            await asyncio.sleep(0.05)
            stopped = one_offs.hold()
            held["gate"].set()
            return stopped, await read

    stopped, (pdf, _) = asyncio.run(forgotten_meanwhile())

    assert stopped == []
    assert pdf == pdf_of(2)


def published(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    path: str,
) -> str:
    """`path` published from a chat's task with no PDF copy, its publish checks unable to keep its
    pages (as where they couldn't be drawn then); its id."""

    async def checked(context: ToolContext, file: PublishedFile, content: bytes) -> Verification:
        checks = Verification(content="not_applicable", layout="unavailable")
        document_checks.save(context.database, file.id, checks.model_dump_json())
        return checks

    monkeypatch.setattr(published_results, "check_published", checked)
    name_cloud_computer()
    fake_cloud_computer.file(path, b"slides")
    return run_tool(fake_openai, rpc, "PublishFile", {"path": path}).result["file"]["id"]


def drawing_held(monkeypatch: pytest.MonkeyPatch, pdf: bytes) -> dict[str, Any]:
    """The document worker draws `pdf` once `held["gate"]` is set; `held["drawn"]` counts how
    often it was asked."""
    held: dict[str, Any] = {"drawn": 0}

    async def generate(spec: DocumentSpec, source: bytes = b"", *_: object) -> Generated:
        held["drawn"] += 1
        await held["gate"].wait()
        return Generated(
            content=base64.b64encode(source).decode(),
            verification=Verification(),
            preview=base64.b64encode(pdf).decode(),
        )

    monkeypatch.setattr(document_runtime, "generate", generate)
    return held


def b64(content: bytes) -> str:
    return base64.b64encode(content).decode()
