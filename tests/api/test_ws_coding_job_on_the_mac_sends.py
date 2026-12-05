"""What a chat shows of a coding job's files on the user's Mac: a file SendToUser attaches there is
looked for on that Mac as it is sent, each attachment read at send (a job's through
the job, whatever Files is switched to; any other by listing its folder, never reading it), so a
path that isn't there is refused and the model sends it again, and a file:// URL or a path under
the Mac's real home folder goes as the Mac spells it (`~/…`), which the chat's tile opens; and
Read on that Mac reads the job's transcript, which `dump` hands over (live run
2026-11-12-23-39-36-5395: 8 of 9 images "This file isn't available", and "Atlas can't read the
words of transcript.jsonl").
Launching a job on the Mac, its end and reading its work are in `test_ws_coding_job_on_the_mac`."""

import json
from typing import Any

from fastapi.testclient import TestClient

from tests.api.fake_mac import mac_on_the_line
from tests.api.fake_mac_files import MacFolders
from tests.api.picked_repository import fake_providers as fake_providers
from tests.api.picked_repository import github as github
from tests.api.picked_repository import picked as picked
from tests.api.rpc import Rpc
from tests.api.test_ws_coding_job_on_the_mac import done, ended, launched_always
from tests.api.test_ws_coding_jobs import named as named
from tests.api.tool_results import result_item
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_side_call

type Json = dict[str, Any]

CHANGED = 1_791_460_800.0


def _chat(body: Json) -> bool:
    return not is_side_call(body)


def _result(fake_openai: FakeOpenAI, call_id: str) -> Json:
    return json.loads(result_item(fake_openai, call_id)["output"])


def _pictures(parts: list[Json]) -> list[list[str]]:
    return [[image["path"] for image in part["images"]] for part in parts]


def _shown(rpc: Rpc, session: str) -> list[Json]:
    """The messages a reopened chat shows."""
    history = rpc.call("session.history", {"session_id": session})["messages"]
    return [part for message in history for part in message["parts"] if part["kind"] == "message"]


class _JobsMac(MacFolders):
    """The pretend Mac's folders, and each coding job's status as its own channel answers it
    (`coding.status`), whatever Files is switched to."""

    def __init__(self) -> None:
        super().__init__(home="/Users/maya")
        self.jobs: dict[str, Json] = {}

    def answer(self, ask: Json) -> Json:
        if ask["method"] != "coding.status":
            return super().answer(ask)
        self.asked.append((ask["method"], ask["params"]))
        return {"type": "answer", "id": ask["id"], "result": self.jobs[ask["params"]["job_id"]]}


def test_a_jobs_screenshot_is_looked_for_through_the_job_with_files_off(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    mac_seen = _JobsMac()
    # Commands on, Files off: the job's channel says what it saved, and Files is never asked.
    with mac_on_the_line(client, "mac_commands") as mac:
        session, job_id, _ = launched_always(client, rpc, fake_openai, mac)
        shot = f"~/Atlas/coding-jobs/{job_id}/repo/atlas-artifacts/desktop.png"
        made_up = f"~/Atlas/coding-jobs/{job_id}/repo/atlas-artifacts/mobile.png"
        # The live run's model wrote `~` out as the real home folder in a file:// URL (rows 483,
        # 488, 521).
        real = "file:///Users/maya" + shot.removeprefix("~")
        words = "The pricing page is built; here is how it looks."

        def send(url: str, call_id: str, **more: Any) -> ToolCall:
            arguments = {"content": words, "images": [{"url": url}], "coding_jobs": [job_id]}
            return ToolCall("SendToUser", {**arguments, **more}, call_id=call_id)

        fake_openai.reply(send(made_up, "made-up"), when=_chat)
        fake_openai.reply(send(real, "real", end_turn=True), when=_chat)
        artifact = {"path": shot, "kind": "image", "bytes": 13}
        mac_seen.jobs[job_id] = done(job_id, artifacts=[artifact], pr_url=None)
        ended(mac, done(job_id, artifacts=[artifact], pr_url=None))
        with mac.serving(mac_seen):
            events = rpc.events_until_complete(session_id=session)

    refused = _result(fake_openai, "made-up").get("error", "")
    assert made_up in refused and "Nothing was sent" in refused, refused
    assert [method for method, _ in mac_seen.asked] == ["coding.status", "coding.status"]
    sent = [event["payload"] for event in events if event["type"] == "message.sent"]
    assert _pictures(sent) == [[shot]]
    assert _pictures(_shown(rpc, session))[-1:] == [[shot]]


def test_a_mac_file_sent_where_it_isnt_is_refused_and_goes_as_the_mac_spells_it(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    folders = MacFolders(home="/Users/maya")
    folders.add("~/Desktop/pricing.png", b"\x89PNG pricing", changed=CHANGED)
    # The live run's model wrote `~` out as a user who isn't this Mac's (rows 90, 224), and as
    # the real home folder in a file:// URL.
    guessed = "/Users/rowan/Desktop/pricing.png"
    real = "file:///Users/maya/Desktop/pricing.png"
    for url, call_id in ((guessed, "guessed"), (real, "real")):
        attached = {"content": "Here it is.", "images": [{"url": url}], "end_turn": True}
        fake_openai.reply(ToolCall("SendToUser", attached, call_id=call_id), when=_chat)
    session = rpc.call("session.create")["session_id"]

    with mac_on_the_line(client, "mac_files") as mac, mac.serving(folders):
        events = rpc.submit(session, "Send me the pricing screenshot from my Desktop")

    refused = _result(fake_openai, "guessed").get("error", "")
    assert guessed in refused and "Nothing was sent" in refused, refused
    # Looked for in its folder, never read: a file only in iCloud isn't downloaded to be sent.
    assert folders.asked == [
        ("files.list", {"path": "/Users/rowan/Desktop", "hidden": True, "limit": 200}),
        ("files.list", {"path": "/Users/maya/Desktop", "hidden": True, "limit": 200}),
    ]
    sent = [event["payload"] for event in events if event["type"] == "message.sent"]
    assert _pictures(sent) == [["~/Desktop/pricing.png"]]
    assert _pictures(_shown(rpc, session)) == [["~/Desktop/pricing.png"]]


def test_a_mac_file_sent_with_no_mac_to_look_on_is_refused_saying_so(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    attached = {"type": "attachment", "url": "~/Desktop/pricing.png"}
    fake_openai.reply(ToolCall("SendToUser", attached, call_id="mac"), when=_chat)
    fake_openai.reply("I can't reach your Mac right now.", when=_chat)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Send me the pricing screenshot from my Desktop")

    refused = _result(fake_openai, "mac").get("error", "")
    assert refused.startswith("Couldn't attach ~/Desktop/pricing.png:"), refused
    assert "Files isn't switched on" in refused and "Nothing was sent" in refused, refused
    sent = [event["payload"] for event in events if event["type"] == "message.sent"]
    assert [message["attachment"] for message in sent] == [None]


def test_read_on_the_mac_reads_a_jobs_transcript_line_by_line(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    folders = MacFolders()
    with mac_on_the_line(client, "mac_commands", "mac_files") as mac:
        session, job_id, _ = launched_always(client, rpc, fake_openai, mac)
        fake_openai.reply("The login fix is done.", when=_chat)
        ended(mac, done(job_id))
        rpc.events_until_complete(session_id=session)
        transcript = f"~/Atlas/coding-jobs/{job_id}/transcript.jsonl"
        events = [
            {"type": "text", "text": "Reading login.py first."},
            {"type": "text", "text": "Set the cookie before the redirect; tests pass."},
        ]
        lines = "".join(json.dumps(event) + "\n" for event in events)
        folders.add(transcript, lines.encode(), changed=CHANGED)
        read = {"path": transcript, "machineId": "mac-1"}
        fake_openai.reply(ToolCall("Read", read, call_id="transcript"), when=_chat)
        fake_openai.reply("It read login.py first, then moved the cookie.", when=_chat)
        with mac.serving(folders):
            rpc.submit(session, "What did it do first?")

    got = _result(fake_openai, "transcript")
    assert "error" not in got, got
    assert got["path"] == transcript
    assert f"1|{json.dumps(events[0])}" in got["content"]
    assert f"2|{json.dumps(events[1])}" in got["content"]
