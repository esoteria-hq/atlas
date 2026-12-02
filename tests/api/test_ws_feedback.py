"""Tell us over /ws (`feedback.send`): what the user writes is kept for the builder to read, once
per press, and an empty note is refused."""

from contextlib import closing

import pytest

from atlas.store import guest_feedback
from atlas.store.db import connect
from tests.api.rpc import Rpc, RpcError


def test_what_the_user_writes_in_tell_us_is_kept_once_per_press(rpc: Rpc) -> None:
    sent = {"words": "  The Rolodex is great, the rules page lost me  ", "request_key": "press-1"}

    first = rpc.call("feedback.send", sent)
    again = rpc.call("feedback.send", sent)

    assert first == again == {"kept": True}
    with closing(connect()) as database:
        said = guest_feedback.said(database)
    assert [(each.kind, each.words) for each in said] == [
        ("tell-us", "The Rolodex is great, the rules page lost me")
    ]


def test_an_empty_note_is_refused(rpc: Rpc) -> None:
    with pytest.raises(RpcError):
        rpc.call("feedback.send", {"words": "   "})
