"""A website send the user does themselves, for `productivity-engine.py` (features/chat.md, Send
it myself): asked to remove Rosa from their LinkedIn connections, Atlas's computerUse Subagent
parks the page's Remove connection button on a card in the chat. "Send it myself" hands the user
the Screen, and their Hand back wakes the chat to check the page, whether or not the Subagent's
report reached the chat first. Asked to remove Rosa and Dana (`BOTH`), the Subagent parks each
page on its own card, so two wait in that chat at once; the check's words say which cards the
hand-back's wake named. Asked for Dana too in a second message while Rosa's card waits
(`DANA_TOO`), Atlas steers the Subagent waiting on Rosa's card to Dana's page too, and Rosa's
card stays live beside Dana's. `page` puts both profiles on the fixture's fake cloud computer;
`queue` scripts the model's replies, routed by the chat's words and each Subagent's assignment.
Each Subagent's first press waits at `HELD` until the `release-rosa` scenario (`SCENARIOS`): a card
that comes while the chat is still opening is never shown, so the user opens it first."""

import json
from collections.abc import Callable
from typing import Any

import card_tour  # beside this file, on the path as the script's own folder

from atlas.integrations.cloud_computer_types import Parked, ParkedField
from tests.api.tool_runs import in_computer_use
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation

type Json = dict[str, Any]

# Where the Subagent waits before it presses Remove connection, until `release-rosa`.
HELD = Hold()

# What the user asks in the chat, and the job Atlas gives its computerUse Subagent.
ASKED = "Remove Rosa Lima from my LinkedIn connections"
JOB = "Remove Rosa Lima as a LinkedIn connection"
PROFILE = "https://www.linkedin.com/in/rosa-lima"

# Another chat's ask, whose one Subagent parks both Rosa's and Dana's pages on two cards.
BOTH = "Remove Rosa Lima and Dana Reyes from my LinkedIn connections"
BOTH_JOB = "Remove Rosa Lima and Dana Reyes as LinkedIn connections"
DANAS_PROFILE = "https://www.linkedin.com/in/dana-reyes"

# A second message in Rosa's chat while her card waits, and what Atlas tells her Subagent then.
DANA_TOO = "Remove Dana Reyes from my LinkedIn connections too"
DANA_JOB = "Remove Dana Reyes as a LinkedIn connection"


def page(computer: FakeCloudComputer) -> None:
    """Rosa's and Dana's profiles, each Remove connection button parked for a card when pressed:
    a delete, which the floor keeps on its card."""
    for name, url, ref in (("Rosa Lima", PROFILE, 21), ("Dana Reyes", DANAS_PROFILE, 22)):
        computer.page(url, title=name, snapshot=f"[{ref}]<button />Remove connection")
        computer.parks(
            ref,
            Parked(
                parked_id=f"parked-{name.split()[0].lower()}",
                url=url,
                title=name,
                button="Remove connection",
                fields=[ParkedField("Connection", name)],
                picture="",
            ),
        )


def _start(job: str, description: str) -> ToolCall:
    return ToolCall(
        "Task",
        {
            "subagent_type": "computerUse",
            "description": description,
            "prompt": job,
            "run_in_background": False,
        },
    )


def queue(model: FakeOpenAI) -> None:
    _chat(model, ASKED, JOB, "Rosa", [(PROFILE, 21, "Remove Rosa Lima")])
    _chat(
        model,
        BOTH,
        BOTH_JOB,
        "them",
        [(PROFILE, 21, "Remove Rosa Lima"), (DANAS_PROFILE, 22, "Remove Dana Reyes")],
    )
    _dana_too(model)


def _dana_too(model: FakeOpenAI) -> None:
    """Rosa's chat asked for Dana too while Rosa's card waits: the Subagent waiting on that card
    holds the chat's browser, so Atlas steers it (MessageSubagent) to Dana's page, which it parks
    on a second card. A Send on Rosa's card, a Hand back after Dana's sent yourself, and the
    Subagent's last report are each answered for what they say."""

    def chat(body: Json) -> bool:
        return card_tour.holding(DANA_TOO)(body) and not in_computer_use(body)

    def helper(body: Json) -> bool:
        return in_computer_use(body) and DANA_JOB in json.dumps(body)

    def newest(*words: str) -> Callable[[Json], bool]:
        def said(body: Json) -> bool:
            last = conversation(body)[-1:] if chat(body) else []
            told = json.dumps(last, ensure_ascii=False)
            return bool(last) and all(word in told for word in words)

        return said

    def steer(body: Json) -> Json:
        """Rosa's Subagent, named by the Task call that started it, told to do Dana too."""
        started = next(
            json.loads(item["output"])
            for item in body["input"]
            if item.get("type") == "function_call_output" and "subagent_id" in item["output"]
        )
        return {"subagent_id": started["subagent_id"], "message": DANA_JOB}

    say = card_tour.say
    model.reply(say("Asking it to remove Dana too."), ToolCall("MessageSubagent", steer), when=chat)
    model.reply(say("Removing Dana waits on your card too.", end_turn=True), when=chat)
    model.reply(ToolCall("OpenUrl", {"url": DANAS_PROFILE}), when=helper)
    model.reply(
        ToolCall(
            "ProposeElementClick",
            {"ref": 22, "summary": "Remove Dana Reyes from your LinkedIn connections"},
        ),
        when=helper,
    )
    model.reply("Status: blocked\nRemoving Dana waits on the user's card.", when=helper)
    model.fallback_reply(
        "Status: done\nRosa's connection was removed; the user is removing Dana themselves.",
        when=helper,
    )
    # Of the fallbacks that fit, the newest answers: the Subagent's last report (in the Task's note,
    # not the newest message) only when no wake came after it.
    model.fallback_reply(
        say("Rosa is removed, and you're removing Dana yourself.", end_turn=True),
        when=lambda body: chat(body) and "the user is removing Dana themselves" in json.dumps(body),
    )
    model.fallback_reply(
        say("Rosa is no longer one of your connections.", end_turn=True),
        when=newest("Remove Rosa Lima", "It was done"),
    )
    model.fallback_reply(
        say("I checked Dana's profile: Dana is no longer one of your connections.", end_turn=True),
        when=newest("handed the screen back after", "Dana Reyes"),
    )


def _chat(
    model: FakeOpenAI, asked_words: str, job: str, who: str, presses: list[tuple[str, int, str]]
) -> None:
    """The chat that asks `asked_words`: its Subagent opens each page and parks its press on a
    card (the first waiting at `HELD`), and the hand-back's wake is answered by the cards it
    names."""
    site = card_tour.holding(asked_words)

    def chat(body: Json) -> bool:
        return site(body) and not in_computer_use(body)

    def handed_back(body: Json) -> bool:
        return chat(body) and "handed the screen back after" in json.dumps(body)

    def asked(body: Json) -> bool:
        return chat(body) and not handed_back(body)

    def helper(body: Json) -> bool:
        return in_computer_use(body) and job in json.dumps(body)

    def woken_for(*names: str, never: str = "") -> Callable[[Json], bool]:
        """The hand-back's wake, the chat's newest message, naming each of `names`' cards."""

        def told(body: Json) -> bool:
            said = conversation(body)
            last = json.dumps(said[-1], ensure_ascii=False) if said else ""
            return (
                handed_back(body)
                and "handed the screen back after" in last
                and all(name in last for name in names)
                and not (never and never in last)
            )

        return told

    say = card_tour.say
    cards = "card" if len(presses) == 1 else "cards"
    whose = "their profiles" if len(presses) > 1 else f"{who}'s profile"
    model.reply(say(f"Opening {whose}."), _start(job, whose), when=asked)
    model.reply(say(f"Removing {who} waits on your {cards}.", end_turn=True), when=asked)
    model.fallback_reply(say(f"You're removing {who} yourself.", end_turn=True), when=asked)
    for n, (url, ref, summary) in enumerate(presses):
        model.reply(ToolCall("OpenUrl", {"url": url}), when=helper)
        propose = ToolCall(
            "ProposeElementClick",
            {"ref": ref, "summary": f"{summary} from your LinkedIn connections"},
        )
        model.reply(*((HELD, propose) if n == 0 else (propose,)), when=helper)
    model.reply(f"Status: blocked\nRemoving {who} waits on the user's {cards}.", when=helper)
    model.fallback_reply(f"Status: done\nThe user is removing {who} themselves.", when=helper)
    model.fallback_reply(
        say("I checked her profile: Rosa is no longer one of your connections.", end_turn=True),
        when=handed_back,
    )
    model.fallback_reply(
        say("I checked Dana's profile: Dana is no longer one of your connections.", end_turn=True),
        when=woken_for("Dana Reyes", never="Rosa Lima"),
    )
    model.fallback_reply(
        say("I checked both: Rosa and Dana are no longer your connections.", end_turn=True),
        when=woken_for("Rosa Lima", "Dana Reyes"),
    )


def _release_rosa(_fixture: object) -> dict[str, object]:
    reached = HELD.reached()
    HELD.release()
    return {"released": "the Subagent's press on Rosa", "it_had_reached_the_hold": reached}


SCENARIOS = {"release-rosa": _release_rosa}
