"""The provider workspace a sign-in, and so the connection it makes, is in: shared by integrations
(who signed in, and where) and the store (each connection), which the import rules keep apart."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Workspace:
    """A workspace: id, name and optional address (Slack uses acme.slack.com)."""

    id: str
    name: str
    address: str
