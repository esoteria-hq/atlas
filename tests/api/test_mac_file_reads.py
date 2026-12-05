"""`mac_file.read`: a file on the rep's Mac, read through the engine from the Mac that has it, for
the website, which has no Mac of its own to read from (`.scratch/website/spec.md`)."""

import base64

import pytest
from fastapi.testclient import TestClient

from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Rpc, RpcError

READ = {
    "path": "~/Work/Acme deck.pdf",
    "data": base64.b64encode(b"%PDF-1.7 hello").decode(),
    "size": 14,
    "end": True,
    "fingerprint": "ab" * 32,
    "changed": 1_800_000_000.0,
}


def test_a_file_is_read_a_chunk_at_a_time_from_the_mac_that_has_it(
    client: TestClient, rpc: Rpc
) -> None:
    with mac_on_the_line(client, "mac_files") as mac:
        request = rpc.send("mac_file.read", {"path": "~/Work/Acme deck.pdf", "offset": 0})
        ask = mac.next_ask()
        mac.answer(ask, READ)
        read = rpc.answer(request)

    assert ask["method"] == "files.read"
    assert ask["params"] == {"path": "~/Work/Acme deck.pdf", "fingerprint": None, "offset": 0}
    assert base64.b64decode(read["data"]) == b"%PDF-1.7 hello"
    assert (read["name"], read["folder"], read["size"], read["end"]) == (
        "Acme deck.pdf",
        "~/Work",
        14,
        True,
    )
    assert read["fingerprint"] == "ab" * 32
    assert read["device_name"]


def test_a_later_chunk_carries_the_fingerprint_back(client: TestClient, rpc: Rpc) -> None:
    with mac_on_the_line(client, "mac_files") as mac:
        request = rpc.send(
            "mac_file.read",
            {"path": "~/Work/Acme deck.pdf", "offset": 1_048_576, "fingerprint": "ab" * 32},
        )
        ask = mac.next_ask()
        mac.answer(ask, READ)
        rpc.answer(request)

    assert ask["params"]["fingerprint"] == "ab" * 32
    assert ask["params"]["offset"] == 1_048_576


def test_a_file_the_mac_used_last_went_away_from_is_read_from_the_other_mac(
    client: TestClient, rpc: Rpc
) -> None:
    with mac_on_the_line(client, "mac_files", device_id="work-mac", name="Work MacBook") as other:
        # The Mac on the line last is the one the user used last, so it is asked first.
        with mac_on_the_line(client, "mac_files") as mac:
            request = rpc.send("mac_file.read", {"path": "~/Work/Acme deck.pdf", "offset": 0})
            assert mac.next_ask()["method"] == "files.read"
        # It went away without answering: reading again elsewhere changes nothing.
        ask = other.next_ask()
        other.answer(ask, READ)
        read = rpc.answer(request)

    assert ask["method"] == "files.read"
    assert read["device_name"] == "Work MacBook"
    assert base64.b64decode(read["data"]) == b"%PDF-1.7 hello"


def test_the_macs_refusal_is_said_in_its_words(client: TestClient, rpc: Rpc) -> None:
    with mac_on_the_line(client, "mac_files") as mac:
        request = rpc.send("mac_file.read", {"path": "~/Work/gone.pdf", "offset": 0})
        mac.refuse(mac.next_ask(), "not_found", "That file isn't on this Mac any more.")
        with pytest.raises(RpcError) as refused:
            rpc.answer(request)

    assert "isn't on this Mac any more" in refused.value.message


def test_with_no_computer_awake_it_says_so(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as refused:
        rpc.call("mac_file.read", {"path": "~/Work/Acme deck.pdf", "offset": 0})

    assert "computer" in refused.value.message
