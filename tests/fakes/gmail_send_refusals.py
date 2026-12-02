"""Sends Gmail refuses by recipient (`FakeGoogle.send_refusals`): the next send addressed to one
person fails with the status the test chose, taking nothing of it, while every other send goes."""

from email.utils import getaddresses

from tests.fakes.google_data import parsed_sent

type Json = dict[str, object]


class SendRefusals:
    def __init__(self) -> None:
        self._next: dict[str, int] = {}

    def refuse_next_to(self, recipient: str, status: int) -> None:
        """Gmail refuses the next send addressed to `recipient` with `status`."""
        self._next[recipient.lower()] = status

    def refused(self, body: Json) -> int | None:
        """The status this send is refused with, once; None when it goes."""
        to = getaddresses([str(parsed_sent(body).message["To"] or "")])
        return next((self._next.pop(a.lower()) for _, a in to if a.lower() in self._next), None)
