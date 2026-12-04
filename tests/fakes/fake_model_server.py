"""Scripted fake of a model server the user runs (Ollama by default), served to the real clients
in-process as one httpx2 transport (`own_model.use_http`), at the addresses real Ollama answers:
`/v1/models` and `/v1/responses` (under `prefix`: "" for a server whose API is at its root), and
Ollama's `/api/version`, `/api/show` and `/api/ps`. A small call (the server's
check) is answered here, as Ollama answers it: a tool call from a model that takes tools, a
400 for tools from one that doesn't, words without them. A run's streamed call goes to `openai`
(a `FakeOpenAI`), as the user's own server would answer it.

    server = FakeModelServer({"qwen3:4b": Served(window=131_072)})
    server.unreachable = True                    # nothing listens at the address
    server.key = "vllm-token"                    # it answers 401 to any other
    server.responses = False                     # an older server: no Responses API
    server.asked                                 # every address asked, in order
"""

import json
from dataclasses import dataclass, field
from typing import Any

import httpx2

from tests.fakes.fake_openai import FakeOpenAI


@dataclass(frozen=True)
class Served:
    """One model the server has: the window it was trained for and the one the server runs it
    with once loaded, and what it can do as Ollama names it."""

    window: int = 131_072
    trained: int = 262_144
    capabilities: tuple[str, ...] = ("completion", "tools", "thinking")


@dataclass
class FakeModelServer(httpx2.AsyncBaseTransport):
    models: dict[str, Served] = field(default_factory=dict[str, Served])
    host: str = "127.0.0.1:11434"
    openai: FakeOpenAI | None = None
    ollama: bool = True
    # Where its OpenAI-style API is: under /v1, as Ollama, LM Studio, llama.cpp and vLLM serve it.
    prefix: str = "/v1"
    responses: bool = True
    # False: something else answers at the address (a web page), every path a 404.
    lists_models: bool = True
    key: str | None = None
    unreachable: bool = False
    # vLLM names each model's window in its list as `max_model_len`.
    window_in_list: bool = False
    asked: list[str] = field(default_factory=list[str])
    loaded: set[str] = field(default_factory=set[str])
    # Each call to `/v1/responses` that came here: (headers, body).
    calls: list[tuple[httpx2.Headers, dict[str, Any]]] = field(
        default_factory=list[tuple[httpx2.Headers, dict[str, Any]]]
    )

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        self.asked.append(f"{request.method} {request.url}")
        if self.unreachable or f"{request.url.host}:{request.url.port}" != self.host:
            raise httpx2.ConnectError("scripted: nothing listens there", request=request)
        path = request.url.path
        if not self.lists_models:
            return httpx2.Response(404, text="<html>Not here</html>")
        keyed = request.headers.get("authorization") == f"Bearer {self.key}"
        if self.key is not None and not path.startswith("/api/") and not keyed:
            return httpx2.Response(401, json={"error": {"message": "invalid api key"}})
        match request.method, path:
            case "GET", listing if listing == f"{self.prefix}/models":
                return httpx2.Response(200, json={"object": "list", "data": self._listed()})
            case "GET", "/api/version" if self.ollama:
                return httpx2.Response(200, json={"version": "0.40.19"})
            case "POST", "/api/show" if self.ollama:
                return self._show(json.loads(request.content)["model"])
            case "GET", "/api/ps" if self.ollama:
                return httpx2.Response(200, json={"models": self._running()})
            case "POST", called if called == f"{self.prefix}/responses" and self.responses:
                return await self._respond(request)
            case _:
                return httpx2.Response(404, text="404 page not found")

    def _listed(self) -> list[dict[str, Any]]:
        listed: list[dict[str, Any]] = []
        for name, served in self.models.items():
            entry: dict[str, Any] = {"id": name, "object": "model", "owned_by": "library"}
            if self.window_in_list:
                entry["max_model_len"] = served.window
            listed.append(entry)
        return listed

    def _show(self, name: str) -> httpx2.Response:
        served = self.models.get(name) or self.models.get(f"{name}:latest")
        if served is None:
            return httpx2.Response(404, json={"error": f"model '{name}' not found"})
        return httpx2.Response(
            200,
            json={
                "capabilities": list(served.capabilities),
                "model_info": {
                    "general.architecture": "qwen3",
                    "qwen3.context_length": served.trained,
                },
                "details": {"family": "qwen3", "parameter_size": "4.0B"},
            },
        )

    def _running(self) -> list[dict[str, Any]]:
        return [
            {"name": served, "model": served, "context_length": self.models[served].window}
            for name in sorted(self.loaded)
            for served in [name if name in self.models else f"{name}:latest"]
        ]

    async def _respond(self, request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        self.calls.append((request.headers, body))
        if body.get("stream"):
            assert self.openai is not None, "a run's call came with no FakeOpenAI to answer it"
            return await self.openai.handle_async_request(request)
        name = body["model"]
        served = self.models.get(name) or self.models.get(f"{name}:latest")
        if served is None:
            return httpx2.Response(404, json={"error": {"message": f"model '{name}' not found"}})
        self.loaded.add(name)
        if body.get("tools") and "tools" not in served.capabilities:
            words = f"registry.ollama.ai/library/{name} does not support tools"
            return httpx2.Response(400, json={"error": {"message": words}})
        output: list[dict[str, Any]]
        if body.get("tools"):
            tool = body["tools"][0]["name"]
            output = [
                {
                    "id": "fc_1",
                    "type": "function_call",
                    "status": "completed",
                    "call_id": "call_1",
                    "name": tool,
                    "arguments": json.dumps({"word": "ready"}),
                }
            ]
        else:
            content: list[dict[str, Any]] = [
                {"type": "output_text", "text": "ready", "annotations": []}
            ]
            output = [{"id": "msg_1", "type": "message", "role": "assistant", "content": content}]
        return httpx2.Response(
            200,
            json={
                "id": "resp_1",
                "object": "response",
                "status": "completed",
                "model": name,
                "output": output,
            },
        )
