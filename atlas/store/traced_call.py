"""The traced model call the code last began (`store.traces`), which recording its usage labels."""

from contextvars import ContextVar

last: ContextVar[str | None] = ContextVar("last_traced_call", default=None)
