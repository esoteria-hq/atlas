"""Hand ready meeting evidence and the promises on the Rolodex's pages to proactive Atlas."""

from atlas.connections.reach import Using
from atlas.store import observations, promise_observations


async def receive(using: Using) -> None:
    now = using.clock().timestamp()
    for observation in promise_observations.ready_meetings(using.database, now):
        observations.receive(using.database, observation, now)
    for observation in promise_observations.pending_promises(using.database, now):
        observations.receive(using.database, observation, now)
