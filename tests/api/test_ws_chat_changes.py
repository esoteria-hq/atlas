"""When one device changes a chat, another can refresh even outside the watched list."""

from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from atlas.api.page_changes import CHATS_LISTED
from atlas.store.db import connect
from atlas.store.sessions import Message, add_message, create_session
from tests.api.rpc import Json, Rpc


@pytest.mark.parametrize(
    "method", ["reply.rate", "session.rename", "session.set_area", "session.delete"]
)
def test_a_chat_change_tells_other_devices_after_the_answer(
    client: TestClient, rpc: Rpc, method: str
) -> None:
    with closing(connect()) as db:
        create_session(db, "older", source="chat", model="gpt-6", now=1.0)
        asked = add_message(db, "older", Message("user", "When?"), now=2.0)
        add_message(db, "older", Message("assistant", "Tomorrow."), now=3.0)
        for i in range(CHATS_LISTED):
            session = f"newer-{i}"
            create_session(db, session, source="chat", model="gpt-6", now=4.0)
            add_message(db, session, Message("user", "Another question"), now=5.0)

    changes: dict[str, Json] = {
        "reply.rate": {"message_id": asked, "rating": "up"},
        "session.rename": {"title": "The date"},
        "session.set_area": {"area": "sales"},
        "session.delete": {},
    }
    changed = {"type": "pages.changed", "payload": {"pages": ["chats"]}}
    with client.websocket_connect("/ws") as socket:
        phone = Rpc(socket)
        phone.received()
        rpc.received()
        sent = rpc.send(method, {"session_id": "older", **changes[method]})
        assert changed not in rpc.events_before_answer(sent)
        assert changed in phone.received()
