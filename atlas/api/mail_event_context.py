"""Read a changed mail conversation again, whole, as it stands now: the mail family's fresh-read
adapter (`fresh_reads`), which only reads."""

from typing import cast

from atlas import config, mail_evidence
from atlas.api.fresh_reads import Fresh, Unreadable
from atlas.connections import mail, mail_reading
from atlas.connections.reach import Using, reach_by_id
from atlas.devices.devices import Devices
from atlas.integrations.errors import ProviderError
from atlas.store import observations, source_echoes, tasks

ACCESS_CHANGED = "Mail access changed. Reconnect the required account to continue this work."


async def read(
    using: Using,
    task: tasks.Task,
    observation: observations.Observation,
    _devices: Devices | None,
) -> Fresh:
    """The conversation the change belongs to, with which of its messages Atlas sent. Raises
    Unreadable when the account can't read mail any more."""
    reach = reach_by_id(using, observation.connection_id)
    if reach is None or not mail_reading.readable(reach):
        raise Unreadable("Mail access changed.", sentence=ACCESS_CHANGED)
    header = observation.context.get("message")
    thread_id = (
        cast(dict[str, object], header).get("thread_id") if isinstance(header, dict) else None
    )
    if not isinstance(thread_id, str):
        recovered = await mail_reading.message(reach, observation.resource)
        thread_id = recovered.thread_id if recovered else None
        header = {"thread_id": thread_id}
    if not isinstance(thread_id, str):
        raise ProviderError(
            "not_found", "The changed conversation no longer has a readable reference."
        )
    current_thread = await mail.read_thread(reach, thread_id)
    echoes = source_echoes.mail(
        using.database,
        observation.connection_id,
        [message.message_id for message in current_thread.messages],
    )
    return Fresh(
        {
            "current_thread": mail_evidence.whole(
                current_thread, account=reach.account, zone=config.rep_timezone(), now=using.clock()
            ),
            "message": header,
            "known_atlas_send_ids": echoes,
        },
        left_out=["attachments are listed, not opened"]
        if any(message.attachments for message in current_thread.messages)
        else (),
    )
