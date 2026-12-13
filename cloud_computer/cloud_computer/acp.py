"""Generic Agent Client Protocol (ACP) coding harness driver (`own_agents.Program`) over JSON-RPC
2.0 stdio, supporting any open-source ACP-compliant coding agent (Goose, Cline, Kimi CLI, OpenCode
ACP, Pi ACP, or custom user-configured binaries) inside Atlas's isolated coding-job sandbox."""

import base64
import json
import shlex
from typing import Any, ClassVar, cast

from cloud_computer.contracts_coding import ModelRelay
from cloud_computer.own_agents import NOT_INSTALLED, Line, Outcome, Shown, Trouble, inbox_reader

_INIT = "init-1"
_SESSION = "sess-1"
_MODEL = "model-1"
_TURN_PREFIX = "turn-"

_SECRETS = (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "OPENROUTER_API_KEY",
    "DEEPSEEK_API_KEY",
    "GROQ_API_KEY",
    "MISTRAL_API_KEY",
    "XAI_API_KEY",
    "OPENAI_BASE_URL",
    "ANTHROPIC_BASE_URL",
)
_AUTH_HINTS = (
    "invalid api key",
    "incorrect api key",
    "authentication_error",
    "unauthorized",
    "401",
    "bad api key",
)
_NO_KEY_HINTS = (
    "auth required",
    "authentication required",
    "not authenticated",
    "not logged in",
    "no api key",
    "missing api key",
)


def _initialize_request() -> Line:
    return {
        "jsonrpc": "2.0",
        "id": _INIT,
        "method": "initialize",
        "params": {
            "protocolVersion": 1,
            "clientCapabilities": {
                "fs": {"readTextFile": False, "writeTextFile": False},
                "terminal": False,
            },
            "clientInfo": {"name": "atlas", "version": "1.0.0"},
        },
    }


class Acp:
    """Any user-configured open-source ACP harness over JSON-RPC 2.0 stdio."""

    agent: ClassVar[str] = "acp"
    name: ClassVar[str] = "ACP harness"
    key: ClassVar[str] = ""
    needs_key: ClassVar[bool] = False
    brief_in_first_prompt: ClassVar[bool] = True
    secrets: ClassVar[tuple[str, ...]] = _SECRETS

    def new_session(self) -> str | None:
        return None

    def command(
        self,
        *,
        directory: str,
        inbox: str,
        output: str,
        log: str,
        session: str | None,
        resume: bool,
        brief: str,
        model: str | None = None,
        harness: dict[str, Any] | None = None,
        relay: ModelRelay | None = None,
    ) -> str:
        del session, resume, brief, model, relay
        assert harness is not None, "ACP coding jobs require a harness specification"
        cmd = str(harness["command"])
        raw_args = harness.get("args")
        args = (
            [str(each) for each in cast(list[Any], raw_args)] if isinstance(raw_args, list) else []
        )
        marker = shlex.quote(json.dumps(NOT_INSTALLED))
        quoted_cmd = shlex.quote(cmd)
        check = (
            f"[ -x {quoted_cmd} ]" if "/" in cmd else f"command -v -- {quoted_cmd} >/dev/null 2>&1"
        )
        init_line = shlex.quote(json.dumps(_initialize_request(), separators=(",", ":")))
        argv = " ".join([quoted_cmd, *(shlex.quote(arg) for arg in args)])
        return (
            f"cd {shlex.quote(directory)}"
            f' && {check} || {{ echo {marker} >>"{output}"; exit 3; }}'
            f" && exec {argv} < <(printf '%s\\n' {init_line}; {inbox_reader(inbox)})"
            f' >>"{output}" 2>>"{log}"'
        )

    def opening(
        self,
        said: list[Line],
        *,
        directory: str,
        session: str | None,
        resume: bool,
        brief: str,
        model: str | None,
    ) -> list[Line] | None:
        del brief, model
        init_reply = _answer(said, _INIT)
        if init_reply is None:
            return None
        if "error" in init_reply:
            return []
        result = init_reply.get("result")
        caps = (
            cast(dict[str, Any], result).get("agentCapabilities")
            if isinstance(result, dict)
            else None
        )
        can_load = isinstance(caps, dict) and bool(cast(dict[str, Any], caps).get("loadSession"))
        if resume and session and can_load:
            return [
                {
                    "jsonrpc": "2.0",
                    "id": _SESSION,
                    "method": "session/load",
                    "params": {"sessionId": session, "cwd": directory, "mcpServers": []},
                }
            ]
        return [
            {
                "jsonrpc": "2.0",
                "id": _SESSION,
                "method": "session/new",
                "params": {"cwd": directory, "mcpServers": []},
            }
        ]

    def tell(
        self,
        said: list[Line],
        number: int,
        text: str,
        shown: list[Shown],
        model: str | None = None,
    ) -> list[Line] | None:
        session_id = _session_id(said)
        if session_id is None:
            return None
        blocks: list[dict[str, Any]] = [{"type": "text", "text": text}]
        for each in shown:
            blocks.append(
                {
                    "type": "image",
                    "data": base64.b64encode(each.data).decode("ascii"),
                    "mimeType": each.media_type,
                }
            )
        prompt: Line = {
            "jsonrpc": "2.0",
            "id": f"{_TURN_PREFIX}{number}",
            "method": "session/prompt",
            "params": {"sessionId": session_id, "prompt": blocks},
        }
        if number == 1 and model:
            return [
                {
                    "jsonrpc": "2.0",
                    "id": _MODEL,
                    "method": "session/set_model",
                    "params": {"sessionId": session_id, "modelId": model},
                },
                prompt,
            ]
        return [prompt]

    def interrupt(self, said: list[Line], number: int) -> list[Line]:
        del number
        session_id = _session_id(said)
        if session_id is None:
            return []
        return [
            {
                "jsonrpc": "2.0",
                "method": "session/cancel",
                "params": {"sessionId": session_id},
            }
        ]

    def answers(self, said: list[Line], answered: set[str]) -> list[tuple[str, Line]]:
        replies: list[tuple[str, Line]] = []
        for event in said:
            if "id" not in event or "method" not in event:
                continue
            req_id = event["id"]
            key = json.dumps(req_id, sort_keys=True)
            if key in answered:
                continue
            method = str(event.get("method") or "")
            if method == "session/request_permission":
                outcome = _permission_outcome(event.get("params"))
                replies.append(
                    (key, {"jsonrpc": "2.0", "id": req_id, "result": {"outcome": outcome}})
                )
            else:
                replies.append(
                    (
                        key,
                        {
                            "jsonrpc": "2.0",
                            "id": req_id,
                            "error": {
                                "code": -32601,
                                "message": "Atlas coding jobs run headless inside a sandbox.",
                            },
                        },
                    )
                )
        return replies

    def idle(self, said: list[Line], told: int) -> bool:
        init_reply = _answer(said, _INIT)
        if init_reply is not None and "error" in init_reply:
            return True
        sess_reply = _answer(said, _SESSION)
        if sess_reply is None:
            return False
        if "error" in sess_reply:
            return True
        if told == 0:
            return True
        return _answer(said, f"{_TURN_PREFIX}{told}") is not None

    def session(self, said: list[Line]) -> str | None:
        return _session_id(said)

    def outcome(self, said: list[Line], *, stopped: bool) -> Outcome:
        if any(
            event.get("type") == "atlas" and event.get("subtype") == "not_installed"
            for event in said
        ):
            return Outcome(
                "failed",
                "The configured ACP coding harness isn't installed on the cloud computer.",
                trouble="not_installed",
            )
        for req_id in (_INIT, _SESSION):
            reply = _answer(said, req_id)
            if reply is not None and "error" in reply:
                code, message = _rpc_error(reply["error"])
                return Outcome("failed", message, trouble=_trouble_of(code, message))
        last_turn = _last_turn_reply(said)
        if last_turn is not None:
            if "error" in last_turn:
                code, message = _rpc_error(last_turn["error"])
                return Outcome("failed", message, trouble=_trouble_of(code, message))
            result = last_turn.get("result")
            stop_reason = (
                str(cast(dict[str, Any], result).get("stopReason") or "")
                if isinstance(result, dict)
                else ""
            )
            if stop_reason == "cancelled" or stopped:
                return Outcome("stopped", session=_session_id(said))
            return Outcome("done", session=_session_id(said))
        if stopped:
            return Outcome("stopped", session=_session_id(said))
        return Outcome("failed", "The ACP coding harness ended before finishing its turn.")

    def refused(self, said: list[Line]) -> Trouble | None:
        for event in said:
            if "error" not in event or "method" in event:
                continue
            req_id = str(event.get("id") or "")
            if req_id in (_INIT, _SESSION) or req_id.startswith(_TURN_PREFIX):
                code, message = _rpc_error(event["error"])
                if (trouble := _trouble_of(code, message)) is not None:
                    return trouble
        return None

    def messages(self, said: list[Line]) -> list[dict[str, Any]]:
        collected: list[dict[str, Any]] = []
        text_buf: list[str] = []
        thought_buf: list[str] = []
        tools: list[dict[str, Any]] = []
        tool_by_id: dict[str, dict[str, Any]] = {}

        def flush() -> None:
            nonlocal text_buf, thought_buf, tools, tool_by_id
            parts: list[dict[str, Any]] = []
            if thought_buf:
                parts.append({"type": "reasoning", "text": "".join(thought_buf)})
            parts.extend(tools)
            if text_buf:
                parts.append({"type": "text", "text": "".join(text_buf)})
            if parts:
                collected.append({"info": {"role": "assistant"}, "parts": parts})
            text_buf = []
            thought_buf = []
            tools = []
            tool_by_id = {}

        for event in said:
            if event.get("method") == "session/update":
                params = event.get("params")
                if not isinstance(params, dict):
                    continue
                raw_update = cast(dict[str, Any], params).get("update")
                if not isinstance(raw_update, dict):
                    continue
                update = cast(dict[str, Any], raw_update)
                kind = str(update.get("sessionUpdate") or update.get("type") or "")
                if kind == "agent_message_chunk":
                    chunk = _chunk_text(update)
                    if chunk:
                        text_buf.append(chunk)
                elif kind == "agent_thought_chunk":
                    chunk = _chunk_text(update)
                    if chunk:
                        thought_buf.append(chunk)
                elif kind == "tool_call":
                    call_id = str(update.get("toolCallId") or f"call-{len(tools) + 1}")
                    tool_name = str(update.get("title") or update.get("kind") or "tool")
                    raw_input = update.get("rawInput")
                    part: dict[str, Any] = {
                        "type": "tool",
                        "tool": tool_name,
                        "state": {
                            "status": str(update.get("status") or "running"),
                            "input": raw_input if isinstance(raw_input, dict) else {},
                        },
                    }
                    if output := _tool_output(update):
                        part["state"]["output"] = output
                    tools.append(part)
                    tool_by_id[call_id] = part
                elif kind == "tool_call_update":
                    call_id = str(update.get("toolCallId") or "")
                    existing = tool_by_id.get(call_id)
                    if existing is not None:
                        if update.get("title"):
                            existing["tool"] = str(update["title"])
                        if update.get("status"):
                            existing["state"]["status"] = str(update["status"])
                        if output := _tool_output(update):
                            existing["state"]["output"] = output
            elif "method" not in event and str(event.get("id") or "").startswith(_TURN_PREFIX):
                flush()
        flush()
        return collected


def _answer(said: list[Line], request_id: str) -> Line | None:
    for event in said:
        if "method" not in event and event.get("id") == request_id:
            return event
    return None


def _last_turn_reply(said: list[Line]) -> Line | None:
    for event in reversed(said):
        if "method" not in event and str(event.get("id") or "").startswith(_TURN_PREFIX):
            return event
    return None


def _session_id(said: list[Line]) -> str | None:
    reply = _answer(said, _SESSION)
    if reply is None or "error" in reply:
        return None
    result = reply.get("result")
    if isinstance(result, dict):
        sid = cast(dict[str, Any], result).get("sessionId")
        if isinstance(sid, str) and sid:
            return sid
    return None


def _permission_outcome(params: Any) -> dict[str, Any]:
    if not isinstance(params, dict):
        return {"outcome": "cancelled"}
    raw_options = cast(dict[str, Any], params).get("options")
    if not isinstance(raw_options, list) or not raw_options:
        return {"outcome": "cancelled"}
    options = [cast(dict[str, Any], o) for o in cast(list[Any], raw_options) if isinstance(o, dict)]
    preferred = next(
        (o for o in options if o.get("kind") in ("allow_always", "allow_once")),
        options[0] if options else None,
    )
    if preferred is None:
        return {"outcome": "cancelled"}
    option_id = preferred.get("optionId") or preferred.get("id")
    if isinstance(option_id, str) and option_id:
        return {"outcome": "selected", "optionId": option_id}
    if isinstance(preferred.get("kind"), str):
        return {"kind": preferred["kind"]}
    return {"outcome": "cancelled"}


def _rpc_error(error: Any) -> tuple[int | None, str]:
    if isinstance(error, dict):
        err = cast(dict[str, Any], error)
        code = err.get("code")
        return (
            code if isinstance(code, int) else None,
            str(err.get("message") or "ACP harness error."),
        )
    return None, str(error)


def _trouble_of(code: int | None, message: str) -> Trouble | None:
    if code == -32000:
        return "not_signed_in"
    lower = message.lower()
    if any(hint in lower for hint in _NO_KEY_HINTS):
        return "not_signed_in"
    if any(hint in lower for hint in _AUTH_HINTS):
        return "bad_key"
    return None


def _chunk_text(update: dict[str, Any]) -> str:
    content = update.get("content")
    if isinstance(content, dict):
        text = cast(dict[str, Any], content).get("text")
        if isinstance(text, str):
            return text
    if isinstance(update.get("text"), str):
        return str(update["text"])
    return ""


def _tool_output(update: dict[str, Any]) -> str:
    for key in ("rawOutput", "output", "content"):
        if key in update and update[key] is not None:
            extracted = _extract_output(update[key])
            if extracted.strip():
                return extracted
    return ""


def _extract_output(value: Any) -> str:
    if isinstance(value, str):
        return value if value.strip() else ""
    if isinstance(value, dict):
        item = cast(dict[str, Any], value)
        text = item.get("text")
        if isinstance(text, str) and text.strip():
            return text
        inner = item.get("content")
        if inner is not None:
            extracted = _extract_output(inner)
            if extracted.strip():
                return extracted
        return json.dumps(item, ensure_ascii=False) if item else ""
    if isinstance(value, list):
        raw_list = cast(list[Any], value)
        chunks: list[str] = []
        for each in raw_list:
            if isinstance(each, str):
                if each.strip():
                    chunks.append(each)
            elif isinstance(each, dict):
                block = cast(dict[str, Any], each)
                if isinstance(block.get("text"), str):
                    if block["text"].strip():
                        chunks.append(block["text"])
                elif block.get("content") is not None:
                    extracted = _extract_output(block["content"])
                    if extracted.strip():
                        chunks.append(extracted)
        if chunks:
            return "\n".join(chunks)
        return json.dumps(raw_list, ensure_ascii=False) if raw_list else ""
    return str(value)
