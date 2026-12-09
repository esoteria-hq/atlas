"""How Atlas's work finds its work area. The first rule that answers wins:

1. The desktop said so: the chat was started from an area page (`chat_areas.started_from`).
2. A routine's run takes its routine's area (`routine_area`): a routine made from a suggestion
   takes the suggestion's, one made in a chat that chat's, one Atlas made to finish a task that
   task's chat's.
   A Wake-up takes the area of the Tune check that found its work, else its Open item's
   (`open_item_area`).
3. The skill the run loads, by the starter table (`work_areas.area_of_skill`).
4. The business category of the app a card acts in, a hosted one's included, or the work stopped
   on until the user connects it again (`work_areas.CATEGORY_AREAS`); a campaign's work is Sales,
   a money app's change or purchase Finance. A held call that names no app acts in its tool's
   (a Notion edit: Operations).
5. A card in mail, calendar or chat: the Rolodex relationship of the person it reaches
   (`work_areas.RELATIONSHIP_AREAS`). Anyone else gives no area, and neither does a channel: a
   Slack post to one reaches no person, so it takes its chat's area.

The area is the chat's, kept once (`chat_areas.place`): a Subagent's work places the chat it
works for. Rules 1 and 2 answer before the run starts, so nothing later moves them; between 3
and 4 or 5 the first to happen places the chat, and a run loads its skill before it acts.

A card in a chat the user started from an area page keeps that area: the user's choice beats
the card's own rules. Any other card keeps the area rules 4 and 5 give it, whatever its chat's,
since one chat Atlas placed can hold a prospect's email and a Brex memo; only a card they give
none reads its chat's."""

import sqlite3
from typing import cast

from atlas import apps, connector_action_words, hosted_mcp_catalog, native_connectors, work_areas
from atlas.card_kinds import CardKind, facts
from atlas.store import (
    card_recipients,
    chat_areas,
    rolodex_pages,
    rolodex_people,
    routine_suggestions,
    routines,
)
from atlas.store.approvals import Card
from atlas.store.chat_lifecycles import CARD_WORK_AREAS
from atlas.store.connections import PROVIDER_NAMES
from atlas.store.db import transaction
from atlas.work_areas import AppCategory, WorkArea

# Card kinds whose area is their own, whatever app they name.
_KIND_AREAS: dict[CardKind, WorkArea] = {
    "instantly.send": "sales",
    "finance.write": "finance",
    "finance.buy": "finance",
}


def routine_area(database: sqlite3.Connection, routine_id: str) -> WorkArea | None:
    """Rule 2: the area of the suggestion the routine was added from, of the chat it was made in,
    or of the task Atlas made it to finish; None for any other routine."""
    if area := routine_suggestions.area_of_added(database, routine_id):
        return area
    if chat := routines.asked_in(database, routine_id):
        return chat_areas.area_of(database, chat)
    made = routines.made_by(database, routine_id)
    if made is None or made.continues_task_id is None:
        return None
    row = database.execute(
        "SELECT session_id FROM tasks WHERE id = ?", (made.continues_task_id,)
    ).fetchone()
    return chat_areas.area_of(database, row[0]) if row else None


def routine_run(database: sqlite3.Connection, routine_id: str, session_id: str) -> None:
    """Rule 2, as a routine's run starts in `session_id`."""
    chat_areas.place(database, session_id, routine_area(database, routine_id))


def wake_up(
    database: sqlite3.Connection, session_id: str, found_by: WorkArea | None, item: str | None
) -> None:
    """Rule 2, as a Wake-up starts in `session_id`: the area of the Tune check that found its work
    (`found_by`), else of its Open item `item`."""
    chat_areas.place(
        database, session_id, found_by or (open_item_area(database, item) if item else None)
    )


def open_item_area(database: sqlite3.Connection, item: str) -> WorkArea | None:
    """The area of the chat whose work wrote the Open item `item`, else of the newest Wake-up for
    it that has one: a round keeps the item a Tune check found, and only its Wake-up has the
    area, whatever area the round's own chat took."""
    row = database.execute(
        "SELECT t.session_id FROM open_items i JOIN tasks t ON t.id = i.origin_task_id "
        "WHERE i.id = ? AND NOT EXISTS (SELECT 1 FROM tasks r WHERE r.session_id = t.session_id "
        "AND r.parent_id IS NULL AND r.trigger = 'round')",
        (item,),
    ).fetchone()
    if row and (area := chat_areas.area_of(database, row[0])):
        return area
    row = database.execute(
        "SELECT s.area FROM execution_cards c JOIN tasks t ON t.id = c.task_id "
        "JOIN sessions s ON s.id = t.session_id "
        "WHERE c.open_item_id = ? AND s.area IS NOT NULL ORDER BY c.scheduled_at DESC LIMIT 1",
        (item,),
    ).fetchone()
    return cast(WorkArea, row[0]) if row else None


def skill_loaded(database: sqlite3.Connection, session_id: str, skill: str) -> None:
    """Rule 3, as the run of `session_id` loads the skill named `skill`."""
    area = work_areas.area_of_skill(skill) or _skill_provider_area(skill)
    chat_areas.place(database, session_id, area)


def tool_used(
    database: sqlite3.Connection,
    session_id: str,
    tool_name: str,
    arguments: dict[str, object],
) -> None:
    """Rule 4 for read/action tools: when a call touches a non-communication app (by connection,
    named app/provider, or tool namespace), place an untagged chat in that app's area."""
    category = _tool_category(database, tool_name, arguments)
    if category is not None and category != "communication":
        chat_areas.place(database, session_id, work_areas.CATEGORY_AREAS.get(category))


def card_made(database: sqlite3.Connection, card: Card) -> WorkArea | None:
    """As `card` is proposed, the card keeps the area the user chose for its chat, else the one
    rules 4 and 5 give, which places its chat. The area, None when neither gives one."""
    area = chat_areas.chosen_area(database, card.session_id) or card_area(database, card)
    if area is not None:
        with transaction(database):
            CARD_WORK_AREAS.move(database, card.id, area, sources=("unset",))
    chat_areas.place(database, card.session_id, area)
    return area


def stuck_on(database: sqlite3.Connection, task_id: str, provider: str) -> None:
    """Rule 4, as the work of `task_id` stops until the user connects the app `provider` again."""
    row = database.execute("SELECT session_id FROM tasks WHERE id = ?", (task_id,)).fetchone()
    category = _category(provider)
    if row and category != "communication":
        chat_areas.place(
            database, row[0], work_areas.CATEGORY_AREAS.get(category) if category else None
        )


def campaign_made(database: sqlite3.Connection, session_id: str) -> None:
    """Rule 4 for a campaign: its chat's work is Sales."""
    chat_areas.place(database, session_id, "sales")


def card_area(database: sqlite3.Connection, card: Card) -> WorkArea | None:
    """The area `card` places its chat in: its kind's own, else its app's category's, else, in
    mail, calendar or chat, the area of the first person it reaches whose relationship has one."""
    if card.kind in _KIND_AREAS:
        return _KIND_AREAS[card.kind]
    category = _hosted_category(database, card.connection_id) or _category(_app_of(database, card))
    if category != "communication":
        return work_areas.CATEGORY_AREAS.get(category) if category else None
    if not rolodex_pages.made():
        return None
    for handle in card_recipients.recipients(card.kind, card.payload, card.account):
        page = rolodex_people.page_for_address(handle)
        relationship = page.top.get("relationship") if page else None
        if area := work_areas.RELATIONSHIP_AREAS.get(str(relationship)):
            return area
    return None


def _app_of(database: sqlite3.Connection, card: Card) -> str | None:
    """The id of the app `card` acts in: its connection's, else the one its kind or its payload
    names, else, for a held call, its tool's namespace's; None when it names none."""
    row = database.execute(
        "SELECT provider FROM connections WHERE id = ?", (card.connection_id,)
    ).fetchone()
    if row:
        return str(row[0])
    kind = facts(card.kind)
    if kind.account_providers:
        return kind.account_providers[0]
    if kind.request_provider or kind.mac_app:
        return kind.request_provider or kind.mac_app
    payload = card.payload
    arguments = payload.get("arguments")
    called = cast(dict[str, object], arguments) if isinstance(arguments, dict) else {}
    named: object = (
        payload.get("crm") or called.get("app") or payload.get("provider") or payload.get("app")
    )
    if named:
        return _provider_named(str(named))
    tool = payload.get("tool")
    return connector_action_words.namespace_of(tool) if isinstance(tool, str) else None


def _hosted_category(database: sqlite3.Connection, connection_id: str | None) -> AppCategory | None:
    """The category of the hosted app the connection `connection_id` is to; None for any other
    connection."""
    row = database.execute(
        "SELECT preset_id FROM custom_mcp WHERE connection_id = ?", (connection_id,)
    ).fetchone()
    preset = next((p for p in hosted_mcp_catalog.presets() if row and p.id == row[0]), None)
    return work_areas.hosted_category(preset) if preset else None


def _provider_named(named: str) -> str | None:
    """The provider `named` is, by its id or its name."""
    wanted = named.casefold()
    return next(
        (
            provider
            for provider, name in PROVIDER_NAMES.items()
            if wanted in (provider.casefold(), name.casefold())
        ),
        None,
    )


def _skill_provider_area(skill: str) -> WorkArea | None:
    """Resolve `using-<provider>` or `<provider>-*` skills via the provider's business category."""
    candidates: list[str] = []
    if skill.startswith("using-"):
        raw = skill.removeprefix("using-")
        candidates.extend((raw.replace("-", "_"), raw))
    elif "-" in skill:
        prefix = skill.split("-", 1)[0]
        candidates.append(prefix)
    for provider in candidates:
        category = _category(provider)
        if category is not None and category != "communication":
            return work_areas.CATEGORY_AREAS.get(category)
    return None


def _tool_category(
    database: sqlite3.Connection, tool_name: str, arguments: dict[str, object]
) -> AppCategory | None:
    conn_id = arguments.get("connection_id") or arguments.get("connection")
    if isinstance(conn_id, str) and conn_id:
        if hosted := _hosted_category(database, conn_id):
            return hosted
        row = database.execute(
            "SELECT provider FROM connections WHERE id = ?", (conn_id,)
        ).fetchone()
        if row:
            return _category(str(row[0]))
    named = arguments.get("crm") or arguments.get("app") or arguments.get("provider")
    if isinstance(named, str) and named:
        provider = _provider_named(named) or named.casefold().replace("-", "_")
        if category := _category(provider):
            return category
    namespace = connector_action_words.namespace_of(tool_name)
    return _category(namespace) if namespace else None


def _category(provider: str | None) -> AppCategory | None:
    """The business category of the app `provider` is: its own, else its shelf's."""
    if provider is None:
        return None
    if provider in work_areas.APP_CATEGORIES:
        return work_areas.APP_CATEGORIES[provider]
    if provider in work_areas.HOSTED_APP_CATEGORIES:
        return work_areas.HOSTED_APP_CATEGORIES[provider]
    native = native_connectors.native_connector(provider)
    shelf = native.tile.shelf if native and native.tile else None
    if shelf is None and (app := apps.app_named(provider)):
        shelf = app.shelf
    return work_areas.SHELF_CATEGORIES.get(shelf) if shelf else None
