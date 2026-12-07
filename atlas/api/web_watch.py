"""A routine's watch of a topic across the web (`WebWatch`), read through Perplexity's monitors,
which report only what they hadn't found before."""

import hashlib
import json
import re
import sqlite3
from collections.abc import Callable
from contextlib import suppress
from datetime import date, datetime
from typing import Any, cast

from atlas import config
from atlas.api.contracts.routines import WebWatch
from atlas.integrations.perplexity_monitors import MonitorGone, MonitorRun, Search, WebMonitors
from atlas.integrations.tavily import WebError
from atlas.store import (
    allowances,
    execution_cards,
    research_charges,
    routine_memory,
    tasks,
    web_monitors,
)
from atlas.store.db import transaction
from atlas.tools.untrusted import carries_a_secret

# How many of a monitor's newest findings a snapshot holds.
NEWEST_FINDINGS = 20
# A bare host name, as Perplexity takes a site to look on: no scheme, path or port.
_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,62}")

type Reservation = tuple[allowances.ExecutionAllowance, str]


def key_of(watch: WebWatch) -> str:
    """The watch's key: a hash of its fields, never its words."""
    return hashlib.sha256(json.dumps(watch.model_dump(), sort_keys=True).encode()).hexdigest()


async def snapshot(
    database: sqlite3.Connection,
    task: tasks.Task,
    monitors: WebMonitors,
    watch: WebWatch,
    clock: Callable[[], datetime],
) -> str:
    """The newest findings of the watch's monitor after a run of it now, newest first, as sorted
    JSON of each one's address, title, passage and date. A retryable WebError when the run didn't
    finish in time, was skipped or Perplexity was busy; a plain one when the search failed."""
    card = execution_cards.find(database, task.id)
    if card is None or card.routine_id is None:
        raise ValueError("A web watch is read only by its routine's run.")
    routine_id = card.routine_id
    await _delete_unwatched(database, monitors, routine_id, _watched(card))
    monitor = await _monitor(database, monitors, routine_id, task, watch)
    try:
        run = await _run(database, monitors, monitor, clock)
    except MonitorGone:
        with transaction(database):
            web_monitors.forget(database, routine_id, key_of(watch))
            routine_memory.new_baseline(database, routine_id)
        monitor = await _monitor(database, monitors, routine_id, task, watch, again=True)
        run = await _run(database, monitors, monitor, clock)
    if run.status == "failed":
        raise WebError(f"The web search failed: {run.problem or 'Perplexity gave no reason'}.")
    if run.status != "succeeded":
        raise WebError(
            "The web search was skipped this time. It looks again later.", retryable=True
        )
    found = await monitors.newest_findings(monitor, most=NEWEST_FINDINGS)
    return json.dumps(
        [
            {
                "url": each.url,
                "title": each.title,
                "snippet": each.snippet,
                "published_at": each.published_at,
            }
            for each in found
        ],
        sort_keys=True,
        ensure_ascii=False,
    )


def check(watch: WebWatch, monitors: WebMonitors | None) -> None:
    """Refuse a watch Atlas can't search for, or can't search for here (ValueError saying what to
    do): words that are blank or carry a key, a site that isn't a bare host name, or a server with
    no web monitors."""
    if (
        not watch.query.strip()
        or carries_a_secret(watch.query)
        or carries_a_secret(watch.looking_for)
    ):
        raise ValueError("Say what to watch the web for in plain words, without keys or passwords.")
    if any(not _HOST.fullmatch(domain.lower()) for domain in watch.domains):
        raise ValueError(
            "Name the sites to look on as bare site names, such as news.example.com, "
            "without https:// or a path."
        )
    if monitors is None:
        raise ValueError("Set up web watching on Atlas's server before saving a web watch.")


def _watched(card: execution_cards.Card) -> set[str]:
    definition: dict[str, Any] = json.loads(card.definition_json)
    trigger = cast(dict[str, Any], definition.get("trigger") or {})
    watches = cast(list[Any], trigger.get("watches") or [])
    return {
        key_of(WebWatch.model_validate(each))
        for each in watches
        if isinstance(each, dict) and cast(dict[str, Any], each).get("kind") == "web"
    }


async def _delete_unwatched(
    database: sqlite3.Connection, monitors: WebMonitors, routine_id: str, watched: set[str]
) -> None:
    for kept in web_monitors.of_routine(database, routine_id):
        if kept.watch in watched:
            continue
        try:
            await monitors.delete(kept.monitor_id)
        except WebError:
            continue
        web_monitors.forget(database, routine_id, kept.watch)


async def _monitor(
    database: sqlite3.Connection,
    monitors: WebMonitors,
    routine_id: str,
    task: tasks.Task,
    watch: WebWatch,
    *,
    again: bool = False,
) -> str:
    key = key_of(watch)
    kept = {each.watch: each.monitor_id for each in web_monitors.of_routine(database, routine_id)}
    if key in kept:
        return kept[key]
    once = f"{routine_id}:{key}:{task.id}" + (":again" if again else "")
    monitor = await monitors.create(
        Search(watch.query, watch.looking_for, tuple(watch.domains)),
        name=f"Atlas web watch {key[:12]}",
        once=hashlib.sha256(once.encode()).hexdigest(),
        metadata={"atlas_routine": routine_id},
    )
    web_monitors.keep(database, routine_id, key, monitor)
    return monitor


async def _run(
    database: sqlite3.Connection,
    monitors: WebMonitors,
    monitor: str,
    clock: Callable[[], datetime],
) -> MonitorRun:
    try:
        await monitors.resume(monitor)
        reservation, price = _reserve(database, clock)
        runs: int | None = None
        try:
            run = await monitors.finished(monitor, await monitors.run_now(monitor))
            runs = 1 if run.status == "succeeded" else 0
        finally:
            research_charges.settle(reservation, runs, price, 1)
    finally:
        with suppress(WebError):
            await monitors.pause(monitor)
    return run


def _reserve(
    database: sqlite3.Connection, clock: Callable[[], datetime]
) -> tuple[Reservation, research_charges.UnitPrice]:
    policy = config.execution_policy()
    price = research_charges.UnitPrice(
        date.fromisoformat(policy.perplexity_price_date), policy.perplexity_monitor_run_usd
    )
    with transaction(database):
        reservation = allowances.reserve(
            price.usd_per_unit, profile=allowances.of_profile(database, clock), kind="paid_tool"
        )
        assert reservation is not None
        research_charges.record(
            reservation, "perplexity", "profile-server-key", "web_monitor_run", 1, price
        )
    return reservation, price
