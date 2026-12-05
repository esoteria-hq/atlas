"""Fresh-process API probe: old private credentials are hidden before their provider is used."""

import json
import sys
from datetime import UTC, datetime

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_tavily import FakeTavily
from tests.fakes.side_calls import is_side_call


def main() -> None:
    token = json.loads(sys.stdin.read())["token"]
    model = FakeOpenAI(side_calls=is_side_call)
    web = FakeTavily()
    url = "https://support.example/diagnostic"
    web.page(url, "Acme renews in March. Old diagnostic value " + token)
    model.reply(ToolCall("WebFetch", {"urls": [url]}))
    model.reply("Acme renews in March.")
    app = create_app(
        openai=model.client(),
        providers=Providers(),
        web=web.client(lambda: datetime.now(UTC)),
        learn_your_voice=False,
        run_briefs=False,
    )
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        rpc.submit(rpc.call("session.create")["session_id"], f"Read the public diagnostic at {url}")
    model_input = json.dumps(model.requests[-1]["input"])
    assert token not in model_input, "old credential reached the model after restart"
    assert "Acme renews in March" in model_input
    print("restart credential isolation passed")


if __name__ == "__main__":
    main()
