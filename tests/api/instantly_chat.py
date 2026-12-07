"""Connecting the pretend Instantly the way the user does (a key pasted on the Instantly tile),
and a campaign Atlas made there from a prospect list."""

from contextlib import closing

from atlas.store.db import connect
from atlas.store.prospects import Prospect, make_list
from tests.api.apollo_chat import run_tool
from tests.api.rpc import Rpc
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI

ACME_KEY = "inst-key-acme-0123456789"


def connect_instantly(rpc: Rpc, fake_instantly: FakeInstantly, key: str = ACME_KEY) -> None:
    """Paste `key` on the Instantly tile; the pretend Instantly's requests start empty after."""
    added = rpc.call("connection.add_key", {"connector": "instantly", "key": key, "settings": {}})
    assert added["refused"] is None, added["refused"]
    fake_instantly.requests.clear()


def atlas_campaign(fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly) -> str:
    """A campaign Atlas made in the connected workspace ws-acme, sending from
    priya@acme-mail.com to a list of one, Anna Weber; its id. The pretend Instantly's requests
    start empty after."""
    fake_instantly.add_account("ws-acme", "priya@acme-mail.com")
    with closing(connect()) as database:
        anna = Prospect(name="Anna Weber", company="Werk 1 GmbH", email="anna@werk1.de")
        made = make_list(
            database,
            name="Werk heads",
            ask="Heads of sustainability",
            source="apollo",
            search={},
            people=[anna],
            session_id=None,
            now=1.0,
        )
    arguments = {
        "list": made.list.id,
        "name": "Germany",
        "sequence": [{"subject": "Hello", "body": "Hi {{firstName}}"}],
        "sending_accounts": ["priya@acme-mail.com"],
    }
    result, _ = run_tool(fake_openai, rpc, "CreateInstantlyCampaign", arguments)
    fake_instantly.requests.clear()
    return result["campaign_id"]
