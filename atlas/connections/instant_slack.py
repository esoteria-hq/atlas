"""Slack telling Atlas of a change: the route broker lists the rep's DMs and channels, confirmed
with their own sign-in, behind the Slack app's one Events URL, and the profile keeps the same
list to verify each event against. Joining or leaving a conversation sets it up again."""

import logging

from atlas import config
from atlas.connections.reach import Reach
from atlas.integrations import slack_events
from atlas.integrations.route_broker import RouteBroker

logger = logging.getLogger(__name__)


async def install(reach: Reach, broker: RouteBroker) -> None:
    await refresh(reach, broker)


async def refresh(reach: Reach, broker: RouteBroker) -> None:
    """Refresh membership while retaining accepted changes in still-visible conversations."""
    secret = config.secret("SLACK_SIGNING_SECRET")
    if not secret:
        logger.error("Slack's instant notices need SLACK_SIGNING_SECRET in the key file")
        raise ValueError(
            "Slack's instant updates aren't available yet on your Atlas. Esoteria is "
            "setting them up."
        )
    connection = reach.connection.id
    member = await reach.call(lambda token: broker.slack(connection, token))
    previous = slack_events.load(slack_events.binding_key(member.route, connection))
    same_identity = bool(
        previous
        and previous.workspace_id == member.workspace_id
        and previous.secret == secret
        # A binding saved before member ids were kept names none.
        and previous.user_id in {"", member.user_id}
    )
    revision = (
        previous.revision
        if previous and same_identity
        else max(
            (bound.revision for _key, bound in slack_events.for_connection(connection)), default=0
        )
        + 1
    )
    # A DM can't be left, so the same member's DM already kept stays: Slack's listing may not
    # show a new DM yet, or may have been fetched before it existed (`slack_events.keep_channel`).
    same_member = previous is not None and same_identity and previous.user_id == member.user_id
    kept_dms = tuple(
        channel
        for channel in (previous.channel_ids if previous and same_member else ())
        if channel.startswith("D") and channel not in member.channel_ids
    )
    channels = (*member.channel_ids, *kept_dms)[: slack_events.MOST_CHANNELS]
    slack_events.save(
        member.route,
        slack_events.Binding(
            connection,
            member.workspace_id,
            channels,
            revision,
            secret,
            member.user_id,
        ),
    )


async def remove(reach: Reach, broker: RouteBroker) -> None:
    """Nothing to stop at Slack: its one Events URL serves every rep; forgetting the routes is
    what stops this rep's events."""
