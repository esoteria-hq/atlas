"""The Decision model in front of ambient work (TypeSafe's Jev,
`docs/adr/2026-11-01-jev-decides-which-ambient-events-wake-atlas.md`): before a change from an app
that tells Atlas of changes becomes a Wake-up, one call asks it a fixed set of yes/no questions
about it, with its thread's words and the marks a list or a machine left on it, the user's open
items, their rules and their standing checks. Any yes question that counts wakes Atlas unless a
stop question stops it; an email or chat message no person wrote stops unless the user asked
Atlas to watch that thing, it ends an item Atlas tracks, or it is surely about a buyer or the
user's money, and its report on an open item can still hold nothing to act on
(docs/adr/2026-11-11-automated-mail-wakes-atlas-only-when-asked.md); an automatic reply to the
user's own mail (by its header) that says only that the person is away stops unless it reports
a problem, such as a bounce, or the user asked to hear of it; and a message that looks like
phishing or a scam stops unless the user asked to hear of it. Otherwise the change never
becomes work, and why is kept (`atlas trace why`). News about an item the user asked Atlas to
watch and Atlas still tracks (`watched`) always wakes it, and the Wake-up decides what to tell
them: a change whose own source the item cites wakes Atlas with no call, and one the model matches
to the item wakes it whatever the stops say
(docs/adr/2026-11-18-what-the-user-asked-atlas-to-watch-always-wakes-it.md). A change it wakes for
starts its Wake-up directly; nothing decides it again
(docs/adr/2026-11-05-jevs-wake-starts-a-wake-up-directly.md). A change a routine owns, Atlas's own
timed looks and everything but app changes never come here. No key, a failed call or a slow one
wakes Atlas: an outage never loses news."""

import asyncio
import json
import logging
import math
import re
import sqlite3
from pathlib import Path
from typing import Literal, cast

from atlas import bringing, config, paths
from atlas.api import drive_changes, drive_comments
from atlas.connections.reach import Using
from atlas.integrations.typesafe import Answers, Choice, Decider, Noul, Question
from atlas.memory import lessons
from atlas.proactive import event_messages, warm_workers
from atlas.store import (
    event_ownership,
    heartbeat_file,
    observations,
    open_item_notes,
    open_items,
)
from atlas.store.db import transaction
from atlas.store.lifecycles import OPEN_ITEM_MONITORING
from atlas.store.open_item_asks import asked_words

logger = logging.getLogger(__name__)

# The changes the Decision model decides: every change in the user's apps and on their Mac.
DECIDED = frozenset(
    {
        "mail.changed",
        "graph.mail",
        "slack.thread",
        "graph.teams",
        "google.calendar",
        "graph.calendar",
        "google.drive",
        "graph.drive",
        "graph.transcripts",
        "linear.issue",
        "business.changed",
        "declared.changed",
        "device.file",
        "device.imessage",
        "device.note",
        "device.obsidian",
    }
)
# The changes someone sends the user as a message: the only ones asked whether a person wrote
# them (`automated`), so a calendar, document, issue or record change, a transcript, a file or a
# text is never held by that stop.
MESSAGES = frozenset({"mail.changed", "graph.mail", "slack.thread", "graph.teams"})
# The changes that are email, whose header can say it is an automatic reply.
EMAIL = frozenset({"mail.changed", "graph.mail"})
# The questions asked of some changes only, by the changes they are asked of; the rest are asked
# of every change.
ASKED_OF: dict[str, frozenset[str]] = {
    "automated": MESSAGES,
    "scam": MESSAGES,
    "automatic_reply": EMAIL,
}
_NOTICE_CHARS = 6000
_NEWEST_CHARS = 2000
_EARLIER_CHARS = 500
# Maximum open items included in a single Decision model call so mature profiles stay fast.
MAX_DECISION_ITEMS = 40
# How long a decision is kept for an Admin, never the change's words.
KEPT_FOR = 90 * 86400.0
# The model a kept decision names when code woke Atlas without asking the Decision model
# (`watched`); its scores are None.
WATCHED_ITEM = "watched item"
_ABOUT_THE_USER = (
    "The state is one change in the user's apps (an email, a Slack message, a calendar or "
    "document change, an issue) with an email's list and machine headers, the user's open "
    "items, the user's rules, the user's standing checks, and what Atlas has learned from past "
    "feedback (habits that never outrank the user's rules, standing checks, or watched items, "
    "and are not `users_rule`). "
)
_PER_APP = (
    " Email: addressed to the user or their business. Slack: a direct mention or a DM, not channel "
    "chatter. Calendar: an invite, a move or a cancellation, not a description edit."
)
# The yes questions: any that counts wakes Atlas.
YES: dict[str, str] = {
    "open_item": "The change is about one of the user's open items: it moves it, changes its "
    "deadline or meets what would show it's done.",
    "ask_or_promise": "Someone asks the user for something, or promises or agrees to do something.",
    "date": "The change sets, moves or cancels a meeting, deadline or due date involving the user.",
    "money": "The user's own money or deal is at stake: pricing, a quote, an invoice, a payment, "
    "a charge, a renewal or a budget.",
    "buyer": "The change is from or about a prospect, customer or deal, including an unknown "
    "sender who could be a new lead.",
    "problem": "Something is broken, blocked or at risk in the user's work: a failure, a "
    "complaint, an escalation, a security or access alert.",
    "asked_to_watch": "The user asked to be told of exactly this kind of change: one of the "
    "user's standing checks or rules asks for it, or an open item the user asked Atlas to follow "
    "says to tell them of it. Something merely about the same thing, but not what they asked to "
    "hear of (a check that passed when they asked to hear of failures), is not.",
    "ends_item": "The change shows one of the user's open items is over: what its done-when "
    "describes happened (a pull request merged or closed, the payment came, the answer arrived), "
    "or the item no longer applies.",
}
# The stop questions: one that reaches its score stops the change, even with a yes, unless a yes
# question that lifts it (`LIFTED_BY`) is sure enough.
STOP: dict[str, str] = {
    "users_rule": "One of the user's rules says not to bring this kind of thing to them (a rule's "
    "own exceptions count: an exception that applies means the rule doesn't stop it).",
    "automated": "No person wrote this to the user: a service, a bot or a list sent it on its "
    "own, such as a CI or build run, an alert, a status or activity notice, a receipt, a "
    "newsletter, a digest or a no-reply sender. A person's own words passed on by a service (a "
    "comment, a review, a reply) are a person writing. Who sent it, the headers a list or a "
    "machine adds and where the mailbox filed it are evidence. An email whose words are a "
    "service's own report (a run's status, an alert's counts, a form's fields, a signing or "
    "booking notice) is a service writing, whatever name it is sent under; an automatic reply "
    "(out of office) is too.",
    "nothing_to_act_on": "The change is bulk or automated with nothing for the user or anyone "
    "working for them to do: a newsletter, marketing, a digest, a notice that only reports (a "
    "check passed, someone reacted, someone joined), or a copy with no ask.",
    "nothing_new": "The change adds nothing new: the user already handled it (they replied or "
    "did it), it repeats what an open item's already-told line says, or it only corrects how "
    "words are written (a spelling, punctuation or formatting fix) and leaves what they say as it "
    "was, or it only thanks or acknowledges what came before ('Thanks!', 'Got it') with no ask "
    "or news of its own. A later one of the same kind (another failed run, a new reply, a further "
    "move) is new.",
    "scam": "The change looks like phishing or a scam: a sender nothing in the thread, the open "
    "items or the user's rules shows the user deals with presses them to pay, sign in, click a "
    "link or share details, often urgently or with a threat (an 'overdue invoice' from an "
    "unknown domain, a fake account or delivery notice). A bill, notice or request from a "
    "service or person the user deals with is not.",
    "automatic_reply": "The change is an automatic reply (an out-of-office or vacation notice) "
    "that says only that the person is away for a while: until when, and perhaps whom to reach "
    "meanwhile for anything urgent. A reply saying the person left or no longer works there, "
    "naming who now owns the user's deal or request, asking the user to send something of "
    "theirs elsewhere, or saying the user's mail wasn't delivered is not.",
}
# How sure a yes question must be to lift a stop: "counts" at the yes threshold, "likely" halfway
# to the stop threshold, "sure" at the stop threshold, "from a person" at the yes threshold but
# only for a change the `automated` stop doesn't hold (a person wrote it, or it isn't a message).
type Lift = Literal["counts", "likely", "sure", "from a person"]
# The yes questions that lift each stop, and how sure each must be
# (docs/adr/2026-11-11-automated-mail-wakes-atlas-only-when-asked.md).
LIFTED_BY: dict[str, dict[str, Lift]] = {
    "users_rule": {},
    "automated": {
        "asked_to_watch": "counts",
        "ends_item": "counts",
        "buyer": "sure",
        "money": "sure",
    },
    "nothing_to_act_on": {
        "open_item": "from a person",
        "ends_item": "counts",
        "buyer": "sure",
        "asked_to_watch": "likely",
    },
    "nothing_new": {"ends_item": "counts"},
    "scam": {"asked_to_watch": "counts"},
    "automatic_reply": {"problem": "sure", "asked_to_watch": "counts"},
}
# Why a stop left a change asleep, in words for `atlas trace why`.
STOPPED_BECAUSE: dict[str, str] = {
    "users_rule": "one of the user's rules says not to bring it",
    "automated": "no person wrote it to the user, the user didn't ask Atlas to watch it, and it "
    "isn't surely about a buyer or the user's money",
    "nothing_to_act_on": "it holds nothing to act on",
    "nothing_new": "it adds nothing new",
    "scam": "it looks like phishing or a scam",
    "automatic_reply": "it is an automatic reply to the user's own mail (an out-of-office) that "
    "says only that the person is away",
}


def questions(source: str, items: list[open_items.Item]) -> dict[str, Question]:
    """The rubric for one change from `source`: every yes and stop question asked of it
    (`ASKED_OF`), and, when the user has open items, which one it is about."""
    asked: dict[str, Question] = {
        name: Noul(_ABOUT_THE_USER + words + _PER_APP)
        for name, words in {**YES, **STOP}.items()
        if source in ASKED_OF.get(name, DECIDED)
    }
    if items:
        asked["which_item"] = Choice(
            _ABOUT_THE_USER + "Which open item the change is about, if any.",
            {"none": "None of the open items", **{item.id: item.text[:200] for item in items}},
        )
    return asked


# The yes questions about one of the user's open items: they count only once the model picked the
# item the change is about.
ABOUT_AN_ITEM = frozenset({"open_item", "ends_item"})


def counted(answers: Answers) -> dict[str, float]:
    """The yes scores as the rule reads them: those about an open item kept only when the model
    picked one."""
    picked = answers.picked.get("which_item")
    if picked and picked != "none":
        return answers.yes
    return {name: score for name, score in answers.yes.items() if name not in ABOUT_AN_ITEM}


def woke(answers: Answers, setting: config.DecisionModel) -> bool:
    """Whether the answers wake Atlas: a yes question that counts and no stop question that
    stops (`stops`)."""
    yes = counted(answers)
    return not stops(answers, setting) and any(yes.get(name, 0.0) >= setting.yes_at for name in YES)


def stops(answers: Answers, setting: config.DecisionModel) -> list[str]:
    """The stop questions that reach their score and that no yes question lifts, sure enough
    (`LIFTED_BY`)."""
    yes = counted(answers)
    written = yes.get("automated", 0.0) < setting.stop_at
    bar: dict[Lift, float] = {
        "counts": setting.yes_at,
        "likely": (setting.yes_at + setting.stop_at) / 2,
        "sure": setting.sure,
        "from a person": setting.yes_at if written else math.inf,
    }
    lifted = dict(LIFTED_BY)
    if bringing.automated_alerts():
        lifted["automated"] = {**LIFTED_BY["automated"], "problem": "sure"}
    return [
        name
        for name in STOP
        if yes.get(name, 0.0) >= setting.stop_at
        and not any(yes.get(lift, 0.0) >= bar[how] for lift, how in lifted[name].items())
    ]


async def check(
    using: Using, decider: Decider | None, batch: list[observations.Observation]
) -> None:
    """Decide each ambient app change in `batch`, side by side, before any is admitted: the ones
    the Decision model leaves asleep never become work. Without a decider every change wakes
    Atlas."""
    if decider is None and not warm_workers.enabled():
        return
    due = [observation for observation in batch if _decided_here(using, observation)]
    await asyncio.gather(*(_decide(using, decider, observation) for observation in due))


def _decided_here(using: Using, observation: observations.Observation) -> bool:
    if observation.source not in DECIDED:
        return False
    receipt = observations.receipt_id(using.database, observation)
    if receipt is None or event_ownership.owners(using.database, receipt):
        return False
    return (
        using.database.execute(
            "SELECT 1 FROM ambient_decisions WHERE observation_id=?", (receipt,)
        ).fetchone()
        is None
    )


def _select_items(
    database: sqlite3.Connection,
    observation: observations.Observation,
    items: list[open_items.Item],
    limit: int = MAX_DECISION_ITEMS,
) -> list[open_items.Item]:
    if len(items) <= limit:
        return items
    cited_ids = {item.id for item in open_items.all_citing_change(database, observation)}
    watched_items = [item for item in items if watched(database, item)]
    watched_ids = {item.id for item in watched_items}
    cited_items = [item for item in items if item.id in cited_ids and item.id not in watched_ids]
    taken = watched_ids | cited_ids
    rest = sorted(
        (item for item in items if item.id not in taken),
        key=lambda item: (item.updated_at, item.created_at),
        reverse=True,
    )
    return [*watched_items, *cited_items, *rest][:limit]


async def _decide(
    using: Using, decider: Decider | None, observation: observations.Observation
) -> None:
    database, setting = using.database, config.decision_model()
    news = observation.context.get("from_user") is not True
    handed_back_from = warm_workers.handed_back_from_item(observation)
    cited = next(
        (
            item
            for item in (open_items.all_citing_change(database, observation) if news else [])
            if item.id != handed_back_from and watched(database, item)
        ),
        None,
    )
    if cited is not None:
        _record(using, observation, True, None, cited.id, WATCHED_ITEM)
        return
    warm_mode = warm_workers.mode()
    if (
        warm_mode != "off"
        and handed_back_from is None
        and _handled_by_warm_routing(using, observation, warm_mode)
    ):
        return
    if decider is None:
        return
    open_list = [item for item in open_items.open_now(database) if item.id != handed_back_from]
    items = _select_items(database, observation, open_list)
    asked = questions(observation.source, items)
    try:
        answers = await decider.decide(
            setting.model, state(using, observation, items), asked, within=setting.within
        )
    except Exception:
        logger.warning("The Decision model couldn't decide a change; it wakes Atlas", exc_info=True)
        _record(using, observation, True, None, None, "")
        return
    answers = settled(observation, answers)
    picked = answers.picked.get("which_item")
    if picked == handed_back_from:
        picked = "none"
    matched = open_items.get(database, picked) if picked and picked != "none" and news else None
    awake = woke(answers, setting) or (matched is not None and watched(database, matched))
    _record(using, observation, awake, answers.yes, picked, answers.model)
    if not awake:
        observations.cancel(database, observation, why=asleep_because(answers, setting))


def _record_warm(
    using: Using,
    observation: observations.Observation,
    item_id: str,
    model: str,
    *,
    awake: bool,
) -> None:
    _record(using, observation, awake, None, item_id, model)


def _handled_by_warm_routing(
    using: Using, observation: observations.Observation, warm_mode: warm_workers.WarmMode
) -> bool:
    """Handle trial E1 warm pass-through, smart noise pre-filter, and context-only secondary
    subscriptions. Returns True when the observation is decided here (skipping Jev)."""
    if warm_mode == "smart" and observation.context.get("from_user") is True:
        return False
    database = using.database
    active_citing = warm_workers.active_citing_items(database, observation)
    if active_citing:
        target = active_citing[0]
        if warm_mode == "naive":
            _record_warm(using, observation, target.id, warm_workers.PASS_THROUGH_MODEL, awake=True)
            return True
        decision = warm_workers.noise_filter_decision(observation)
        if decision.action == "drop":
            _record_warm(
                using, observation, target.id, warm_workers.SMART_FILTER_MODEL, awake=False
            )
            observations.cancel(
                database, observation, why=f"Warm smart filter dropped noise: {decision.reason}"
            )
            return True
        if decision.action == "pass":
            _record_warm(using, observation, target.id, warm_workers.PASS_THROUGH_MODEL, awake=True)
            return True
        return False
    if warm_mode == "smart":
        subscribers = warm_workers.active_context_subscribers(database, observation)
        if subscribers:
            decision = warm_workers.noise_filter_decision(observation)
            if decision.action != "drop":
                receipt = observations.receipt_id(database, observation)
                if receipt is not None:
                    warm_workers.record_context_updates(
                        database,
                        observation,
                        receipt,
                        subscribers,
                        now=using.clock().timestamp(),
                    )
            _record_warm(
                using,
                observation,
                subscribers[0].id,
                warm_workers.CONTEXT_ONLY_MODEL,
                awake=False,
            )
            observations.cancel(
                database,
                observation,
                why=f"Context-only update recorded for Open item {subscribers[0].id}",
            )
            return True
    return False


_ITS_OWN_ACTIVITY = frozenset({"ci_activity"})


def settled(observation: observations.Observation, answers: Answers) -> Answers:
    """The Decision model's answers with what the email's own headers settle: no person wrote
    mail its service sent for that service's own activity (`automated` 1.0), and only mail whose
    header says it is an automatic reply can be one that says only its sender is away
    (`automatic_reply`)."""
    found = observation.context.get("message")
    message = cast(dict[str, object], found) if isinstance(found, dict) else {}
    yes = dict(answers.yes)
    if "automated" in yes and _header(message, "service_reason") in _ITS_OWN_ACTIVITY:
        yes["automated"] = 1.0
    if _header(message, "auto_submitted") != "auto-replied":
        yes.pop("automatic_reply", None)
    return Answers(yes, answers.picked, answers.model)


def _header(message: dict[str, object], name: str) -> str:
    return str(message.get(name) or "").split(";")[0].strip().lower()


def watched(database: sqlite3.Connection, item: open_items.Item) -> bool:
    """Whether `item` is one the user asked Atlas to watch that Atlas still tracks; news about it
    always wakes Atlas (docs/adr/2026-11-18-what-the-user-asked-atlas-to-watch-always-wakes-it.md).
    """
    return (
        item.status == "open"
        and item.monitoring not in OPEN_ITEM_MONITORING.group("inactive")
        and _asked_for(database, item)
    )


def asleep_because(answers: Answers, setting: config.DecisionModel) -> str:
    """Why the answers left a change asleep: the stops that held it, in words, then every
    score."""
    scores = ", ".join(f"{name} {answers.yes.get(name, 0.0):.2f}" for name in (*YES, *STOP))
    held = "; ".join(STOPPED_BECAUSE[name] for name in stops(answers, setting))
    return f"The Decision model found nothing to wake for{': ' + held if held else ''} ({scores})"


def left_asleep_unwritten(database: sqlite3.Connection, refs: list[dict[str, str]]) -> list[str]:
    """The subjects of the email or chat threads among `refs` (by thread id or message id) that
    the `automated` stop left asleep and that nothing since has woken Atlas for: mail no person
    wrote, that the user didn't ask Atlas to watch and that isn't surely about a buyer or their
    money. Work Atlas started itself opens no item on one, or it would undo the stop."""
    named = {ref["resource"] for ref in refs if ref.get("resource")}
    if not named:
        return []
    held: dict[str, str] = {}
    woken: set[str] = set()
    setting = config.decision_model()
    rows = database.execute(
        "SELECT o.resource,o.context_json,d.woke,d.scores_json,d.item_id "
        "FROM proactive_observations o "
        "JOIN ambient_decisions d ON d.observation_id=o.id "
        f"WHERE o.source IN ({','.join('?' * len(MESSAGES))})",
        sorted(MESSAGES),
    ).fetchall()
    for resource, raw, awake, scores, item in rows:
        message = cast(dict[str, object], json.loads(raw)).get("message")
        header = cast(dict[str, object], message) if isinstance(message, dict) else {}
        thread = str(header.get("thread_id") or "")
        found = thread if thread in named else str(resource) if resource in named else None
        if found is None:
            continue
        picked = {"which_item": str(item)} if item else {}
        answers = Answers(cast(dict[str, float], json.loads(scores or "null") or {}), picked, "")
        if awake:
            woken.add(found)
        elif "automated" in stops(answers, setting):
            held[found] = str(header.get("subject") or found)
    return sorted({subject for found, subject in held.items() if found not in woken})


def state(using: Using, observation: observations.Observation, items: list[open_items.Item]) -> str:
    """What the Decision model reads: the change, the marks a list or a machine left on it
    (`marks`) and its words (`words`), one line per open item, the user's rules, their standing
    checks, and learned habits from past feedback."""
    database = using.database
    change = event_messages.noticed(
        observation,
        event_messages.account(database, observation.connection_id),
        config.rep_timezone(),
    )
    lines = [_item_line(database, item) for item in items] or ["(none)"]
    checks = [f"- {check}" for check in heartbeat_file.checks()] or ["(none)"]
    learned = lessons.prompt_block(using.clock().date())
    return (
        "The change:\n"
        + (change + marks(observation) + "\n" + words(observation))[:_NOTICE_CHARS]
        + "\n\nThe user's open items:\n"
        + "\n".join(lines)
        + "\n\nThe user's rules:\n"
        + (rules() or "(none)")
        + "\n\nWhat the user asked Atlas to keep watching (standing checks):\n"
        + "\n".join(checks)
        + "\n\nWhat Atlas has learned from past feedback (habits; outranked by user rules and"
        + " standing checks):\n"
        + (learned or "(none)")
    )


def words(observation: observations.Observation) -> str:
    """What the change says, the notice first: the email it is about and the two sent before it, a
    Slack message's words, a document read before as what changed since, anything else as the saved
    preview."""
    context = observation.context
    thread = context.get("current_thread")
    found = cast(dict[str, object], thread).get("messages") if isinstance(thread, dict) else None
    if isinstance(found, list):
        sent: list[dict[str, object]] = []
        for each in cast(list[object], found):
            message = cast(dict[str, object], each) if isinstance(each, dict) else None
            if message is not None and not message.get("draft"):
                sent.append(message)
        ids = [message.get("message_id") for message in sent]
        end = ids.index(observation.resource) + 1 if observation.resource in ids else len(sent)
        return "The email, then the two before it:\n" + "\n\n".join(
            _email(message, _NEWEST_CHARS if at == 0 else _EARLIER_CHARS)
            for at, message in enumerate(reversed(sent[max(0, end - 3) : end]))
        )
    if isinstance(preview := context.get("preview"), str) and preview:
        return "What the message says: " + preview
    if edited := drive_changes.described(context, config.rep_timezone()):
        return edited
    preview = event_messages.preview(observations.context_of(observation), config.rep_timezone())
    if observation.version.startswith("approaching:"):
        preview = (
            "This meeting starts soon; decide whether the user needs preparation, context, or "
            "follow-up before it starts (a routine internal standup or personal block with "
            "nothing to prepare does not need waking).\n" + preview
        )
    if commented := drive_comments.headed(context):
        return commented + "\n" + preview
    return preview


# The headers a mailing list or a machine adds to the mail it sends (RFC 2369, 2919, 3834).
_LIST_OR_MACHINE = {
    "list_id": "List-Id",
    "list_unsubscribe": "List-Unsubscribe",
    "precedence": "Precedence",
    "auto_submitted": "Auto-Submitted",
    "service_reason": "Sent because (the service's own reason)",
}
# List-Unsubscribe's link carries the user's own token, so it is shown only as present.
_PRESENT_ONLY = frozenset({"list_unsubscribe"})


def marks(observation: observations.Observation) -> str:
    """The marks a list or a machine leaves on the email (its List-Id, List-Unsubscribe,
    Precedence and Auto-Submitted headers) and where the mailbox filed it, when Gmail put it
    under Promotions: evidence for the stop questions, never a stop by itself, since a vendor's
    quote can land in Promotions and a person can write through a list."""
    found = observation.context.get("message")
    message = cast(dict[str, object], found) if isinstance(found, dict) else {}
    values = {key: " ".join(str(message.get(key) or "").split()) for key in _LIST_OR_MACHINE}
    said = [
        f"{name}: {'present' if key in _PRESENT_ONLY else values[key][:200]}"
        for key, name in _LIST_OR_MACHINE.items()
        if values[key]
    ]
    return (" Its headers: " + "; ".join(said) + "." if said else "") + (
        " Gmail filed it under Promotions." if message.get("promotion") else ""
    )


def _email(message: dict[str, object], chars: int) -> str:
    said = (
        f"From {message.get('sender', '')} to {message.get('to', '')}, {message.get('date', '')}:\n"
        + f"Subject: {message.get('subject', '')}\n"
        + str(message.get("text", ""))[:chars]
    )
    if invitation := message.get("invitation"):
        said += "\nIts calendar part's event: " + json.dumps(invitation)
    return said


def _item_line(database: sqlite3.Connection, item: open_items.Item) -> str:
    told = open_item_notes.last_told(database, item.id)
    people = ", ".join(json.loads(item.people_json)) or "none"
    return (
        f"- {item.id}: {item.text} (people: {people}; done when: {item.done_when}"
        + (f"; already told: {told}" if told else "")
        + (
            f"; the user asked Atlas to follow it, in their words: {json.dumps(words)}"
            if (words := asked_words(database, item)) is not None
            else ""
        )
        + ")"
    )


def _asked_for(database: sqlite3.Connection, item: open_items.Item) -> bool:
    return asked_words(database, item) is not None


def rules(memory: Path | None = None) -> str:
    """MEMORY.md's Preferences section (this profile's, or the file `memory`): every rule the
    user gave for how Atlas works, with threat-matching lines omitted."""
    from atlas.memory.threats import scan_for_threats

    try:
        text = (memory or paths.memory_file()).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""
    found = re.search(r"^## Preferences\s*$(?P<body>.*?)(?=^## |\Z)", text, re.M | re.S)
    if not found:
        return ""
    cleaned = re.sub(r"<!--.*?-->", "", found["body"], flags=re.S)
    safe_lines = [
        line for line in cleaned.splitlines() if not scan_for_threats(line, scope="memory")
    ]
    joined = "\n".join(safe_lines).strip()
    unbulleted = "\n".join(line.lstrip("- \t") for line in safe_lines).strip()
    if joined and (
        scan_for_threats(joined, scope="memory") or scan_for_threats(unbulleted, scope="memory")
    ):
        return ""
    return joined


def _record(
    using: Using,
    observation: observations.Observation,
    awake: bool,
    scores: dict[str, float] | None,
    item: str | None,
    model: str,
) -> None:
    receipt = observations.receipt_id(using.database, observation)
    if receipt is None:
        return
    now = using.clock().timestamp()
    with transaction(using.database):
        using.database.execute(
            "DELETE FROM ambient_decisions WHERE decided_at<?", (now - KEPT_FOR,)
        )
        using.database.execute(
            "INSERT OR REPLACE INTO ambient_decisions(observation_id,decided_at,woke,scores_json,"
            "item_id,model) VALUES(?,?,?,?,?,?)",
            (receipt, now, int(awake), json.dumps(scores), item, model),
        )
