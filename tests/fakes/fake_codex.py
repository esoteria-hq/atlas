"""Scripted fake of the user's own `codex app-server`, standing in for the program a chat on their
ChatGPT subscription starts (`atlas.harness.codex_app_server.use_server`).

Each Codex the runner starts plays the next scripted turn as the real one does (seen with Codex
0.172.0): `initialize` answered with its user agent, `account/read` with the
sign-in, `thread/start` with the thread and its model, and on `turn/start` each step's words as a
completed agent message, then each call to one of Atlas's tools as an `item/tool/call` request
it waits on before it goes on, and `turn/completed` last. A Codex the runner interrupts or ends
mid-turn plays no more of it.

    fake.turn(
        Step("Looking.", Call("SearchRolodex", {"words": "Dana"})),
        Step(Call("SendToUser", {"content": "Dana is at Acme.", "end_turn": True})),
    )

`Ask` has Codex ask Atlas something of its own (an approval to run a command); `Own` starts a tool
of Codex's own without asking. A turn can be routed to the run it is for (`when`). A thread offered
no tools is a call beside a run (a title, a review): `fake.answer` scripts its words, None failing
it, and `fake.fallback` answers every call it matches. `fake.started` records each Codex: how it
was started, what Atlas asked of it and what it answered; `fake.runs` and `fake.calls` are those
that started a thread with tools and with none.

At the plan's usage limit (`fake.at_its_limit(resets_at)`, until `fake.plan_resets()`) a turn
plays nothing and takes no answer: Codex sends the account's rate limits (`account/rateLimits/
updated`, its window used up and when it resets), an `error` it won't retry and the turn failed
with `usageLimitExceeded` (the app-server's schema, Codex 0.172.0).

A Codex started with its picture tool on (no `--disable image_generation`) plays `fake.picture`'s
next picture, as the real one does (seen with Codex 0.172.0 and 0.179.0): an `imageGeneration` item,
its bytes in base64, the pictures it read named in `inputImages`, and a copy saved in Codex's own
folder. On ChatGPT Free it has no such tool."""

import asyncio
import base64
import itertools
import json
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from atlas import paths
from atlas.harness.auto_review import INSTRUCTIONS as AUTO_REVIEW
from tests.fakes.holds import Hold

MODEL = "gpt-6.2-sol"
VERSION = "0.172.0"
# What OpenAI says of a sign-in it no longer takes.
SIGNED_OUT = "Your access token could not be refreshed. Please log out and sign in again."
# What Codex says at the plan's usage limit.
AT_ITS_LIMIT = (
    "You've hit your usage limit. Upgrade to Pro (https://chatgpt.com/explore/pro) or try again at"
    " 6:00 PM."
)
_ids = itertools.count(1)

type Json = dict[str, Any]


@dataclass(frozen=True)
class Call:
    """A call to one of the tools the runner offered, by Atlas's name, and its arguments."""

    tool: str
    arguments: Json = field(default_factory=dict[str, Any])
    id: str | None = None
    namespace: str | None = None


@dataclass(frozen=True)
class Ask:
    """Codex asks Atlas for something of its own (`item/commandExecution/requestApproval`)."""

    method: str
    params: Json = field(default_factory=dict[str, Any])


@dataclass(frozen=True)
class Own:
    """A tool of Codex's own starts without asking (`commandExecution`, `mcpToolCall`)."""

    kind: str
    extra: Json = field(default_factory=dict[str, Any])


@dataclass(frozen=True)
class Step:
    """One model call of the turn: its words and what it does, in order; a Hold keeps Codex
    thinking there until the test releases it."""

    parts: tuple[str | Call | Ask | Own | Hold, ...]

    def __init__(self, *parts: str | Call | Ask | Own | Hold) -> None:
        object.__setattr__(self, "parts", parts)


@dataclass(frozen=True)
class Picture:
    """What Codex's picture tool makes of the next request: `content`, or a failure when None, with
    the `failure` it names; then Codex's words, `said`. `read`: the files it says it read, when not
    the reference pictures it was given."""

    content: bytes | None
    said: str = ""
    failure: Json | None = None
    read: tuple[str, ...] | None = None


@dataclass
class Started:
    """One Codex the runner started."""

    argv: list[str]
    env: dict[str, str]
    cwd: Path
    # The model entry it was told to read, as it read it at the start.
    models: Json | None = None
    initialize: Json | None = None
    thread: Json | None = None
    thread_id: str | None = None
    # The turn's first message, as Codex read it, and the schema its answer was held to.
    prompt: str = ""
    prompts: list[str] = field(default_factory=list[str])
    inputs: list[Json] = field(default_factory=list[Json])
    output_schema: Json | None = None
    # What Atlas answered each call, by call id, and each request of Codex's own, by method.
    answers: dict[str, Json] = field(default_factory=dict[str, Json])
    asked: dict[str, Json] = field(default_factory=dict[str, Json])
    interrupted: bool = False
    closed: bool = False
    played: int = 0

    @property
    def instructions(self) -> str:
        return str((self.thread or {}).get("baseInstructions") or "")

    @property
    def switched_off(self) -> set[str]:
        return {self.argv[at + 1] for at, word in enumerate(self.argv) if word == "--disable"}

    @property
    def can_make_pictures(self) -> bool:
        return "image_generation" not in self.switched_off

    @property
    def tools(self) -> list[str]:
        offered: list[Json] = (self.thread or {}).get("dynamicTools") or []
        return [str(tool["name"]) for tool in offered]


type Matcher = Callable[[Started], bool]


def reviewing(call: Started) -> bool:
    """Auto Review checking an action: the only call sent its instructions."""
    return call.instructions == AUTO_REVIEW


def codex_program(folder: Path) -> Path:
    """A `codex` program in `folder`, as the user's own Codex install leaves one."""
    folder.mkdir(parents=True, exist_ok=True)
    program = folder / "codex"
    program.write_text("#!/bin/sh\n", encoding="utf-8")
    program.chmod(0o755)
    return program


@dataclass
class FakeCodex:
    turns: list[tuple[Matcher | None, tuple[Step, ...]]] = field(
        default_factory=list[tuple[Matcher | None, tuple[Step, ...]]]
    )
    answers: deque[tuple[Matcher | None, str | None]] = field(
        default_factory=deque[tuple[Matcher | None, str | None]]
    )
    fallbacks: list[tuple[Matcher, str]] = field(default_factory=list[tuple[Matcher, str]])
    started: list[Started] = field(default_factory=list[Started])
    threads: list[Started] = field(default_factory=list[Started])
    servers: list["_Server"] = field(default_factory=list["_Server"])
    # Who it is signed in as: a ChatGPT plan, an API key ("apiKey") or nobody (None).
    account: str | None = "chatgpt"
    plan: str = "pro"
    email: str | None = None
    # Who it is signed in as when started on Atlas's own sign-in folder (its CODEX_HOME): an email
    # and a ChatGPT plan, an API key ("apiKey") or nobody (None).
    for_atlas: tuple[str, str] | Literal["apiKey"] | None = None
    # Signed out once started: every turn ends `unauthorized`, as when OpenAI no longer takes the
    # sign-in Codex read at its start.
    signed_out_mid_turn: bool = False
    version: str = VERSION
    # While the plan is at its usage limit: when it resets (Unix seconds), and the turns it
    # holds back (None: every one).
    limit: tuple[float, Matcher | None] | None = None
    # User extensions present in Codex's effective config (`config/read`): MCP servers, plugins,
    # and apps from `~/.codex/config.toml` or managed layers.
    config_mcp_servers: Json = field(default_factory=dict[str, Any])
    config_plugins: Json = field(default_factory=dict[str, Any])
    config_apps: Json = field(default_factory=dict[str, Any])
    models_list: list[Json] = field(default_factory=list[Json])
    # What `account/rateLimits/read` says of the plan; None: Codex can't say.
    rate_limits: Json | None = None
    pictures: deque[Picture | Own | Hold] = field(default_factory=deque[Picture | Own | Hold])

    def picture(
        self,
        content: bytes | None,
        *,
        said: str = "",
        failure: Json | None = None,
        read: tuple[str, ...] | None = None,
    ) -> None:
        """Script what Codex's own picture tool makes of the next request (`Picture`)."""
        self.pictures.append(Picture(content, said, failure, read))

    @property
    def picture_makers(self) -> list[Started]:
        """Each thread started on a Codex with its picture tool on."""
        return [started for started in self.threads if started.can_make_pictures]

    def at_its_limit(self, resets_at: float, *, when: Matcher | None = None) -> None:
        """Put the plan at its usage limit until `plan_resets`, for the turns `when` matches
        (every one when None); Codex says it resets at `resets_at`."""
        self.limit = (resets_at, when)

    def plan_resets(self) -> None:
        self.limit = None

    def limited(self, started: Started) -> float | None:
        """When the limit holding `started` back resets; None when it isn't held back."""
        if self.limit is None:
            return None
        resets_at, when = self.limit
        return resets_at if when is None or when(started) else None

    def turn(self, *steps: Step, when: Matcher | None = None) -> None:
        """Script a run's turn: the next run's, or the first one `when` matches."""
        self.turns.append((when, steps))

    def answer(self, words: str | None, *, when: Matcher | None = None) -> None:
        """Script the answer of the next call beside a run, or of the first one `when` matches;
        None fails it, as a turn Codex couldn't finish."""
        self.answers.append((when, words))

    def fallback(self, words: str, *, when: Matcher) -> None:
        """Answer every call beside a run `when` matches that no scripted answer took."""
        self.fallbacks.append((when, words))

    @property
    def runs(self) -> list[Started]:
        return [started for started in self.threads if started.tools]

    @property
    def calls(self) -> list[Started]:
        return [started for started in self.threads if not started.tools]

    def taken(self, started: Started) -> tuple[Step, ...]:
        """The turn `started`, sent its first message, plays."""
        routed = [i for i, (when, _) in enumerate(self.turns) if when and when(started)]
        unrouted = [i for i, (when, _) in enumerate(self.turns) if when is None]
        chosen = (routed or unrouted)[:1]
        assert chosen, f"a Codex turn started with no turn scripted for it: {started.prompt}"
        return self.turns.pop(chosen[0])[1]

    def answered(self, call: Started) -> str | None:
        """The words that answer `call`, None when it fails: scripted to, or nothing answers it."""
        for index, (when, words) in enumerate(self.answers):
            if when is None or when(call):
                del self.answers[index]
                return words
        return next((words for when, words in self.fallbacks if when(call)), None)

    async def start(self, argv: list[str], env: dict[str, str], cwd: Path) -> "_Server":
        started = _started(argv, env, cwd)
        self.started.append(started)
        server = _Server(self, started)
        self.servers.append(server)
        return server


class _Server:
    def __init__(self, fake: FakeCodex, started: Started) -> None:
        self._fake = fake
        self._started = started
        self._current = started
        self._thread_records: list[Started] = [started]
        self._out: asyncio.Queue[Json | None] = asyncio.Queue()
        self._waiting: dict[object, tuple[asyncio.Future[Json], str | None]] = {}
        self._play: asyncio.Task[None] | None = None
        self._thread_ids = itertools.count(1)
        self._thread_id = "thread-1"
        self._turn_ids = itertools.count(1)
        self._turn_id = "turn-1"
        self._turn_active = False
        self._turn_interrupted = False

    async def send(self, message: Json) -> None:
        assert not self._started.closed, "nothing is sent to a Codex that has ended"
        if "method" not in message:
            waiting = self._waiting.pop(message.get("id"), None)
            assert waiting is not None, f"an answer to nothing Codex asked: {message}"
            answered, call_id = waiting
            if call_id is not None:
                self._current.answers[call_id] = message.get("result") or message
            answered.set_result(message)
            return
        method, asked = message["method"], message.get("id")
        params: Json = message.get("params") or {}
        match method:
            case "initialize":
                self._started.initialize = params
                self._reply(asked, {"userAgent": f"atlas/{self._fake.version} (Linux; x86_64)"})
            case "initialized":
                pass
            case "account/read":
                self._reply(asked, {"account": self._account(), "requiresOpenaiAuth": True})
            case "model/list":
                self._reply(asked, {"data": list(self._fake.models_list)})
            case "account/rateLimits/read" if self._fake.rate_limits is None:
                self._refuse(asked, "codex account authentication required to read rate limits")
            case "account/rateLimits/read":
                self._reply(asked, {"rateLimits": self._fake.rate_limits})
            case "config/read":
                self._reply(
                    asked,
                    {
                        "config": {
                            "mcp_servers": dict(self._fake.config_mcp_servers),
                            "plugins": dict(self._fake.config_plugins),
                            "apps": dict(self._fake.config_apps),
                        }
                    },
                )
            case "thread/start":
                self._thread_id = f"thread-{next(self._thread_ids)}"
                if self._started.thread is None:
                    record = self._started
                else:
                    record = Started(
                        self._started.argv,
                        self._started.env,
                        self._started.cwd,
                        models=self._started.models,
                        initialize=self._started.initialize,
                    )
                    self._thread_records.append(record)
                record.thread = params
                record.thread_id = self._thread_id
                self._current = record
                self._fake.threads.append(record)
                self._reply(asked, {"thread": {"id": self._thread_id}, "model": MODEL})
            case "turn/start":
                self._turn_id = f"turn-{next(self._turn_ids)}"
                self._turn_interrupted = False
                self._turn_active = True
                self._current.prompt = params["input"][0]["text"]
                self._current.prompts.append(self._current.prompt)
                self._current.inputs = list(params["input"])
                self._current.output_schema = params.get("outputSchema")
                self._reply(asked, {"turn": {"id": self._turn_id, "status": "inProgress"}})
                if self._fake.signed_out_mid_turn:
                    self._failed({"message": SIGNED_OUT, "codexErrorInfo": "unauthorized"})
                elif (resets_at := self._fake.limited(self._current)) is not None:
                    self._at_its_limit(resets_at)
                elif self._current.tools:
                    steps = self._fake.taken(self._current)
                    self._play = asyncio.get_running_loop().create_task(
                        self._turn(steps, self._thread_id, self._turn_id)
                    )
                elif self._current.can_make_pictures and self._fake.plan != "free":
                    self._play = asyncio.get_running_loop().create_task(self._picture())
                else:
                    self._answer(self._fake.answered(self._current))
            case "turn/interrupt":
                self._current.interrupted = True
                self._turn_interrupted = True
                if self._play is not None and not self._play.done():
                    self._play.cancel()
                if self._turn_active:
                    self._turn_active = False
                    turn: Json = {
                        "id": self._turn_id,
                        "status": "interrupted",
                        "error": None,
                        "items": [],
                    }
                    self._tell("turn/completed", {"threadId": self._thread_id, "turn": turn})
                self._reply(asked, {})
            case _:
                raise AssertionError(f"the fake Codex wasn't scripted for {method}")

    async def receive(self) -> Json | None:
        return await self._out.get()

    async def close(self) -> None:
        for record in self._thread_records:
            record.closed = True
        if self._play is not None:
            self._play.cancel()
        for waiting, _ in self._waiting.values():
            waiting.cancel()

    def _account(self) -> Json | None:
        if self._started.env.get("CODEX_HOME") == str(paths.plan_sign_in_dir("chatgpt")):
            match self._fake.for_atlas:
                case None:
                    return None
                case "apiKey":
                    return {"type": "apiKey"}
                case (email, plan):
                    return {"type": "chatgpt", "planType": plan, "email": email}
        match self._fake.account:
            case None:
                return None
            case "chatgpt":
                return {"type": "chatgpt", "planType": self._fake.plan, "email": self._fake.email}
            case other:
                return {"type": other}

    def _reply(self, asked: object, result: Json) -> None:
        self._out.put_nowait({"jsonrpc": "2.0", "id": asked, "result": result})

    def _refuse(self, asked: object, why: str) -> None:
        self._out.put_nowait({"jsonrpc": "2.0", "id": asked, "error": {"code": -1, "message": why}})

    def _tell(self, method: str, params: Json) -> None:
        self._out.put_nowait({"jsonrpc": "2.0", "method": method, "params": params})

    async def _ask(self, method: str, params: Json, *, call_id: str | None = None) -> Json:
        asked = f"codex-{next(_ids)}"
        answer = asyncio.get_running_loop().create_future()
        self._waiting[asked] = (answer, call_id)
        self._out.put_nowait({"jsonrpc": "2.0", "id": asked, "method": method, "params": params})
        return await answer

    def _at_its_limit(self, resets_at: float) -> None:
        window = {"usedPercent": 100, "windowDurationMins": 300, "resetsAt": int(resets_at)}
        limits = {"primary": window, "secondary": None, "planType": self._fake.plan}
        self._tell("account/rateLimits/updated", {"rateLimits": limits})
        self._failed({"message": AT_ITS_LIMIT, "codexErrorInfo": "usageLimitExceeded"})

    def _failed(self, error: Json) -> None:
        ids = {"threadId": self._thread_id, "turnId": self._turn_id}
        self._tell("error", {**ids, "error": error, "willRetry": False})
        self._turn_active = False
        turn: Json = {"id": self._turn_id, "status": "failed", "error": error, "items": []}
        self._tell("turn/completed", {"threadId": self._thread_id, "turn": turn})

    def _answer(self, words: str | None) -> None:
        ids = {"threadId": self._thread_id, "turnId": self._turn_id}
        turn: Json = {"id": self._turn_id, "status": "completed", "error": None, "items": []}
        if words is None:
            turn = {**turn, "status": "failed", "error": {"message": "stream disconnected"}}
        else:
            item = {"type": "agentMessage", "id": f"msg_{next(_ids)}", "text": words}
            self._tell("item/completed", {**ids, "item": item})
            usage = {"inputTokens": 400, "cachedInputTokens": 0, "outputTokens": 12}
            self._tell("thread/tokenUsage/updated", {**ids, "tokenUsage": {"last": usage}})
        self._turn_active = False
        self._tell("turn/completed", {"threadId": self._thread_id, "turn": turn})

    async def _picture(self) -> None:
        ids = {"threadId": self._thread_id, "turnId": self._turn_id}
        made = self._fake.pictures.popleft()
        while isinstance(made, Hold):
            await made.reach()
            made = self._fake.pictures.popleft()
        if isinstance(made, Own):
            self._tell("item/started", {**ids, "item": {"type": made.kind, "id": "own-1"}})
            return
        item: Json = {"type": "imageGeneration", "id": "call-1", "failure": made.failure}
        self._tell("item/started", {**ids, "item": {**item, "status": "in_progress", "result": ""}})
        if made.content is None:
            self._tell(
                "item/completed", {**ids, "item": {**item, "status": "failed", "result": ""}}
            )
            self._answer(made.said)
            return
        folder = Path(self._started.env["CODEX_HOME"]) / "generated_images" / self._thread_id
        folder.mkdir(parents=True)
        (folder / "call-1.png").write_bytes(made.content)
        given: list[str] = json.loads(self._current.prompt).get("reference_pictures", [])
        read = given if made.read is None else list(made.read)
        done: Json = {
            **item,
            "status": "completed",
            "result": base64.b64encode(made.content).decode(),
            "savedPath": str(folder / "call-1.png"),
            **({"inputImages": [{"path": path, "sha256": "0"} for path in read]} if read else {}),
        }
        self._tell("item/completed", {**ids, "item": done})
        self._answer("Done.")

    async def _turn(self, steps: tuple[Step, ...], thread_id: str, turn_id: str) -> None:
        ids = {"threadId": thread_id, "turnId": turn_id}
        for step in steps:
            if self._turn_interrupted:
                return
            pending_calls: list[Call] = []
            for part in step.parts:
                if isinstance(part, Call):
                    pending_calls.append(part)
                    continue
                if pending_calls:
                    await self._flush_calls(pending_calls, ids)
                    pending_calls.clear()
                match part:
                    case Hold():
                        await part.reach()
                    case str():
                        item = {"type": "agentMessage", "id": f"msg_{next(_ids)}", "text": part}
                        self._tell("item/completed", {**ids, "item": item})
                    case Ask():
                        self._current.asked[part.method] = await self._ask(part.method, part.params)
                    case Own():
                        item = {"type": part.kind, "id": f"item_{next(_ids)}", **part.extra}
                        self._tell("item/started", {**ids, "item": item})
            if pending_calls:
                await self._flush_calls(pending_calls, ids)
            usage = {"inputTokens": 1200, "cachedInputTokens": 300, "outputTokens": 40}
            self._tell("thread/tokenUsage/updated", {**ids, "tokenUsage": {"last": usage}})
            self._current.played += 1
        if self._turn_interrupted or not self._turn_active:
            return
        self._turn_active = False
        turn: Json = {"id": turn_id, "status": "completed", "error": None, "items": []}
        self._tell("turn/completed", {"threadId": thread_id, "turn": turn})

    async def _flush_calls(self, calls: list[Call], ids: Json) -> None:
        if len(calls) == 1:
            await self._call(calls[0], ids)
            return
        awaiting: list[tuple[str, asyncio.Future[Json]]] = []
        for call in calls:
            call_id = call.id or f"call_{next(_ids)}"
            item = {"type": "dynamicToolCall", "id": call_id, "tool": call.tool}
            self._tell("item/started", {**ids, "item": item})
            asked = f"codex-{next(_ids)}"
            answer: asyncio.Future[Json] = asyncio.get_running_loop().create_future()
            self._waiting[asked] = (answer, call_id)
            params = {
                **ids,
                "callId": call_id,
                "tool": call.tool,
                "arguments": call.arguments,
                "namespace": call.namespace,
            }
            self._out.put_nowait(
                {"jsonrpc": "2.0", "id": asked, "method": "item/tool/call", "params": params}
            )
            awaiting.append((call_id, answer))
        self._tell("turn/moderationMetadata", {**ids})
        results = await asyncio.gather(*(future for _, future in awaiting))
        for (call_id, _), reply in zip(awaiting, results, strict=True):
            self._current.answers[call_id] = reply.get("result") or reply

    async def _call(self, call: Call, ids: Json) -> None:
        call_id = call.id or f"call_{next(_ids)}"
        item = {"type": "dynamicToolCall", "id": call_id, "tool": call.tool}
        self._tell("item/started", {**ids, "item": item})
        params = {**ids, "callId": call_id, "tool": call.tool, "arguments": call.arguments}
        answer = await self._ask(
            "item/tool/call", {**params, "namespace": call.namespace}, call_id=call_id
        )
        self._current.answers[call_id] = answer.get("result") or answer


def _started(argv: list[str], env: dict[str, str], cwd: Path) -> Started:
    assert cwd.is_dir() and not any(cwd.iterdir()), "Codex works in an empty folder"
    started = Started(argv, env, cwd)
    models = _setting(argv, "model_catalog_json")
    if models is not None:
        started.models = json.loads(Path(json.loads(models)).read_text(encoding="utf-8"))
    return started


def _setting(argv: list[str], name: str) -> str | None:
    pairs = [argv[at + 1] for at, word in enumerate(argv[:-1]) if word == "-c"]
    return next((pair.split("=", 1)[1] for pair in pairs if pair.startswith(f"{name}=")), None)
