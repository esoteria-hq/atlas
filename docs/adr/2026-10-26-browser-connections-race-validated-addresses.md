# Browser connections race validated addresses

A public hostname can resolve to several addresses while its first address silently drops TCP
connections. The cloud browser's sequential connection attempt consumed the whole connection
deadline before reaching a healthy address; a real raw GitHub request reproduced this while
three other resolved addresses answered in about 0.3 seconds.

The Cloud route validates the complete resolved set before starting any connection, then races
only those numeric addresses with 250 ms between starts. It performs no second DNS lookup and
adds no model-selected address, proxy bypass or website-request replay. The existing proxy open
deadline applies. A mixed public/private answer refuses every address before dialing.

Only the selected socket receives the browser's request bytes. Losing connection attempts are
cancelled and joined, and their sockets are closed before returning; cancellation during cleanup
also closes the selected socket. This uses a few extra connection attempts to avoid a full
timeout on one unhealthy address without relaxing network admission.
