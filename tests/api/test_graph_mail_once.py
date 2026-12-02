"""One new Outlook message is one Observation and one Wake-up: the notice Graph sends and the
reader's own read of the same message are the same change."""

import time
from contextlib import closing

from atlas.store import db
from tests.api.google_accounts import connect_microsoft
from tests.api.model_calls import wait_calls
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.test_graph_events import ROUTE, SECRET
from tests.api.test_graph_mail_catchup import application, bind, mail_health
from tests.fakes.clock import MovableClock
from tests.fakes.fake_microsoft import FakeMicrosoft, OutlookMail
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD


def test_a_new_outlook_message_is_one_observation_and_one_wake_up(
    fake_microsoft: FakeMicrosoft, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    fake_openai.reply("Connection assessed quietly.")
    with (
        rep_client(application(fake_openai, fake_microsoft, clock)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        account = connect_microsoft(rpc, browser, fake_microsoft, "rep@contoso.com")
        wait_calls(rpc, fake_openai, 1)
        bind(account)
        until = time.monotonic() + HANG_GUARD
        while mail_health(rpc)["state"] != "monitoring":
            assert time.monotonic() < until
            time.sleep(0.05)
        fake_microsoft.mailbox("rep@contoso.com").add(
            OutlookMail(
                "buyer-po",
                "po-thread",
                "buyer@contoso.com",
                "Signed PO",
                text="The buyer replied with the signed PO.",
                received=clock().isoformat(),
            )
        )
        fake_openai.reply("The buyer sent the signed PO; nothing for the user yet.")
        fake_openai.reply("A second look at the same email.")
        notice = {
            "value": [
                {
                    "subscriptionId": "sub-mail",
                    "clientState": SECRET,
                    "tenantId": "tenant-one",
                    "changeType": "created",
                    "resource": "me/messages/buyer-po",
                    "resourceData": {"id": "buyer-po", "@odata.etag": "v1"},
                }
            ]
        }

        assert browser.post("/events/graph/" + ROUTE, json=notice).status_code == 202
        wait_calls(rpc, fake_openai, 2)
        time.sleep(1.5)

        assert len(fake_openai.requests) == 2
    with closing(db.connect()) as database:
        kept = database.execute(
            "SELECT count(*) FROM proactive_observations"
            " WHERE source = 'graph.mail' AND resource = 'me/messages/buyer-po'"
        ).fetchone()[0]
    assert kept == 1
