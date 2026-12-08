"""The scenarios of `productivity-engine.py` that change no Linear issue: what a send's card shows
while it goes or when Gmail fails it, a second card for one email, the engine's clock, a waiting
email changed by another client, and the one-off tasks held in flight for Forget everything.
`SCENARIOS` maps each name the driver posts to `/verification/scenario` to what it does, given
the engine's `Fixture` and the posted body; a new scenario is a new entry."""

import base64
import hashlib
import json
import re
import time
import uuid
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

import card_tour  # beside this file, on the path as the script's own folder
import held_rewrite  # beside this file, on the script's path
import pay_tags  # beside this file, on the script's path
import productivity_briefs  # beside this file, on the script's path
import productivity_checks  # beside this file, on the script's path
import productivity_mail  # beside this file, on the script's path
import productivity_routine_runs  # beside this file, on the script's path
import quiet_cards  # beside this file, on the script's path
import quiet_wake  # beside this file, on the script's path
import send_it_myself  # beside this file, on the script's path
import stale_drafts  # beside this file, on the script's path
import tune_round  # beside this file, on the script's path

from atlas import config, paths
from atlas.api import app as engine_app
from atlas.api.background_loops import NotStopped
from atlas.document_models import DocumentSpec, Generated, Verification
from atlas.harness import auto_review, routine_reading
from atlas.integrations import document_runtime
from atlas.store import approvals, forget_everything, published_files, sessions
from atlas.store.db import connect
from atlas.store.forgetting import Forgetting, Phase, Step
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.google_calendar import Event
from tests.fakes.google_data import DriveFile, Mail
from tests.fakes.office_pages import pdf_of
from tests.fakes.side_calls import (
    is_app_act_call,
    is_auto_review_call,
    is_side_call,
    is_title_call,
    routine_reading_reply,
)


class Scripted(Protocol):
    """What these scenarios use of the engine fixture."""

    model: FakeOpenAI
    google: FakeGoogle
    # The user's Google address the fixture signs in.
    address: str
    # How far the engine's clock runs ahead.
    ahead: timedelta
    title_hold: Hold | None
    drawing_hold: Hold | None
    action_hold: Hold | None
    forget_hold: Hold | None
    brief_hold: Hold | None
    check_hold: Hold | None
    rewrite_hold: Hold | None
    forget_refused: bool


type Scenario = Callable[[Scripted, dict[str, Any]], dict[str, object]]


# Where the clock's lead is kept beside the run's profile, so the engine `restart engine` starts
# again meets the same time (features/comebacks.md, Deleted mid-way).
CLOCK_FILE = "verify-clock.json"


def saved_ahead() -> timedelta:
    """How far the clock ran ahead when the last engine on this profile stopped; none at first."""
    kept = paths.atlas_home() / CLOCK_FILE
    if not kept.exists():
        return timedelta(0)
    return timedelta(minutes=float(json.loads(kept.read_text())["minutes"]))


def _clock(fixture: Scripted, given: dict[str, Any]) -> dict[str, object]:
    """The engine's clock runs `minutes` ahead from now on, kept across a restart; 0 puts it
    back."""
    fixture.ahead = timedelta(minutes=float(given["minutes"]))
    (paths.atlas_home() / CLOCK_FILE).write_text(json.dumps({"minutes": float(given["minutes"])}))
    return {"clock": f"{given['minutes']} minutes ahead"}


def _figure_said(fixture: Scripted, given: dict[str, Any]) -> dict[str, object]:
    """The next words said over a lit card ("it's worth 30k") read as the user's figure
    `amount`, as the model's reading of them would: the reading is scripted, what the app and
    the engine do with the figure is not."""
    reading = {
        "verb": "value",
        "phrase_ids": [],
        "words": None,
        "amount": float(given["amount"]),
        "currency": given.get("currency"),
        "book": None,
    }
    fixture.model.reply(json.dumps(reading), when=is_app_act_call)
    return {"queued": f"the next card words read as a figure of {given['amount']}"}


def _routine_read(fixture: Scripted, given: dict[str, Any]) -> dict[str, object]:
    """The next routine sentence New routine sends reads as `given`'s fields (`name`, `task`,
    `description`, `schedule`, `schedule_said`), as the model's reading of it would: the reading
    is scripted, what the composer and the engine do with it is not."""
    read = ("name", "task", "description", "schedule", "schedule_said")
    fixture.model.reply(
        routine_reading_reply(**{field: given[field] for field in read if field in given}),
        when=lambda body: prompt_sent(body).startswith(routine_reading.INSTRUCTIONS),
    )
    return {"queued": f"the next routine sentence read as {given.get('schedule_said')}"}


def _reviews_fail(fixture: Scripted, given: dict[str, Any]) -> dict[str, object]:
    times, how = int(given.get("times", 1)), str(given.get("how", "busy"))
    for _ in range(times):
        match how:
            case "busy":
                fixture.model.fail(503, when=is_auto_review_call)
            case "error":
                fixture.model.fail(500, when=is_auto_review_call)
            case "timeout":
                fixture.model.late(auto_review.TIMEOUT_SECONDS + 5, when=is_auto_review_call)
            case "unreadable":
                fixture.model.reply("I think it's fine.", when=is_auto_review_call)
            case _:
                raise ValueError("Give how as busy, error, timeout or unreadable.")
    return {"failing_reviews": times, "how": how}


def _edit_waiting_email(fixture: Scripted, given: dict[str, Any]) -> dict[str, object]:
    """A second client changes persisted content (`given`'s `body`, `subject`, `attached` or
    several) without delivering an event to this UI. `attached` lists the files the email then
    carries, in order, each `{"name": …, "size": …}`: a file of the user's Drive that many bytes
    long, one Drive file per name and size."""
    fields: dict[str, Any] = {
        name: str(given[name]) for name in ("body", "subject") if name in given
    }
    if "attached" in given:
        fields["attachments"] = [_drive_attachment(fixture, file) for file in given["attached"]]
    if not fields:
        raise ValueError("Give the body, the subject, the attached files or several.")
    with closing(connect()) as database:
        before = held_rewrite.the_waiting_email(database, given)
        changed = approvals.revise(
            database,
            before.id,
            {**before.payload, **fields},
            expected_revision=before.content_revision,
        )
        if changed is None:
            raise ValueError("That email changed before the fixture edit.")
        return {"card_id": changed.id, "content_revision": changed.content_revision}


def _drive_attachment(fixture: Scripted, file: dict[str, Any]) -> dict[str, object]:
    name, size = str(file["name"]), int(file["size"])
    file_id = f"verify-{hashlib.sha256(f'{name}:{size}'.encode()).hexdigest()[:12]}"
    drive = fixture.google.drive(fixture.address)
    if drive.find(file_id) is None:
        drive.add(DriveFile(file_id, name, "application/pdf", content=b"%" * size))
    return {
        "source": "file",
        "file_id": file_id,
        "name": name,
        "size": size,
        "media_type": "application/pdf",
    }


def _same_email(fixture: Scripted) -> dict[str, object]:
    """Two chats write the same email to Priya, the second worded a little differently: the
    second is refused, naming the card that waits."""
    first, again = card_tour.SAME_EMAIL
    renewal = {
        "platform": "email",
        "account": fixture.address,
        "to": ["priya@acme.com"],
        "subject": "Acme renewal",
    }
    asked_first = card_tour.holding(first)
    fixture.model.reply(
        ToolCall("DraftExternalMessage", {**renewal, "body": "Hi Priya,\n\nThe renewal is ready."}),
        when=asked_first,
    )
    fixture.model.reply(
        card_tour.say("The renewal email waits for your Send.", end_turn=True), when=asked_first
    )
    asked_again = card_tour.holding(again)
    fixture.model.reply(
        ToolCall(
            "DraftExternalMessage",
            {**renewal, "subject": "Re: Acme renewal", "body": "Hi Priya, the renewal is ready."},
        ),
        when=asked_again,
    )
    fixture.model.reply(
        card_tour.say("That email already waits for your Send.", end_turn=True), when=asked_again
    )
    return {"queued": "same-email", "chats": [first, again]}


def _hold_sends(fixture: Scripted) -> dict[str, object]:
    fixture.google.send_hold = Hold()
    return {"holding": "Gmail sends"}


def _release_sends(fixture: Scripted) -> dict[str, object]:
    if fixture.google.send_hold is not None:
        fixture.google.send_hold.release()
    fixture.google.send_hold = None
    return {"released": "Gmail sends"}


def _hold_title(fixture: Scripted) -> dict[str, object]:
    """The next chat's title call waits partway through its answer: a one-off task in flight."""
    fixture.title_hold = Hold()
    fixture.model.reply('{"title": "Held', fixture.title_hold, ' title"}', when=is_title_call)
    return {"holding": "the next title call"}


def _release_title(fixture: Scripted) -> dict[str, object]:
    if fixture.title_hold is None:
        raise ValueError("No title call is held.")
    reached = fixture.title_hold.reached()
    fixture.title_hold.release()
    fixture.title_hold = None
    return {"released": "the title call", "it_had_reached_the_hold": reached}


def _hold_actions(fixture: Scripted) -> dict[str, object]:
    """The next card's action carried out through the tools (an Allow on a held action) waits
    before its call, until `release-actions`: a write of the user's data in flight."""
    hold = fixture.action_hold = Hold()
    carry_out = engine_app.execute_reviewed

    async def held(card: approvals.Card, context: Any) -> approvals.Card:
        engine_app.execute_reviewed = carry_out
        await hold.reach()
        return await carry_out(card, context)

    engine_app.execute_reviewed = held
    return {"holding": "the next action carried out through the tools"}


def _release_actions(fixture: Scripted) -> dict[str, object]:
    if fixture.action_hold is None:
        raise ValueError("No action is held.")
    reached = fixture.action_hold.reached()
    fixture.action_hold.release()
    fixture.action_hold = None
    return {"released": "the held action", "it_had_reached_the_hold": reached}


def _hold_forget(fixture: Scripted) -> dict[str, object]:
    """Forget everything, once it has stopped Atlas's background work, waits before its first
    store step until `release-forget`: a card decided meanwhile meets it running."""
    hold = fixture.forget_hold = Hold()
    declared = forget_everything.DECLARED

    async def held(_forgetting: Forgetting) -> None:
        forget_everything.DECLARED = declared
        await hold.reach()
        if fixture.forget_refused:
            # What Forget everything raises when work won't stop within its limit.
            raise NotStopped("the held work didn't stop")

    fixture.forget_refused = False
    forget_everything.DECLARED = (Step("verify hold", Phase.BEFORE_THE_SESSIONS, held), *declared)
    return {"holding": "Forget everything before its first store step"}


def _release_forget(fixture: Scripted, given: dict[str, Any]) -> dict[str, object]:
    """`{"refuse": true}` ends it with a refusal's error before any store step (the memory files
    have gone by then), so the user's chats and cards stay."""
    if fixture.forget_hold is None:
        raise ValueError("Forget everything isn't held.")
    reached = fixture.forget_hold.reached()
    fixture.forget_refused = bool(given.get("refuse"))
    fixture.forget_hold.release()
    fixture.forget_hold = None
    return {
        "released": "Forget everything",
        "refused": fixture.forget_refused,
        "it_had_reached_the_hold": reached,
    }


def _hold_drawing(fixture: Scripted) -> dict[str, object]:
    """An Office file Atlas published with no pages to show, whose pages the document worker draws
    only after `release-drawing`: a file's pages being drawn, a one-off task in flight."""
    hold = fixture.drawing_hold = Hold()

    async def generate(spec: DocumentSpec, source: bytes = b"") -> Generated:
        await hold.reach()
        preview = base64.b64encode(pdf_of(2)).decode()
        return Generated(content="", verification=Verification(), preview=preview)

    document_runtime.generate = generate
    content = b"An Acme deck the worker draws two pages of."
    with closing(connect()) as database:
        file = published_files.publish(
            database,
            task_id="verify-deck",
            session_id="verify-deck",
            name="Acme deck.pptx",
            content=content,
            digest=hashlib.sha256(content).hexdigest(),
            now=time.time(),
        )
    return {"file_id": file.id, "holding": "its pages' drawing"}


def _release_drawing(fixture: Scripted) -> dict[str, object]:
    if fixture.drawing_hold is None:
        raise ValueError("No drawing is held.")
    reached = fixture.drawing_hold.reached()
    fixture.drawing_hold.release()
    fixture.drawing_hold = None
    return {"released": "the pages' drawing", "it_had_reached_the_hold": reached}


def _gmail_down(fixture: Scripted) -> dict[str, object]:
    fixture.google.refuse_gmail(fixture.address, 503)
    return {"gmail": "answers 503"}


def _gmail_refuses(fixture: Scripted) -> dict[str, object]:
    """Gmail refuses every request outright (400) until `gmail-up`: a send it took nothing of."""
    fixture.google.refuse_gmail(fixture.address, 400)
    return {"gmail": "answers 400"}


def _refuse_send_to(fixture: Scripted, given: dict[str, Any]) -> dict[str, object]:
    """`{"to": "<address>"}`: Gmail refuses the next send to that address (400), taking nothing
    of it, while every other send goes as before (and waits at `hold-sends` when it holds)."""
    fixture.google.send_refusals.refuse_next_to(str(given["to"]), 400)
    return {"gmail": f"refuses the next send to {given['to']}"}


def _refuse_invites(fixture: Scripted, given: dict[str, Any]) -> dict[str, object]:
    """`{"status": 403}`: Calendar refuses every new event with that status, taking nothing of
    it; `{"status": null}` makes it take them again."""
    status = given.get("status")
    fixture.google.calendar(fixture.address).refuse_inserts = int(status) if status else None
    return {"calendar": f"refuses new events with {status}" if status else "takes new events"}


def _meeting_today(fixture: Scripted, given: dict[str, Any]) -> dict[str, object]:
    """`{"title": "", "with": "<address>", "minutes": 60}`: a half-hour meeting that many minutes
    from now on the calendar, with that one guest. Its title may be empty, as Google keeps an event
    nobody named, which `calendar.create` refuses to make."""
    start = datetime.now(UTC).replace(second=0, microsecond=0) + timedelta(
        minutes=int(given.get("minutes", 60))
    )
    event_id = f"today{uuid.uuid4().hex[:12]}"
    meeting = Event(
        event_id,
        str(given.get("title", "")),
        start,
        start + timedelta(minutes=30),
        [(str(given["with"]), "accepted")],
    )
    fixture.google.calendar(fixture.address).add(meeting)
    return {"calendar": f"{event_id} at {start.isoformat()}"}


def _gmail_up(fixture: Scripted) -> dict[str, object]:
    fixture.google.heal_gmail(fixture.address)
    return {"gmail": "answers again"}


def _google_offline(fixture: Scripted) -> dict[str, object]:
    fixture.google.offline = True
    return {"google": "offline"}


def _google_online(fixture: Scripted) -> dict[str, object]:
    fixture.google.offline = False
    return {"google": "online"}


def _gmail_lists_late(fixture: Scripted) -> dict[str, object]:
    """The next send goes but its answer is lost, and Gmail's search lists nothing sent from now
    on until `gmail-lists-now`: a send Gmail took whose search lags it."""
    fixture.google.lose_send_response = True
    fixture.google.mailbox(fixture.address).searched_until = int(time.time() * 1000)
    return {"gmail": "loses the send's answer; its search lists nothing sent from now"}


def _gmail_lists_now(fixture: Scripted) -> dict[str, object]:
    fixture.google.lose_send_response = False
    fixture.google.mailbox(fixture.address).searched_until = None
    return {"gmail": "its search lists everything sent"}


def _newer_email(fixture: Scripted) -> dict[str, object]:
    """The customer writes again on the pilot thread: news a reply may answer."""
    fixture.google.mailbox(fixture.address).add(
        Mail(
            "pilot-thread",
            "Customer <customer@example.test>",
            "Re: Pilot proposal",
            text="Any news on the 12-seat proposal?",
            to=fixture.address,
            received=int(time.time() * 1000),
        )
    )
    return {"added": "a newer email on pilot-thread"}


# The instruction of the user's routine whose every scheduled run emails the customer the same
# note (features/approvals.md, send-once): saved with `routine.save`, each run on its own slot.
ROUTINE_SEND = "Email the customer the pilot status note."


ATTACHED_ASK = "Tell Dana the pilot order form is signed"


def _attached_without_a_file(fixture: Scripted) -> dict[str, object]:
    """A chat's first draft to Dana says the signed copy is attached with no file, which is
    refused; its second says where the signed form is, and its card waits for the user's Send."""
    asked = card_tour.holding(ATTACHED_ASK)
    email = {
        "platform": "email",
        "account": fixture.address,
        "to": ["dana@northwind.io"],
        "subject": "Pilot order form",
    }
    for body in (
        "Hi Dana,\n\nThe pilot order form is signed. The executed copy is attached.\n\nBest,",
        "Hi Dana,\n\nThe pilot order form is signed in DocuSign; the executed copy is in your "
        "DocuSign account.\n\nBest,",
    ):
        fixture.model.reply(ToolCall("DraftExternalMessage", {**email, "body": body}), when=asked)
    fixture.model.reply(
        card_tour.say("The email to Dana waits for your Send.", end_turn=True), when=asked
    )
    return {"queued": "attached-without-a-file", "chat": ATTACHED_ASK}


def _routine_send(fixture: Scripted) -> dict[str, object]:
    """The routine's next run sends the customer its fixed email with SendEmail, then ends."""

    def its_run(body: dict[str, Any]) -> bool:
        return ROUTINE_SEND in json.dumps(body) and not is_side_call(body)

    fixture.model.reply(
        ToolCall(
            "SendEmail",
            {
                "account": fixture.address,
                "to": ["customer@example.test"],
                "subject": "Pilot status",
                "body": "Hi,\n\nThe pilot is on track for Friday.",
            },
        ),
        when=its_run,
    )
    fixture.model.reply("Sent the pilot status note.", when=its_run)
    return {"queued": "the routine's next run"}


# The chat words `share-file-chat` answers.
SHARE_ASK = "Share the Acme notes with Dana"
# What Atlas says there once ShareFile is refused where nobody else can reach Atlas.
NO_LINK_REPLY = (
    "Links aren't available on this Atlas, so I didn't share it. Download Acme notes.docx from its"
    " card and send it to Dana, or I can attach it to an email to her."
)


def _share_file_chat(fixture: Scripted) -> dict[str, object]:
    """A file Atlas made, and the next chat asking to share it: Atlas proposes the share
    (ShareFile), a change of who has access, which waits on its card whatever the settings. Where
    no gateway serves the profile (a desktop run, as a self-hosted Atlas) the call is refused
    before any card, and Atlas offers the file itself."""
    content = b"Acme renews at 48,000."
    with closing(connect()) as database:
        file = published_files.publish(
            database,
            task_id="verify-notes",
            session_id="verify-notes",
            name="Acme notes.docx",
            content=content,
            digest=hashlib.sha256(content).hexdigest(),
            now=time.time(),
        )
    asked = card_tour.holding(SHARE_ASK)
    share = {"file_id": file.id, "file_name": "Acme notes.docx", "people": ["dana@acme.com"]}
    fixture.model.reply(
        card_tour.say("Sharing it with Dana."), ToolCall("ShareFile", share), when=asked
    )
    if config.routed_name() is None:
        fixture.model.reply(card_tour.say(NO_LINK_REPLY, end_turn=True), when=asked)
        return {"file_id": file.id, "ask": SHARE_ASK}
    fixture.model.reply(card_tour.say("It waits for your Allow.", end_turn=True), when=asked)
    fixture.model.fallback_reply(card_tour.say("Shared.", end_turn=True), when=asked)
    return {"file_id": file.id, "ask": SHARE_ASK}


def _held_contacts(_fixture: Scripted) -> dict[str, object]:
    """A chat holding two changes alike, each adding a contact to HubSpot and waiting on its
    card: one card group, whose Allow all carries both out through the tools."""
    session = uuid.uuid4().hex
    with closing(connect()) as database:
        sessions.create_session(database, session, source="chat", model="gpt", now=time.time())
        sessions.set_title(database, session, "Contacts to add", source="derived")
        for email in ("sam@acme.example", "dana@acme.example"):
            approvals.create_card(
                database,
                session_id=session,
                tool_call_id=f"add-{email}",
                connection_id=None,
                account="Atlas",
                kind="tool.action",
                payload={
                    "tool": "RunAppAction",
                    "arguments": {
                        "app": "hubspot",
                        "action": "crm_contacts__post-/crm/objects/2026-09/contacts",
                        "arguments": {"properties": {"email": email}},
                    },
                    "evidence": None,
                    "device_id": None,
                    "context": [],
                    "names": {},
                },
                summary=f"Add {email} to HubSpot",
                now=time.time(),
            )
    return {"session": session, "title": "Contacts to add"}


# The routine `chat-routine` saves, and what each of its runs reports.
COLD_DEALS = {
    "name": "Deals gone cold",
    "instruction": "Tell me which open deals went quiet this week.",
    "schedule": "0 9 * * 1",
}
COLD_DEALS_RESULT = "Two deals went quiet this week: Globex renewal and Contoso expansion."


def _chat_routine(fixture: Scripted, given: dict[str, Any]) -> dict[str, object]:
    """The next chat run that holds `asked` saves the routine `COLD_DEALS` there, as a chat makes
    one (writing-routines, then UpdateRoutine), so its runs come from that chat; each of its runs
    reports `COLD_DEALS_RESULT`: `{"asked": "Every Monday tell me which deals went cold"}`."""
    asked = str(given["asked"])

    def in_the_chat(body: dict[str, Any]) -> bool:
        return not is_side_call(body) and asked in json.dumps(body.get("input"))

    def its_run(body: dict[str, Any]) -> bool:
        said = json.dumps(body)
        return COLD_DEALS["instruction"] in said and asked not in said and not is_side_call(body)

    fixture.model.reply(ToolCall("Skill", {"name": "writing-routines"}), when=in_the_chat)
    fixture.model.reply(
        ToolCall("UpdateRoutine", {"action": "create", **COLD_DEALS}), when=in_the_chat
    )
    fixture.model.reply(
        "Saved: every Monday I'll tell you which deals went cold.", when=in_the_chat
    )
    for _ in range(3):
        fixture.model.reply(COLD_DEALS_RESULT, when=its_run)
    return {"saves": COLD_DEALS["name"], "asked": asked}


def _chat_reply(fixture: Scripted, given: dict[str, Any]) -> dict[str, object]:
    """The next run whose conversation holds `asked` answers `text`, whenever its call comes (a
    chat held on the model calls it only once it carries on):
    `{"asked": "Research Globex", "text": "Globex is a utility in Oregon."}`."""
    asked, text = str(given["asked"]), str(given["text"])
    fixture.model.reply(
        text, when=lambda body: not is_side_call(body) and asked in json.dumps(body.get("input"))
    )
    return {"answers": asked}


def _chat_reads_files(fixture: Scripted, given: dict[str, Any]) -> dict[str, object]:
    asked, files = str(given["asked"]), int(given["files"])

    def asking(body: dict[str, Any]) -> bool:
        return not is_side_call(body) and asked in json.dumps(body.get("input"))

    def read(index: int) -> Callable[[dict[str, Any]], dict[str, Any]]:
        return lambda body: {"file_id": _sent_files(body)[index]}

    def said(body: dict[str, Any]) -> dict[str, Any]:
        reads = [
            json.loads(item["output"])
            for item in conversation(body)
            if item.get("type") == "function_call_output"
        ]
        words = [str(read.get("text") or read.get("error") or read) for read in reads]
        return {"content": "\n\n".join(words), "end_turn": True}

    fixture.model.reply(
        *(ToolCall("ReadMessageFile", read(index)) for index in range(files)), when=asking
    )
    fixture.model.reply(ToolCall("SendToUser", said), when=asking)
    return {"reads": asked}


def _sent_files(body: dict[str, Any]) -> list[str]:
    return list(dict.fromkeys(re.findall(r"mf_[0-9a-f]{32}", json.dumps(body.get("input")))))


def _chat_reads_file(fixture: Scripted, given: dict[str, Any]) -> dict[str, object]:
    """The next chat run whose conversation holds `asked` reads the file sent with that message
    through ReadMessageFile and says back the text the engine read, so the words on screen are the
    file's own: `{"asked": "What does this PDF say"}`."""
    asked = str(given["asked"])

    def in_the_chat(body: dict[str, Any]) -> bool:
        return not is_side_call(body) and asked in json.dumps(body.get("input"))

    def outputs(body: dict[str, Any]) -> list[str]:
        items = conversation(body)
        return [str(i["output"]) for i in items if i.get("type") == "function_call_output"]

    def the_file(body: dict[str, Any]) -> dict[str, object]:
        named = re.search(r"message_file_id ([^)\s;]+)", json.dumps(body.get("input")))
        return {"file_id": named.group(1) if named else ""}

    def said_back(body: dict[str, Any]) -> dict[str, object]:
        read = json.loads(outputs(body)[-1])
        return {"content": f"It reads: {read.get('text') or read}", "end_turn": True}

    fixture.model.reply(
        ToolCall("ReadMessageFile", the_file), when=lambda b: in_the_chat(b) and not outputs(b)
    )
    fixture.model.reply(
        ToolCall("SendToUser", said_back), when=lambda b: in_the_chat(b) and bool(outputs(b))
    )
    return {"reads": asked}


PIPELINE_CANVAS = """import {
  Bars, Metrics, Page, Section, Segmented, Table, useState,
} from "atlas/canvas";

const deals = [
  { account: "Acme", stage: "Proposal", amount: 120000 },
  { account: "Globex", stage: "Discovery", amount: 48000 },
];

export default function Pipeline() {
  const [shown, setShown] = useState<"All" | "Proposal">("All");
  const rows = deals.filter((d) => shown === "All" || d.stage === shown);
  return (
    <Page title="Q4 pipeline" summary="Where the open deals stand this quarter." width="wide">
      <Metrics metrics={[{ label: "Open pipeline", value: "$168,000" }]} />
      <Section heading="By account">
        <Segmented options={["All", "Proposal"]} value={shown} onChange={setShown} />
        <Bars
          bars={rows.map((d) => ({ label: d.account, value: d.amount, display: "$" + d.amount }))}
        />
        <Table columns={["Account", "Stage"]} rows={rows.map((d) => [d.account, d.stage])} />
      </Section>
    </Page>
  );
}
"""


def _chat_canvas(fixture: Scripted, given: dict[str, Any]) -> dict[str, object]:
    """The next run whose conversation holds `asked` writes `PIPELINE_CANVAS`, a Canvas whose
    switch (All, Proposal) filters its table, and says a line: `{"asked": "Q4 pipeline"}`."""
    asked = str(given["asked"])

    def in_the_chat(body: dict[str, Any]) -> bool:
        return not is_side_call(body) and asked in json.dumps(body.get("input"))

    fixture.model.reply(
        card_tour.say("Drawing the pipeline."),
        ToolCall("WriteCanvas", {"contents": PIPELINE_CANVAS}),
        when=in_the_chat,
    )
    fixture.model.reply(card_tour.say("It's in the chat.", end_turn=True), when=in_the_chat)
    return {"draws": asked}


def _chat_question(fixture: Scripted, given: dict[str, Any]) -> dict[str, object]:
    """The next run whose conversation holds `asked` says `text`, then asks `question` (Yes or
    Change something first), which ends its turn waiting on the user's answer:
    `{"asked": "fabrikam kickoff", "text": "Here's the shape:", "question": "Does this work?"}`."""
    asked = str(given["asked"])
    widget = {
        "prompt": str(given["question"]),
        "options": [
            {"label": "Yes", "value": "Yes, build it", "style": "primary"},
            {"label": "Change something first", "value": "Change something first"},
        ],
        "allowCustom": True,
    }
    fixture.model.reply(
        card_tour.say(str(given["text"])),
        ToolCall("SendToUser", {"type": "widget", "widget": widget}),
        when=lambda body: not is_side_call(body) and asked in json.dumps(body.get("input")),
    )
    return {"asks": asked}


def _alone(scenario: Callable[[Scripted], dict[str, object]]) -> Scenario:
    """`scenario`, which needs nothing of the posted body."""
    return lambda fixture, _given: scenario(fixture)


SCENARIOS: dict[str, Scenario] = {
    "clock": _clock,
    # The next words said over a lit card read as the user's figure: `{"amount": 30000}`.
    "figure-said": _figure_said,
    # The next routine sentence read as these fields: `{"name": …, "task": …, "schedule": …}`.
    "routine-read": _routine_read,
    # The next Auto Review checks fail, each call waiting on its card: `{"times": 2}`.
    "reviews-fail": _reviews_fail,
    # The next chat run that holds the words answers with the text: `{"asked": …, "text": …}`.
    "chat-reply": _chat_reply,
    # The next chat run that holds the words reads its files and says what each read returned:
    # `{"asked": …, "files": 2}`.
    "chat-reads-files": _chat_reads_files,
    # The next chat run that holds the words reads the file sent with them and says its text back:
    # `{"asked": …}`.
    "chat-reads-file": _chat_reads_file,
    # The next chat run that holds the words writes a Canvas with a switch that filters its table:
    # `{"asked": …}`.
    "chat-canvas": _chat_canvas,
    # The next chat run that holds the words says the text and asks the question, waiting on the
    # user: `{"asked": …, "text": …, "question": …}`.
    "chat-question": _chat_question,
    # The next chat run that holds the words saves a routine there, whose runs report a result:
    # `{"asked": …}`.
    "chat-routine": _chat_routine,
    "edit-waiting-email": _edit_waiting_email,
    # The next card words read as "make it shorter", and that email's rewrite waits:
    # `{"card_id": …}`, then `release-rewrite`.
    "rewrite-held": held_rewrite.hold,
    "release-rewrite": _alone(held_rewrite.release),
    # What a send's card shows while it goes, when Gmail fails it, and a second card for one
    # email.
    "newer-email": _alone(_newer_email),
    "routine-send": _alone(_routine_send),
    "same-email": _alone(_same_email),
    # A draft whose words say a file is attached with none, refused, then written true.
    "attached-without-a-file": _alone(_attached_without_a_file),
    "hold-sends": _alone(_hold_sends),
    "release-sends": _alone(_release_sends),
    "gmail-down": _alone(_gmail_down),
    "gmail-up": _alone(_gmail_up),
    "google-offline": _alone(_google_offline),
    "google-online": _alone(_google_online),
    # A send Gmail refused outright: its Try again waits no lag.
    "gmail-refuses": _alone(_gmail_refuses),
    "refuse-send-to": _refuse_send_to,
    # Calendar refusing new events, for a meeting change that fails.
    "refuse-invites": _refuse_invites,
    # A meeting later today, untitled if asked (for a Start something line).
    "meeting-today": _meeting_today,
    # A send Gmail took whose answer was lost and whose search lists it late.
    "gmail-lists-late": _alone(_gmail_lists_late),
    "gmail-lists-now": _alone(_gmail_lists_now),
    # A title call held partway, to run Forget everything while it is in flight.
    "hold-title": _alone(_hold_title),
    "release-title": _alone(_release_title),
    # A card's action writing through the tools as Forget everything starts, which waits for it.
    "hold-actions": _alone(_hold_actions),
    "release-actions": _alone(_release_actions),
    **{name: _alone(brief) for name, brief in productivity_briefs.SCENARIOS.items()},
    **{name: _alone(check) for name, check in productivity_checks.SCENARIOS.items()},
    **{name: _alone(mail) for name, mail in productivity_mail.SCENARIOS.items()},
    # A routine's runs held before their words: one run at a time through a Try again.
    **{name: _alone(runs) for name, runs in productivity_routine_runs.SCENARIOS.items()},
    **{name: _alone(release) for name, release in send_it_myself.SCENARIOS.items()},
    **{name: _alone(release) for name, release in quiet_wake.SCENARIOS.items()},
    # Cards Atlas means to bring quietly where quiet must not hold, and a lapsed lesson.
    **{name: _alone(quiet) for name, quiet in quiet_cards.SCENARIOS.items()},
    # A website's Pay card whose money research says Save beside a late fee, or Grow.
    **{name: _alone(pay) for name, pay in pay_tags.SCENARIOS.items()},
    # Drafts that end with their card, and the tidy-up's choices over them.
    **{name: _alone(drafts) for name, drafts in stale_drafts.SCENARIOS.items()},
    # An area's Tune check run by a round now, its Wake-up asking the user.
    **tune_round.SCENARIOS,
    # Forget everything held before its first store step, so a card can be decided while it runs.
    "hold-forget": _alone(_hold_forget),
    "release-forget": _release_forget,
    # A file's pages drawn while Forget everything runs, which goes on: files are kept.
    "hold-drawing": _alone(_hold_drawing),
    "release-drawing": _alone(_release_drawing),
    # Atlas proposing to share a file it made: an access change, which keeps its card.
    "share-file-chat": _alone(_share_file_chat),
    # Two changes alike in one chat, one card group, to press as Forget everything runs.
    "held-contacts": _alone(_held_contacts),
}
