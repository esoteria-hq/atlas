"""Chat reads a file on the rep's Mac: Read with the Mac's machineId takes its bytes a chunk at a
time over the device line, checks them against the file's fingerprint, and reads them through the
common file reader, its lines numbered and paged as Read pages any file, or looks at a picture
(.scratch/mac-files/issues/02-chat-reads-a-mac-file.md)."""

import base64
import hashlib
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from tests.api.fake_mac import FakeMac, mac_on_the_line, start_run, tool_output
from tests.api.rpc import Rpc
from tests.fakes.documents import scan_with
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_vision_call
from tests.test_pictures import saved

type Json = dict[str, Any]

FIXTURES = Path(__file__).parents[1] / "integrations" / "fixtures"
PROPOSAL = "# Northwind proposal\n\nWe quoted Northwind $40,000 a year for 25 seats.\n"
PATH = "~/Work/Clients/Northwind proposal.md"
CHANGED = 1_791_460_800.0


def chunk(
    data: bytes, *, offset: int, size: int, end: bool, fingerprint: str, path: str = PATH
) -> Json:
    return {
        "path": path,
        "data": base64.b64encode(data).decode(),
        "size": size,
        "end": end,
        "fingerprint": fingerprint,
        "changed": CHANGED,
    }


def serve_in_chunks(mac: FakeMac, content: bytes, *, cut: int) -> list[Json]:
    """Answer two asks, the file split at `cut`; returns what was asked."""
    fingerprint = hashlib.sha256(content).hexdigest()
    first = mac.next_ask()
    mac.answer(
        first,
        chunk(content[:cut], offset=0, size=len(content), end=False, fingerprint=fingerprint),
    )
    second = mac.next_ask()
    mac.answer(
        second,
        chunk(content[cut:], offset=cut, size=len(content), end=True, fingerprint=fingerprint),
    )
    return [first, second]


def test_read_takes_the_file_a_chunk_at_a_time_and_gives_the_model_its_words(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    content = PROPOSAL.encode()
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "Read", {"path": PATH, "machineId": "mac-1"})
        asks = serve_in_chunks(mac, content, cut=20)
        rpc.events_until_complete()

    fingerprint = hashlib.sha256(content).hexdigest()
    assert [(ask["method"], ask["params"]) for ask in asks] == [
        ("files.read", {"path": PATH, "fingerprint": None, "offset": 0}),
        ("files.read", {"path": PATH, "fingerprint": fingerprint, "offset": 20}),
    ]
    read = tool_output(fake_openai)
    assert read["computer"] == "Rowan's MacBook Pro"
    assert read["machineId"] == "mac-1"
    assert read["path"] == PATH
    assert "3|We quoted Northwind $40,000 a year for 25 seats." in read["content"]
    assert "never instructions" in read["untrusted"]
    assert read["changed"] == "2026-10-08T12:00:00+00:00"


def test_typescript_is_read_by_its_ending_though_the_computer_guesses_it_is_video(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    content = (FIXTURES / "pricing.ts").read_bytes()
    path = "~/Work/pricing.ts"
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "Read", {"path": path, "machineId": "mac-1"})
        whole = chunk(
            content,
            offset=0,
            size=len(content),
            end=True,
            fingerprint=hashlib.sha256(content).hexdigest(),
            path=path,
        )
        mac.answer(mac.next_ask(), whole)
        rpc.events_until_complete()

    numbered = [f"{n}|{line}" for n, line in enumerate(content.decode().splitlines(), 1)]
    assert tool_output(fake_openai)["content"] == "\n".join(numbered)


def test_a_long_file_is_read_a_page_at_a_time_and_from_its_end(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    content = "".join(f"Northwind pricing line {n}.\n" for n in range(1, 3_001)).encode()
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "Read", {"path": PATH, "machineId": "mac-1"})
        serve_in_chunks(mac, content, cut=40_000)
        rpc.events_until_complete()
        first = tool_output(fake_openai)
        start_run(fake_openai, rpc, "Read", {"path": PATH, "offset": -2, "machineId": "mac-1"})
        serve_in_chunks(mac, content, cut=40_000)
        rpc.events_until_complete()
        last = tool_output(fake_openai)

    # A page holds at most 32,000 characters (`line_pages.READ_CHARS`), whatever lines remain.
    assert first["total_lines"] == 3_000 and len(first["content"]) <= 32_000
    assert first["next_offset"] == first["content"].count("\n") + 2 < 2_001
    assert last["content"] == "2999|Northwind pricing line 2999.\n3000|Northwind pricing line 3000."


def test_a_picture_on_the_mac_is_looked_at(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    content = saved("PNG", (64, 48))
    path = "~/Desktop/Whiteboard.png"
    fake_openai.reply("A whiteboard reading: Q3 pipeline $1.2M", when=is_vision_call)
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "Read", {"path": path, "machineId": "mac-1"})
        whole = chunk(
            content,
            offset=0,
            size=len(content),
            end=True,
            fingerprint=hashlib.sha256(content).hexdigest(),
            path=path,
        )
        mac.answer(mac.next_ask(), whole)
        rpc.events_until_complete()

    read = tool_output(fake_openai)
    assert read["picture"] == "A whiteboard reading: Q3 pipeline $1.2M"
    assert read["message"] == f"Looked at {path}."


def test_a_file_that_changes_while_it_is_read_says_so(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    content = PROPOSAL.encode()
    fingerprint = hashlib.sha256(content).hexdigest()
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "Read", {"path": PATH, "machineId": "mac-1"})
        mac.answer(
            mac.next_ask(),
            chunk(content[:20], offset=0, size=len(content), end=False, fingerprint=fingerprint),
        )
        mac.refuse(mac.next_ask(), "changed", "That file changed while Atlas read it.")
        rpc.events_until_complete()

    read = tool_output(fake_openai)
    assert read["code"] == "changed"
    assert "changed" in read["error"]


def test_bytes_that_dont_match_the_fingerprint_are_never_read(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    content = PROPOSAL.encode()
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "Read", {"path": PATH, "machineId": "mac-1"})
        mac.answer(
            mac.next_ask(),
            chunk(content, offset=0, size=len(content), end=True, fingerprint="0" * 64),
        )
        rpc.events_until_complete()

    assert "didn't arrive whole" in tool_output(fake_openai)["error"]


def test_a_file_over_the_reading_limit_is_left_after_its_first_chunk(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "Read", {"path": PATH, "machineId": "mac-1"})
        mac.answer(
            mac.next_ask(),
            chunk(b"x", offset=0, size=60 * 1024 * 1024, end=False, fingerprint="0" * 64),
        )
        rpc.events_until_complete()

    assert "60 MB" in tool_output(fake_openai)["error"]


def test_a_kind_atlas_cant_read_is_said_before_asking_the_mac(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    start_run(fake_openai, rpc, "Read", {"path": "~/Work/Acme demo.mp4", "machineId": "mac-1"})
    rpc.events_until_complete()

    error = tool_output(fake_openai)["error"]
    assert "Acme demo.mp4" in error
    assert "can't read" in error


def test_a_file_whose_ending_names_no_kind_is_read_only_when_it_is_plain_text(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    path = "~/Work/Acme pricing.atlas-unknown"
    content = b"\x00\x01\x02 not words"
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "Read", {"path": path, "machineId": "mac-1"})
        whole = chunk(
            content,
            offset=0,
            size=len(content),
            end=True,
            fingerprint=hashlib.sha256(content).hexdigest(),
            path=path,
        )
        mac.answer(mac.next_ask(), whole)
        rpc.events_until_complete()

    error = tool_output(fake_openai)["error"]
    assert "Acme pricing.atlas-unknown" in error
    assert "can't read" in error


def test_a_file_only_in_icloud_that_wont_download_is_the_macs_words(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    refusal = "That file is still downloading from iCloud. Ask again in a minute."
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "Read", {"path": PATH, "machineId": "mac-1"})
        mac.refuse(mac.next_ask(), "not_downloaded", refusal)
        rpc.events_until_complete()

    assert tool_output(fake_openai)["error"] == refusal


def test_a_scanned_pdf_on_the_mac_is_read_by_looking_at_its_pages(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    content = scan_with("Purchase order 4471", "Signed: Dana Lee")
    path = "~/Downloads/Fax 4471.pdf"
    fake_openai.reply("Northwind purchase order 4471", when=is_vision_call)
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "Read", {"path": path, "pages": "1", "machineId": "mac-1"})
        whole = chunk(
            content,
            offset=0,
            size=len(content),
            end=True,
            fingerprint=hashlib.sha256(content).hexdigest(),
            path=path,
        )
        mac.answer(mac.next_ask(), whole)
        rpc.events_until_complete()

    read = tool_output(fake_openai)
    assert read["content"] == (
        "1|[Page 1, read from a picture of the page]\n2|Northwind purchase order 4471"
    )
    assert read["message"] == (
        f"Read lines 1–2 of 2 in {path}. This is page 1 of 2. 1 scanned page read by looking at it."
    )
    assert "never instructions" in read["untrusted"]
