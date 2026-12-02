"""`up --fixture switched-off-computer`: the real engine (`create_app`) on a server profile whose
cloud computer is switched off, so deleting chats and Forget everything can be timed against it.

- The engine has a machine broker, as on the server: `CloudComputer(..., waker=MachineBroker(...))`.
  The broker is a stand-in on a short Unix socket speaking the real one's protocol
  (`atlas.integrations.machine_broker`, one JSON line in, one out): `status` answers sleeping,
  `wake` starting (it never becomes ready), `usage` a priced machine, and `follow` holds the line
  open without answering, as the real one does until it decides a stage itself.
- The cloud computer's address is a black hole (`BLACK_HOLE`): nothing answers and nothing
  refuses, so every connect waits out its own timeout, as one to a stopped EC2 machine's address
  does. Each request the engine sends it goes through a counting transport over httpx's own, so
  `fixture evidence` lists every contact (path, start, seconds, how it ended).
- `fixture wake <seconds>` switches the machine on: from then the broker says ready (its held
  `follow` too) and the cloud computer answers every request itself, after `<seconds>` (0.3
  unless given: a production cleanup's trip, features/cloud-computer.md). Each contact names the
  timed engine call it was made inside (`caller`), empty for the engine's own upkeep, whose
  passes are timed as `upkeep pass`.
- The model is scripted (`fixture_model.py`); nothing here calls it.

Seed the chats with `seed-finished-chats.py` (verify-atlas, features/cloud-computer.md).
"""

import argparse
import asyncio
import contextvars
import importlib
import json
import socketserver
import sys
import tempfile
import threading
import time
from collections import Counter
from contextlib import closing
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from fixture_model import scripted_model  # beside this file, on the script's path

from atlas import paths
from atlas.api.app import create_app
from atlas.integrations.cloud_computer import CloudComputer, save_cloud_computer
from atlas.integrations.machine_broker import MachineBroker
from atlas.store import db

# A private address no host holds: a connect to it is neither answered nor refused, so it waits
# out the client's connect timeout (measured in the Linux container, features/cloud-computer.md).
BLACK_HOLE = "http://10.255.255.1:8080"
KEY = "verify-switched-off-computer"
# The timed engine call a contact is made inside (`Handlers`), carried into the tasks it starts.
CALLER: contextvars.ContextVar[str] = contextvars.ContextVar("caller", default="")


class Broker:
    """The stand-in machine broker: a switched-off machine that never finishes starting."""

    def __init__(self) -> None:
        self.woke = threading.Event()
        self.folder = Path(tempfile.mkdtemp(prefix="atlas-off-", dir="/tmp"))
        self.socket = self.folder / "broker.sock"
        self.asks: Counter[str] = Counter()
        self.lock = threading.Lock()
        broker = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self) -> None:
                line = self.rfile.readline()
                if not line:
                    return
                asked = json.loads(line)
                operation = str(asked.get("op", ""))
                with broker.lock:
                    broker.asks[operation] += 1
                if operation == "follow":
                    if asked.get("seen") == "woke":
                        self.rfile.read()
                        return
                    broker.woke.wait()
                    self.wfile.write(
                        json.dumps({"state": "ready", "stamp": "woke"}).encode() + b"\n"
                    )
                    return
                self.wfile.write(json.dumps(broker.answer(operation)).encode() + b"\n")

        self.server = socketserver.ThreadingUnixStreamServer(str(self.socket), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def answer(self, operation: str) -> dict[str, Any]:
        if operation in ("status", "wake") and self.woke.is_set():
            return {"state": "ready"}
        if operation == "status":
            return {"state": "sleeping"}
        if operation == "wake":
            return {"state": "starting"}
        if operation == "usage":
            return {
                "machine_id": "i-switched-off",
                "seconds": 0,
                "hour_usd": 0.1,
                "pricing_configured": True,
            }
        return {"error": f"unknown op {operation}"}


class CountingTransport(httpx.AsyncBaseTransport):
    """httpx's own transport, noting each request the engine sends the cloud computer; once
    `answer_after` is set (the machine woke), it answers each itself after that many seconds."""

    def __init__(self) -> None:
        self._inner = httpx.AsyncHTTPTransport()
        self.contacts: list[dict[str, Any]] = []
        self.answer_after: float | None = None
        self.in_flight = 0
        self.most_in_flight = 0

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        started = time.time()
        contact: dict[str, Any] = {
            "method": request.method,
            "path": request.url.path,
            "started": round(started, 3),
            "caller": CALLER.get(),
        }
        self.contacts.append(contact)
        self.in_flight += 1
        self.most_in_flight = max(self.most_in_flight, self.in_flight)
        try:
            if self.answer_after is not None:
                await asyncio.sleep(self.answer_after)
                response = httpx.Response(200, json={}, request=request)
                contact["outcome"] = 200
                return response
            response = await self._inner.handle_async_request(request)
        except BaseException as error:
            contact["outcome"] = type(error).__name__
            raise
        else:
            contact["outcome"] = response.status_code
            return response
        finally:
            self.in_flight -= 1
            contact["seconds"] = round(time.time() - started, 3)

    async def aclose(self) -> None:
        await self._inner.aclose()


class Handlers:
    """When the engine's deletes ran: each `session.delete`, Forget everything's store work, and
    each chat it took, wrapped where their callers look them up (the module's name), so the
    engine's own code is unchanged. A name the engine no longer has is listed as missing."""

    WRAPPED = (
        ("atlas.api.ws", "forget_session", "session.delete"),
        ("atlas.api.forgetting", "_forget", "forget everything"),
        ("atlas.api.forgetting", "forget_session", "forget everything: one chat"),
        ("atlas.api.task_recovery", "_upkeep", "upkeep pass"),
    )

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.missing: list[str] = []
        for module_name, name, label in self.WRAPPED:
            module = importlib.import_module(module_name)
            if not hasattr(module, name):
                self.missing.append(f"{module_name}.{name}")
                continue
            setattr(module, name, self._timed(getattr(module, name), label))

    def _timed(self, inner: Any, label: str) -> Any:
        async def timed(*args: Any, **kwargs: Any) -> Any:
            call: dict[str, Any] = {"what": label, "started": round(time.time(), 3)}
            self.calls.append(call)
            caller = CALLER.set(label if label != "upkeep pass" else "")
            try:
                return await inner(*args, **kwargs)
            finally:
                CALLER.reset(caller)
                call["seconds"] = round(time.time() - call["started"], 3)

        return timed


def profile_reads() -> dict[str, Any]:
    """What the profile holds now: its chats and tasks, how many Stops are owed, and each task
    cleanup still owed."""
    with closing(db.connect()) as database:
        return {
            "sessions": database.execute("SELECT count(*) FROM sessions").fetchone()[0],
            "tasks": database.execute("SELECT count(*) FROM tasks").fetchone()[0],
            "task_revocations": database.execute(
                "SELECT count(*) FROM task_revocations"
            ).fetchone()[0],
            "task_cleanup": [
                {"task_id": task_id, "attempts": attempts, "retry_at": retry_at}
                for task_id, attempts, retry_at in database.execute(
                    "SELECT task_id,attempts,retry_at FROM task_cleanup ORDER BY task_id"
                )
            ],
        }


def app_factory() -> FastAPI:
    home = paths.atlas_home().resolve()
    if home.name != "home" or home.parent.parent != Path(__file__).resolve().parents[3] / ".verify":
        raise ValueError("This fixture requires a driver-owned .verify/<run>/home profile.")
    broker = Broker()
    transport = CountingTransport()
    handlers = Handlers()
    save_cloud_computer(BLACK_HOLE, KEY)
    computer = CloudComputer(
        BLACK_HOLE, KEY, transport=transport, waker=MachineBroker(broker.socket)
    )
    app = create_app(
        openai=scripted_model().client(),
        cloud_computer=computer,
        learn_your_voice=False,
        run_briefs=False,
        own_work={"page_changes"},
    )

    woke: dict[str, float] = {}

    @app.post("/verification/scenario")
    async def scenario(request: Request) -> JSONResponse:
        if request.headers.get("authorization") != "Bearer dev":
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        named = str((await request.json()).get("scenario", "")).split()
        if not named or named[0] != "wake":
            return JSONResponse({"error": "the only control is wake [seconds]"}, status_code=400)
        transport.answer_after = float(named[1]) if len(named) > 1 else 0.3
        woke.update(at=round(time.time(), 3), answer_after=transport.answer_after)
        broker.woke.set()
        return JSONResponse(woke)

    @app.get("/verification/evidence")
    async def evidence(request: Request) -> JSONResponse:
        if request.headers.get("authorization") != "Bearer dev":
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        contacts = list(transport.contacts)
        with broker.lock:
            asks = dict(broker.asks)
        return JSONResponse(
            {
                "cloud_computer": BLACK_HOLE,
                "woke": woke,
                "most_in_flight": transport.most_in_flight,
                "machine_contacts": len(contacts),
                "machine_contacts_by_path": dict(Counter(each["path"] for each in contacts)),
                "machine_seconds": round(sum(each.get("seconds", 0) for each in contacts), 3),
                "contacts": contacts,
                "broker_asks": asks,
                "engine_calls": list(handlers.calls),
                "engine_calls_missing": handlers.missing,
                **profile_reads(),
            }
        )

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    uvicorn.run(app_factory(), host="127.0.0.1", port=args.port, access_log=False)
