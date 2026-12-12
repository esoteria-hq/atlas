"""Bounded non-mutating checks that a routine's trigger can start it."""

from contextlib import suppress
from uuid import UUID

from atlas import paths
from atlas.api import routine_event_coverage
from atlas.api.contracts.routines import (
    EventTrigger,
    GitHubTrigger,
    RoutineSaveParams,
    RoutineTrigger,
    ScheduleTrigger,
)
from atlas.api.routine_triggers import starts_on
from atlas.api.routine_watches import WATCH_KINDS
from atlas.api.routines import Connection
from atlas.integrations.cloud_computer_config import whole_cloud_computer
from atlas.proactive.schedules import clock_zone, next_run
from atlas.store import connections, github_events
from atlas.store import github as selections
from atlas.store.routines import RUNS_APART_SECONDS

EVENT_PRODUCTS = {
    "linear.issue": "Linear",
    "slack.thread": "slack",
    "mail.changed": "mail",
    "google.calendar": "Calendar",
    "google.drive": "Drive",
    "graph.mail": "Outlook",
    "graph.calendar": "Calendar",
    "graph.drive": "OneDrive",
    "graph.teams": "Teams",
}

_LINEAR_ACTIONS = frozenset({"create", "update"})


def check(connection: Connection, definition: RoutineSaveParams) -> list[str]:
    """Refuse a trigger that can't start the routine (ValueError saying what to do); the notes a
    save shows. Cached checks never promise future access."""
    trigger = definition.trigger
    enabled = starts_on(trigger) if definition.enabled is None else definition.enabled
    checks = ["Atlas checked it can reach what this needs, and checks again before each run."]
    if trigger.kind == "event":
        check_custom_webhooks(connection, definition.id, trigger, enabled=enabled)
        if linear_binding(trigger):
            _check_linear_binding(connection, trigger)
            checks.append(
                "Linear issue delivery for this accepted revision starts once it is set "
                "up and tested on Atlas's server; missed history is not replayed."
            )
        elif trigger.source != "custom.webhook":
            _check_event(connection, trigger, enabled=enabled)
    elif trigger.kind == "schedule":
        _check_watches(connection, trigger)
        _check_script_ready(connection, trigger)
        _check_polling(trigger, connection.accounts.clock().timestamp())
    elif trigger.kind == "github":
        _check_github(connection, trigger, enabled=enabled)
    return checks


def linear_binding(trigger: EventTrigger) -> bool:
    """Whether the trigger is a Linear team's issues delivered through an admin-configured
    binding (`linear_event_setup`): its resource a team id, its kinds `create` and `update`."""
    if trigger.source != "linear.issue" or trigger.resource is None:
        return False
    with suppress(ValueError):
        return str(UUID(trigger.resource)) == trigger.resource
    return False


def _check_linear_binding(connection: Connection, trigger: EventTrigger) -> None:
    if not trigger.event_kinds or not set(trigger.event_kinds) <= _LINEAR_ACTIONS:
        raise ValueError("Select an exact Linear team and supported issue event kinds.")
    account = (
        connections.find_connection(connection.database, trigger.connection_id)
        if trigger.connection_id
        else None
    )
    if account is None or account.provider != "linear":
        raise ValueError("Select the Linear connection for this event routine.")


def _check_event(connection: Connection, trigger: EventTrigger, *, enabled: bool) -> None:
    from atlas.api.source_handlers import describe

    if trigger.source not in EVENT_PRODUCTS:
        raise ValueError(
            "That app doesn't tell Atlas of changes, so this routine can't start when it "
            "changes: run it at a set time instead."
        )
    account = (
        connections.find_connection(connection.database, trigger.connection_id)
        if trigger.connection_id
        else None
    )
    if account is None or account.state != "connected":
        raise ValueError(
            "Connect or reconnect the selected account: "
            + (account.described if account else str(trigger.connection_id or "none chosen"))
        )
    routine_event_coverage.account(connection.database, trigger)
    health = describe(connection.database, None, connection.accounts.clock().timestamp())
    available = [
        source
        for source in health.connections
        if source.connection_id == trigger.connection_id
        and (
            source.product in {"Gmail", "Outlook"}
            if EVENT_PRODUCTS[trigger.source] == "mail"
            else source.product == EVENT_PRODUCTS[trigger.source]
        )
    ]
    self_hosted_polled = not paths.ROUTE_BROKER_SOCKET.exists() and trigger.source in {
        "mail.changed",
        "google.calendar",
        "google.drive",
        "graph.mail",
        "graph.calendar",
        "graph.drive",
        "linear.issue",
    }
    allowed_states = (
        {"monitoring", "none"}
        if self_hosted_polled
        or (trigger.source == "mail.changed" and account.provider in {"google", "microsoft"})
        else {"monitoring"}
    )
    if enabled and (
        not available or any(source.state not in allowed_states for source in available)
    ):
        raise ValueError(
            "Set up and verify this source's event coverage before enabling its routine."
        )
    if trigger.source == "slack.thread" and trigger.resource:
        from atlas.integrations.slack_events import for_connection

        channel = trigger.resource.split(":", 1)[0]
        if not any(
            channel in binding.channel_ids
            for _route, binding in for_connection(str(trigger.connection_id))
        ):
            raise ValueError("This Slack resource is outside the configured channel coverage.")


def _check_github(connection: Connection, trigger: GitHubTrigger, *, enabled: bool) -> None:
    account = (
        connections.find_connection(connection.database, trigger.connection_id)
        if trigger.connection_id
        else None
    )
    if account is None or account.provider != "github" or account.state != "connected":
        raise ValueError("Connect GitHub, then pick the Repository this routine watches.")
    if trigger.repository_id not in selections.selected(connection.database, account.id):
        raise ValueError(
            f"{trigger.repo} isn't one of the Repositories the user picked for Atlas: ask them "
            "to pick it in Settings, under GitHub, or name one they picked."
        )
    if enabled and github_events.route_of(connection.database, account.id) is None:
        raise ValueError(
            "GitHub isn't sending event deliveries to this Atlas yet, so an event routine on "
            "this Repository can't run automatically. Save it disabled or use a schedule routine "
            "until GitHub webhooks are configured."
        )


def _check_watches(connection: Connection, trigger: ScheduleTrigger) -> None:
    for watch in trigger.watches:
        WATCH_KINDS[watch.kind].ready(connection, watch.model_dump())


def _check_script_ready(connection: Connection, trigger: ScheduleTrigger) -> None:
    if trigger.check_script and whole_cloud_computer(connection.accounts.cloud_computer) is None:
        raise ValueError(
            "Set up the cloud computer before saving a routine with a pre-check script."
        )


def _check_polling(trigger: ScheduleTrigger, now: float) -> None:
    zone = clock_zone(trigger.timezone)
    previous = next_run(trigger.cron, zone, now)
    for _ in range(64):
        following = next_run(trigger.cron, zone, previous)
        if following - previous < RUNS_APART_SECONDS:
            raise ValueError(
                "A routine's runs must be at least 5 minutes apart; choose a slower schedule."
            )
        if trigger.watches and following - previous < trigger.research_poll_seconds:
            raise ValueError(
                "Research polling defaults to at least 15 minutes; explicitly select "
                "a lower interval if requested."
            )
        previous = following


def check_custom_webhooks(
    connection: Connection,
    routine_id: str | None,
    trigger: RoutineTrigger | dict[str, object] | None,
    *,
    enabled: bool,
) -> None:
    """A custom webhook's routine is switched on only once a signed test delivery of its current
    secret arrived."""
    source = (
        trigger.get("source") if isinstance(trigger, dict) else getattr(trigger, "source", None)
    )
    if source != "custom.webhook" or not enabled:
        return
    from atlas.integrations.custom_webhooks import for_routine

    if not routine_id:
        raise ValueError(
            "Save this webhook workflow disabled, configure it and verify a signed test first."
        )
    for route, binding in for_routine(routine_id):
        if connection.database.execute(
            "SELECT 1 FROM custom_webhook_receipts WHERE route=? AND generation=?",
            (route, binding.generation),
        ).fetchone():
            return
    raise ValueError(
        "Configure and verify a signed delivery for the current webhook secret before enabling."
    )
