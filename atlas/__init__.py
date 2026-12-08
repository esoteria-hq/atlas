"""Atlas engine: the proactive AI agent that runs per profile."""

from importlib.metadata import version

from atlas.http_pools import mend_http_pools

__version__ = version("atlas")

# Before any httpx client in the engine sends a request (atlas/http_pools.py).
mend_http_pools()
