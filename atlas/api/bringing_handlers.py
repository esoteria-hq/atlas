"""Settings › What Atlas brings you over /ws (ws.HANDLERS takes them from BRINGING_ANSWERS): the
user's one place for what Atlas brings them unasked. Each part saves through the code the user's
word in chat goes through: the level and the hours and number as config.yaml lines
(`SetWritingFirst`'s `writing_first.write`), the standing checks in HEARTBEAT.md
(`UpdateStandingChecks`' `add_check`; a work area's Tune is its check), and a lesson's Remove,
Correct and Undo through LESSONS.md's one writer, by the page. Lines are stored about "the user" and
shown said to them (`addressing.as_you`); the user's words for a line are read back from the second
person (`in_its_voice`). The Preferences are only read here: What Atlas knows changes them. Every
change answers the whole page; one Atlas doesn't take is refused with why, in the page's words."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING

from atlas import bringing, config, paths
from atlas.api import financial as financial_api
from atlas.api.contracts.bringing import (
    BringingCheckParams,
    BringingCorrectLessonParams,
    BringingDecision,
    BringingLesson,
    BringingPage,
    BringingReadParams,
    BringingRemoveLessonParams,
    BringingSetAutomatedAlertsParams,
    BringingSetCardValuationParams,
    BringingSetDecisionParams,
    BringingSetLevelParams,
    BringingSetWebhooksParams,
    BringingSetWritingFirstParams,
    BringingUndoParams,
    BringingWebhooks,
    DecisionProvider,
    EffectiveDecisionProvider,
    EffectiveWebhookMode,
    LessonChange,
    StandingCheck,
    WeekNumbers,
    WritingHours,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.integrations import tokens, webhook_config
from atlas.memory import lessons
from atlas.memory.addressing import as_you, in_its_voice
from atlas.memory.lessons import Correct, Lessons, LessonsRefused, Refusal, Remove
from atlas.memory.sections import page_file
from atlas.memory.store import read_lines
from atlas.store import cards_log, heartbeat_file
from atlas.tools import standing_checks, update_lessons, writing_first

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

_WEEK = timedelta(days=7)
_SAID: dict[Refusal, str] = {
    "unreadable": "Atlas can't read what it noticed right now, so nothing changed.",
    "outside": "Atlas can't read what it noticed right now, so nothing changed.",
    "layout": "Say it in one sentence of at most 200 characters.",
    "blocked": "Atlas doesn't keep words that read as instructions to it.",
    "credential": "Keep passwords and keys out of it.",
    "forgotten": "You had Atlas forget that, so it can't keep those words.",
    "full": "What Atlas noticed is full. Remove a line first.",
    "not_found": "That line isn't there any more. Nothing changed.",
    "ambiguous": "That matches more than one line. Nothing changed.",
    "duplicate": "Another line already says that.",
    "not_undoable": "That change can't be undone.",
    "changed": "That line has changed since. Nothing was undone.",
    "review_only": "Only Atlas's weekly look adds a line.",
    "removed": "You took that line out, so Atlas doesn't learn it again.",
    "unknown_section": "Atlas couldn't place that line. Nothing changed.",
    "voice": (
        'Say what you do with these cards ("You leave CI failure mail from GitHub alone."), or '
        'the kind first ("Podcast invitations: bring them quietly").'
    ),
}


async def read(connection: RpcConnection, _: BringingReadParams) -> BringingPage:
    return _page(connection)


async def set_level(connection: RpcConnection, params: BringingSetLevelParams) -> BringingPage:
    bringing.save_level(params.level)
    return _page(connection)


async def set_card_valuation(
    connection: RpcConnection, params: BringingSetCardValuationParams
) -> BringingPage:
    bringing.save_card_valuation(params.enabled)
    return _page(connection)


async def set_automated_alerts(
    connection: RpcConnection, params: BringingSetAutomatedAlertsParams
) -> BringingPage:
    bringing.save_automated_alerts(params.enabled)
    return _page(connection)


async def set_writing_first(
    connection: RpcConnection, params: BringingSetWritingFirstParams
) -> BringingPage:
    hours = params.hours
    try:
        writing_first.write(
            {
                "hours": None if hours is None else hours.model_dump(),
                "notifications_a_day": params.notifications_a_day,
            }
        )
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    return _page(connection)


async def add_check(connection: RpcConnection, params: BringingCheckParams) -> BringingPage:
    try:
        standing_checks.add_check(params.check, params.area)
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    return _page(connection)


async def remove_check(connection: RpcConnection, params: BringingCheckParams) -> BringingPage:
    heartbeat_file.remove(params.check, params.area)
    return _page(connection)


async def remove_lesson(
    connection: RpcConnection, params: BringingRemoveLessonParams
) -> BringingPage:
    _change_lessons(connection, lambda now, forgotten: _edit(Remove(params.line), now, forgotten))
    return _page(connection)


async def correct_lesson(
    connection: RpcConnection, params: BringingCorrectLessonParams
) -> BringingPage:
    words = in_its_voice(params.line, " ".join(params.words.split()))
    _change_lessons(
        connection, lambda now, forgotten: _edit(Correct(params.line, words), now, forgotten)
    )
    return _page(connection)


async def undo(connection: RpcConnection, params: BringingUndoParams) -> BringingPage:
    _change_lessons(
        connection,
        lambda now, forgotten: lessons.undo(
            params.change_id, by="page", now=now, forgotten=forgotten
        ),
    )
    return _page(connection)


type _Forgotten = Callable[[str], bool]


def _edit(change: Remove | Correct, now: datetime, forgotten: _Forgotten) -> Lessons:
    return lessons.edit([change], by="page", now=now, forgotten=forgotten)


def _change_lessons(
    connection: RpcConnection, change: Callable[[datetime, _Forgotten], Lessons]
) -> None:
    try:
        change(connection.accounts.clock(), update_lessons.forgotten_in(connection.database))
    except LessonsRefused as refused:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _SAID[refused.reason]) from None


async def set_decision(
    connection: RpcConnection, params: BringingSetDecisionParams
) -> BringingPage:
    try:
        bringing.save_decision_provider(params.provider)
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    return _page(connection)


async def set_webhooks(
    connection: RpcConnection, params: BringingSetWebhooksParams
) -> BringingPage:
    try:
        webhook_config.save_settings(
            mode=params.mode,
            public_url=params.public_url,
            relay_url=params.relay_url,
            relay_token=params.relay_token.get_secret_value() if params.relay_token else None,
            clear_relay_token=params.clear_relay_token,
        )
    except (ValueError, tokens.CredentialsShut) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    return _page(connection)


def _decision(connection: RpcConnection) -> BringingDecision:
    setting = config.decision_model()
    has_typesafe = bool(config.secret("TYPESAFE_API_KEY"))
    has_side = connection.accounts.side_model is not None
    legacy_provider: DecisionProvider
    if setting.provider == "off":
        legacy_provider = "off"
    elif setting.provider == "typesafe":
        legacy_provider = "typesafe"
    elif setting.provider == "auto":
        legacy_provider = "auto"
    else:
        legacy_provider = "llm"
    effective: EffectiveDecisionProvider
    if setting.provider == "off":
        effective = "off"
    elif setting.provider == "typesafe":
        effective = "typesafe" if has_typesafe else "off"
    elif setting.provider == "llm":
        effective = "llm" if has_side else "off"
    elif setting.provider != "auto":
        effective = "llm"
    elif has_typesafe:
        effective = "typesafe"
    else:
        effective = "llm" if has_side else "off"
    row = connection.database.execute(
        "SELECT COUNT(*) FROM ambient_decisions "
        "WHERE model NOT IN ('', 'watched') AND model NOT LIKE 'jev%'"
    ).fetchone()
    llm_checks = int(row[0]) if row else 0
    return BringingDecision(
        provider=legacy_provider,
        effective=effective,
        typesafe_configured=has_typesafe,
        llm_checks=llm_checks,
    )


def _webhooks(connection: RpcConnection) -> BringingWebhooks:
    hosted = paths.ROUTE_BROKER_SOCKET.exists()
    saved = webhook_config.load()
    effective: EffectiveWebhookMode = "hosted" if hosted else webhook_config.effective_mode(saved)
    startup = connection.accounts.startup_webhooks
    restart_needed = not hosted and startup is not None and saved != startup
    relay = connection.accounts.relay_broker
    return BringingWebhooks(
        hosted=hosted,
        mode=saved.mode,
        effective=effective,
        public_url=saved.public_url,
        relay_url=saved.relay_url,
        relay_token_set=bool(saved.relay_token),
        relay_connected=bool(relay is not None and relay.connected),
        restart_needed=restart_needed,
    )


def _page(connection: RpcConnection) -> BringingPage:
    now = connection.accounts.clock()
    saved = config.writing_first()
    hours = saved.hours
    return BringingPage(
        level=bringing.level(),
        hours=None
        if hours is None
        else WritingHours(start=f"{hours.start:%H:%M}", end=f"{hours.end:%H:%M}"),
        notifications_a_day=saved.notifications_a_day,
        default_notifications_a_day=bringing.default_notifications_a_day(),
        standing_checks=[
            StandingCheck(check=each.words, area=each.area) for each in heartbeat_file.kept()
        ],
        preferences=_preferences(),
        lessons=_lessons(now.astimezone(config.rep_timezone() or UTC).date()),
        week=_week(connection, now),
        changes=_changes(now - _WEEK),
        decision=_decision(connection),
        webhooks=_webhooks(connection),
        card_valuation=financial_api.valuation_enabled(connection.database),
        automated_alerts=bringing.automated_alerts(),
    )


def _preferences() -> list[str] | None:
    held = read_lines("memory")
    if held is None:
        return None
    return [as_you(line.text) for line in held if page_file(line) == "preferences"]


def _lessons(today: date) -> list[BringingLesson] | None:
    try:
        found = lessons.read()
    except LessonsRefused:
        return None
    return [
        BringingLesson(
            section=line.section,
            words=line.words,
            shown=as_you(line.words),
            record=line.evidence.words(),
            worded_by_user=line.by != "review",
        )
        for line in found.lines
        if not line.lapsed(today)
    ]


def _week(connection: RpcConnection, now: datetime) -> WeekNumbers:
    until = now.timestamp()
    log = cards_log.lines(connection.database, until - _WEEK.total_seconds(), until + 1)
    counted = cards_log.numbers(log, days=_WEEK.days)
    return WeekNumbers(
        brought=counted.brought,
        seen=counted.seen,
        acted_on=counted.acted_on,
        dismissed=counted.by_fate.get("dismissed", 0),
    )


def _changes(since: datetime) -> list[LessonChange]:
    try:
        log = lessons.history()
    except LessonsRefused:
        return []
    undone = {change.undoes for change in log if change.undoes}
    out: list[LessonChange] = []
    for change in reversed(log):
        shown = change.line or change.was
        if change.at < since or shown is None:
            continue
        was = change.was if change.op == "update" else None
        out.append(
            LessonChange(
                id=change.id,
                at=change.at.timestamp(),
                op=change.op,
                by=change.by,
                shown=as_you(shown.words),
                was_shown=None if was is None else as_you(was.words),
                why=change.why,
                undoable=change.op != "undo" and change.id not in undone,
            )
        )
    return out


BRINGING_ANSWERS = (
    rpc(
        "bringing.read",
        read,
        (
            "The whole page: the level, the hours and the number a day (the user's or the"
            " default), the standing checks, the Preferences, what Atlas noticed with each"
            " line's record, and this week's number and changes to what Atlas noticed."
        ),
    ),
    rpc(
        "bringing.set_level",
        set_level,
        "Set how much Atlas brings the user: Quiet, Balanced or Eager.",
    ),
    rpc(
        "bringing.set_card_valuation",
        set_card_valuation,
        "Switch background dollar valuation on cards on or off.",
    ),
    rpc(
        "bringing.set_automated_alerts",
        set_automated_alerts,
        ("Switch waking on automated problem alerts (CI, monitoring, security) on or off."),
    ),
    rpc(
        "bringing.set_writing_first",
        set_writing_first,
        (
            "Set the hours Atlas may write to the user first and the most notifications a day,"
            " as SetWritingFirst saves them; hours that start and end together are refused."
        ),
    ),
    rpc(
        "bringing.add_check",
        add_check,
        (
            "Add a standing check in the user's words, as UpdateStandingChecks adds one; with"
            " an area, it is that area's Tune and replaces the area's check."
        ),
    ),
    rpc(
        "bringing.remove_check",
        remove_check,
        "Take out the standing check saying these words, the area's with an area.",
    ),
    rpc(
        "bringing.remove_lesson",
        remove_lesson,
        (
            "Take a line out of what Atlas noticed; the weekly review learns it again only from"
            " later cards."
        ),
    ),
    rpc(
        "bringing.correct_lesson",
        correct_lesson,
        (
            "Give a line of what Atlas noticed the user's words, read back from the second"
            " person it was shown in; its record stays."
        ),
    ),
    rpc(
        "bringing.undo",
        undo,
        (
            "Undo one of this week's changes to what Atlas noticed: a line put back where it"
            " stood, an update's earlier words, an add taken out."
        ),
    ),
    rpc(
        "bringing.set_decision",
        set_decision,
        (
            "Choose which ambient decision classifier filters app changes: auto, typesafe, llm,"
            " or off."
        ),
    ),
    rpc(
        "bringing.set_webhooks",
        set_webhooks,
        (
            "Save self-hosted real-time webhook routing settings; seals any relay token with"
            " the Vault key."
        ),
    ),
)
