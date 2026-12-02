"""Atlas engine: the proactive sales agent that runs per profile on the server."""

from importlib.metadata import version

from atlas.http_pools import mend_http_pools

__version__ = version("atlas")

# Before any httpx client in the engine sends a request (atlas/http_pools.py).
mend_http_pools()
