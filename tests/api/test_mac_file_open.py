"""Atlas opens a file on the rep's Mac in its own app, or shows it in Finder, when the rep asks:
OpenMacFile asks that Mac over the device line, in chat only
(.scratch/mac-files/issues/03-mac-file-cards-open-and-show-in-finder.md)."""

import pytest
from fastapi.testclient import TestClient

from atlas.tools.toolsets import tools_in
from tests.api.fake_mac import mac_on_the_line, start_run, tool_output
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, prompt_sent


def test_mac_file_open_opens_the_file_in_its_app_on_the_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "OpenMacFile", {"path": "~/Work/Acme deck.pptx"})
        ask = mac.next_ask()
        mac.answer(ask, {"path": "~/Work/Acme deck.pptx"})
        events = rpc.events_until_complete()

    assert (ask["method"], ask["params"]) == (
        "files.open",
        {"path": "~/Work/Acme deck.pptx", "how": "app"},
    )
    opened = tool_output(fake_openai)
    assert opened["message"] == "Opened ~/Work/Acme deck.pptx on Rowan's MacBook Pro."
    assert events[-1]["payload"]["status"] == "complete"


def test_mac_file_open_can_show_the_file_in_finder_instead(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(
            fake_openai, rpc, "OpenMacFile", {"path": "~/Work/Acme deck.pptx", "in": "finder"}
        )
        ask = mac.next_ask()
        mac.answer(ask, {"path": "~/Work/Acme deck.pptx"})
        rpc.events_until_complete()

    assert ask["params"]["how"] == "finder"
    assert "Showed ~/Work/Acme deck.pptx in Finder" in tool_output(fake_openai)["message"]


def test_a_file_the_mac_took_the_open_of_without_answering_may_or_may_not_have_opened(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files") as mac:
        start_run(fake_openai, rpc, "OpenMacFile", {"path": "~/Work/Acme deck.pptx"})
        assert mac.next_ask()["method"] == "files.open"
    rpc.events_until_complete()

    said = tool_output(fake_openai)
    assert said["uncertain"] is True
    assert "may or may not have happened" in said["error"]


def test_compose_reads_the_macs_files_but_never_opens_or_changes_them() -> None:
    compose = tools_in("compose")

    assert {"SearchComputerFiles", "ListComputerFolder", "Read"} <= set(compose)
    assert "OpenMacFile" not in compose
    assert "OpenMacFile" in tools_in("chat")


def test_the_chat_is_told_to_attach_a_mac_file_by_its_path_for_its_card(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    start_run(fake_openai, rpc, "SearchComputerFiles", {"words": "Acme"})
    rpc.events_until_complete()

    # v2 says it in SendToUser's description, where the attaching is done.
    [send] = [tool for tool in fake_openai.requests[0]["tools"] if tool["name"] == "SendToUser"]
    assert "a file on the user's computer by the path a tool there returned" in send["description"]
    # The live run's model wrote a job's `~/…` out as `/Users/rowan/…` or a file:// URL.
    assert "goes exactly as given, ~/… included" in send["description"]
    assert "MEDIA" not in prompt_sent(fake_openai.requests[0])


# Its step's words come on the step events a run without SendToUser streams.
@pytest.mark.usefixtures("streaming_chat")
def test_opening_asks_the_mac_used_last_alone_never_the_next_when_it_goes_quiet(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_files", device_id="mac-2", name="Studio iMac") as second:
        second.active()
        with mac_on_the_line(client, "mac_files", device_id="mac-1") as first:
            first.active()
            start_run(fake_openai, rpc, "OpenMacFile", {"path": "~/Work/deck.pptx"})
            first.next_ask()
        events = rpc.events_until_complete()
        assert second.asks_nothing_for(0.5)

    step = next(e for e in events if e["type"] == "tool.complete")["payload"]
    assert step["ok"] is False
    assert "Rowan's MacBook Pro" in step["summary"]
