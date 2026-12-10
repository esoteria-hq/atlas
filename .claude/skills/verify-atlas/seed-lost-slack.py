"""After seed-world.py, try Globex through the productivity fixture's real Slack executor.

Usage: ATLAS_HOME=.verify/<run>/home uv run python \
    .claude/skills/verify-atlas/seed-lost-slack.py --port <engine-port>
The engine must be the scripted productivity fixture. Nothing reaches real Slack.
With --long-twins instead of --port, add only two unresolved invitation drafts locally, then
reload the desktop. This works without restarting a running engine. With --reconnect beside
--port, after the seed: Slack posts again and the user signs in again to the same connection.
"""

import argparse
import json
import os
import time
import uuid
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import httpx
from lost_slack import Call, Json, long_twins
from websockets.sync.client import connect

from atlas.store import lost_access
from tests.waits import HANG_GUARD


def settled(call: Call, client: httpx.Client, token: str) -> None:
    """Finish source admission before revoking Slack so its initial assessment cannot be held."""
    deadline = time.monotonic() + HANG_GUARD
    while True:
        response = client.get(
            "/verification/pending",
            headers={"Authorization": f"Bearer {token}"},
        )
        response.raise_for_status()
        pending = response.json()
        sources = call("source.list", {})["connections"]
        tasks = call("task.list", {})["tasks"]
        if (
            not pending["connections"]
            and not pending["observations"]
            and not any(source.get("pending", 0) for source in sources)
            and not any(task["status"] in {"ready", "running"} for task in tasks)
        ):
            return
        if time.monotonic() >= deadline:
            raise ValueError(
                "The fixture's source assessment did not settle before the hang guard."
            )
        time.sleep(0.05)


def control(client: httpx.Client, token: str, name: str, **given: object) -> Json:
    """One of the fixture's named provider controls."""
    response = client.post(
        "/verification/scenario",
        json={"scenario": name, **given},
        headers={"Authorization": f"Bearer {token}"},
    )
    response.raise_for_status()
    return response.json()


def sign_in(call: Call, client: httpx.Client, code: str) -> None:
    """Connect Slack through the engine's own OAuth start and callback, as Connectors does."""
    begun = call("connection.start", {"provider": "slack", "request_key": uuid.uuid4().hex})
    state = dict(parse_qsl(urlsplit(begun["url"]).query))["state"]
    returned = client.get("/oauth/callback", params={"state": state, "code": code})
    returned.raise_for_status()


def reconnect(call: Call, client: httpx.Client, *, token: str = "dev") -> Json:
    """After `seed`: Slack posts again and the user signs in again to the same connection."""
    sign_in(call, client, control(client, token, "lost-slack-restore")["code"])
    [account] = [
        account
        for account in call("connection.list", {})["connections"]
        if account["provider"] == "slack"
        and (account.get("workspace") or {}).get("address") == "northwind.slack.com"
    ]
    return {"connection_id": account["id"], "state": account["state"]}


def chat(call: Call, client: httpx.Client, words: str, *, token: str = "dev") -> Json:
    """Slack signed in, refusing posts, and the next chat saying `words` drafts a post to #deals."""
    sign_in(call, client, control(client, token, "lost-slack-prepare")["code"])
    [account] = [
        account
        for account in call("connection.list", {})["connections"]
        if account["provider"] == "slack"
        and (account.get("workspace") or {}).get("address") == "northwind.slack.com"
    ]
    settled(call, client, token)
    queued = control(client, token, "lost-slack-chat-draft", words=words)
    return {"connection_id": account["id"], "state": account["state"], **queued}


def seed(call: Call, client: httpx.Client, *, token: str = "dev") -> Json:
    """Seed using the public RPC/OAuth boundary and the fixture's named provider controls."""
    sign_in(call, client, control(client, token, "lost-slack-prepare")["code"])
    matches = [
        account
        for account in call("connection.list", {})["connections"]
        if account["provider"] == "slack"
        and (account.get("workspace") or {}).get("address") == "northwind.slack.com"
    ]
    if len(matches) != 1:
        raise ValueError("Expected exactly one synthetic Northwind Slack connection.")
    settled(call, client, token)
    result = control(client, token, "lost-slack-bind", connection_id=matches[0]["id"])
    card = next(
        card for card in call("approval.list", {})["cards"] if card["id"] == result["returned_id"]
    )
    call(
        "approval.decide",
        {
            "approval_id": card["id"],
            "decision": "approve",
            "expected_revision": card["content_revision"],
            "decision_id": uuid.uuid4().hex,
        },
    )
    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = call("approval.list", {})["cards"]
        returned = next(card for card in cards if card["id"] == result["returned_id"])
        stuck = [
            card
            for card in call("execution.list", {})["cards"]
            if card.get("origin") == {"kind": "connection", "id": result["connection_id"]}
        ]
        if returned["status"] == "pending" and returned["lifecycle"].get("failed_before") and stuck:
            held = [
                task
                for task in call("task.list", {})["tasks"]
                if task.get("wait_reason") == lost_access.HELD
            ]
            if held:
                raise ValueError("The lost-Slack fixture must have no held run.")
            return {**result, "execution_id": stuck[0]["id"]}
        if time.monotonic() >= deadline:
            raise ValueError(
                "The real Slack send and connection watcher did not settle before the hang guard."
            )
        time.sleep(0.05)


def main() -> None:
    home = os.environ.get("ATLAS_HOME", "").strip()
    if not home or Path(home).expanduser().resolve() == (Path.home() / ".atlas").resolve():
        raise SystemExit("Set ATLAS_HOME to a run's profile; this never writes ~/.atlas.")
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int)
    parser.add_argument("--long-twins", action="store_true")
    parser.add_argument("--reconnect", action="store_true")
    parser.add_argument("--chat", metavar="WORDS")
    args = parser.parse_args()
    if args.long_twins:
        print(json.dumps(long_twins(), indent=2))
        return
    if args.port is None:
        parser.error("--port is required for the lost-Slack send")
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{args.port}", timeout=30) as client,
        connect(
            f"ws://127.0.0.1:{args.port}/ws", additional_headers={"Authorization": "Bearer dev"}
        ) as socket,
    ):

        def call(method: str, params: Json) -> Json:
            request_id = uuid.uuid4().hex
            socket.send(
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "method": method,
                        "params": params,
                    }
                )
            )
            while True:
                response: Json = json.loads(socket.recv(timeout=30))
                if response.get("id") == request_id:
                    if "error" in response:
                        raise ValueError(response["error"])
                    return response["result"]

        if args.chat:
            print(json.dumps(chat(call, client, args.chat), indent=2))
            return
        print(json.dumps((reconnect if args.reconnect else seed)(call, client), indent=2))


if __name__ == "__main__":
    main()
