"""Pi (`pi --mode rpc`) as an open-source coding agent on the cloud computer (`own_agents.Program`).
Pi runs headlessly over newline-delimited JSON on stdin/stdout with its own config kept inside
`$HOME/.local/share/atlas-pi` and per-job sessions in `$HOME/coding-jobs/<session>.pi-sessions`."""

import base64
import json
import shlex
import uuid
from typing import Any, ClassVar, cast

from cloud_computer.cli_logins import PI_FOLDER
from cloud_computer.own_agents import NOT_INSTALLED, Line, Outcome, Shown, Trouble, inbox_reader

_SECRETS = (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "OPENROUTER_API_KEY",
    "DEEPSEEK_API_KEY",
    "GROQ_API_KEY",
    "MISTRAL_API_KEY",
    "XAI_API_KEY",
    "PI_API_KEY",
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
    "no api key",
    "missing api key",
    "api key not found",
    "not logged in",
    "not authenticated",
)


class Pi:
    """Pi (`pi --mode rpc`) driving one coding job session."""

    agent: ClassVar[str] = "pi"
    name: ClassVar[str] = "Pi"
    key: ClassVar[str] = ""
    needs_key: ClassVar[bool] = False
    secrets: ClassVar[tuple[str, ...]] = _SECRETS

    def __init__(self, binary: str = "pi") -> None:
        self.binary = binary

    def new_session(self) -> str | None:
        return str(uuid.uuid4())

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
    ) -> str:
        del harness
        assert session is not None, "Pi sessions are named before their first turn"
        marker = shlex.quote(json.dumps(NOT_INSTALLED))
        quoted_bin = shlex.quote(self.binary)
        check = (
            f"[ -x {quoted_bin} ]"
            if "/" in self.binary
            else f"command -v -- {quoted_bin} >/dev/null 2>&1"
        )
        sessions_dir = f'"$HOME/coding-jobs/{session}.pi-sessions"'
        flags = ["--mode", "rpc"]
        if resume:
            flags.append("--continue")
        if model:
            flags.extend(["--model", model])
        if brief:
            flags.extend(["--append-system-prompt", brief])
        joined = " ".join(shlex.quote(flag) for flag in flags)
        return (
            f"cd {shlex.quote(directory)}"
            f' && {check} || {{ echo {marker} >>"{output}"; exit 3; }}'
            f" && mkdir -p {sessions_dir}"
            f' && export PI_CODING_AGENT_DIR="$HOME/{PI_FOLDER}"'
            f" && exec {quoted_bin} {joined} --session-dir {sessions_dir}"
            f' < <({inbox_reader(inbox)}) >>"{output}" 2>>"{log}"'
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
        del said, directory, session, resume, brief, model
        return []

    def tell(
        self, said: list[Line], number: int, text: str, shown: list[Shown]
    ) -> list[Line] | None:
        images = [
            {
                "type": "image",
                "data": base64.b64encode(each.data).decode("ascii"),
                "mimeType": each.media_type,
            }
            for each in shown
        ]
        busy = _running(said)
        payload: Line = {
            "id": f"s-{number}" if busy else f"p-{number}",
            "type": "steer" if busy else "prompt",
            "message": text,
        }
        if images:
            payload["images"] = images
        return [payload]

    def interrupt(self, said: list[Line], number: int) -> list[Line]:
        del said
        return [{"id": f"a-{number}", "type": "abort"}]

    def answers(self, said: list[Line], answered: set[str]) -> list[tuple[str, Line]]:
        del said, answered
        return []

    def idle(self, said: list[Line], told: int) -> bool:
        if told == 0:
            return True
        if _prompt_failed(said) is not None:
            return True
        ended = sum(1 for event in said if _agent_ended(event))
        return ended >= told

    def session(self, said: list[Line]) -> str | None:
        del said
        return None

    def outcome(self, said: list[Line], *, stopped: bool) -> Outcome:
        if any(
            event.get("type") == "atlas" and event.get("subtype") == "not_installed"
            for event in said
        ):
            return Outcome(
                "failed",
                "Pi isn't installed on the cloud computer.",
                trouble="not_installed",
            )
        if (failed := _prompt_failed(said)) is not None:
            return Outcome("failed", failed, trouble=_trouble_of(failed))
        if (error := _last_assistant_error(said)) is not None:
            trouble = _trouble_of(error)
            if trouble is not None or not stopped:
                return Outcome("failed", error, trouble=trouble)
        if stopped:
            return Outcome("stopped")
        if any(_agent_ended(event) for event in said):
            return Outcome("done")
        return Outcome("failed", "Pi ended before finishing its turn.")

    def refused(self, said: list[Line]) -> Trouble | None:
        if (failed := _prompt_failed(said)) is not None:
            return _trouble_of(failed)
        if (error := _last_assistant_error(said)) is not None:
            return _trouble_of(error)
        return None

    def messages(self, said: list[Line]) -> list[dict[str, Any]]:
        collected: list[dict[str, Any]] = []
        pending_tools: list[dict[str, Any]] = []
        for event in said:
            kind = event.get("type")
            if kind == "tool_execution_start":
                tool = str(event.get("toolName") or event.get("tool") or "tool")
                args = event.get("args")
                pending_tools.append(
                    {
                        "type": "tool",
                        "tool": tool,
                        "state": {
                            "status": "running",
                            "input": args if isinstance(args, dict) else {},
                        },
                    }
                )
            elif kind == "tool_execution_end":
                tool = str(event.get("toolName") or event.get("tool") or "tool")
                is_error = bool(event.get("isError"))
                for part in reversed(pending_tools):
                    if part.get("tool") == tool and part["state"]["status"] == "running":
                        part["state"]["status"] = "error" if is_error else "completed"
                        break
            elif kind == "message_end":
                raw_msg = event.get("message")
                if not isinstance(raw_msg, dict):
                    continue
                msg = cast(dict[str, Any], raw_msg)
                role = str(msg.get("role") or "")
                text = _message_text(msg)
                if role == "user" and text:
                    collected.append(
                        {"info": {"role": "user"}, "parts": [{"type": "text", "text": text}]}
                    )
                elif role == "assistant":
                    parts: list[dict[str, Any]] = [*pending_tools]
                    pending_tools = []
                    if text:
                        parts.append({"type": "text", "text": text})
                    if parts:
                        collected.append({"info": {"role": "assistant"}, "parts": parts})
            elif kind == "agent_end" and pending_tools:
                collected.append({"info": {"role": "assistant"}, "parts": [*pending_tools]})
                pending_tools = []
        if not collected:
            for event in said:
                if _agent_ended(event):
                    raw_messages = event.get("messages")
                    if isinstance(raw_messages, list):
                        for raw_msg in cast(list[Any], raw_messages):
                            if not isinstance(raw_msg, dict):
                                continue
                            msg = cast(dict[str, Any], raw_msg)
                            role = str(msg.get("role") or "")
                            text = _message_text(msg)
                            if role in ("user", "assistant") and text:
                                collected.append(
                                    {
                                        "info": {"role": role},
                                        "parts": [{"type": "text", "text": text}],
                                    }
                                )
        return collected


def _agent_ended(event: Line) -> bool:
    return event.get("type") == "agent_end" and not bool(event.get("willRetry"))


def _running(said: list[Line]) -> bool:
    starts = sum(1 for event in said if event.get("type") == "agent_start")
    ends = sum(1 for event in said if _agent_ended(event))
    return starts > ends


def _prompt_failed(said: list[Line]) -> str | None:
    for event in reversed(said):
        if (
            event.get("type") == "response"
            and event.get("command") in ("prompt", "steer")
            and event.get("success") is False
        ):
            return str(event.get("error") or "Pi refused the prompt.")
    return None


def _last_assistant_error(said: list[Line]) -> str | None:
    for event in reversed(said):
        if event.get("type") == "message_end":
            raw_msg = event.get("message")
            if isinstance(raw_msg, dict):
                msg = cast(dict[str, Any], raw_msg)
                if msg.get("role") == "assistant" and msg.get("errorMessage"):
                    return str(msg["errorMessage"])
        if _agent_ended(event):
            raw_messages = event.get("messages")
            if isinstance(raw_messages, list):
                for raw_msg in reversed(cast(list[Any], raw_messages)):
                    if isinstance(raw_msg, dict):
                        msg = cast(dict[str, Any], raw_msg)
                        if msg.get("role") == "assistant" and msg.get("errorMessage"):
                            return str(msg["errorMessage"])
    return None


def _trouble_of(text: str) -> Trouble | None:
    lower = text.lower()
    if any(hint in lower for hint in _NO_KEY_HINTS):
        return "not_signed_in"
    if any(hint in lower for hint in _AUTH_HINTS):
        return "bad_key"
    return None


def _message_text(msg: dict[str, Any]) -> str:
    content = msg.get("content")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        chunks: list[str] = []
        for block in cast(list[Any], content):
            if isinstance(block, dict):
                item = cast(dict[str, Any], block)
                if item.get("type") == "text" and isinstance(item.get("text"), str):
                    chunks.append(item["text"])
        return "\n".join(chunks).strip()
    return ""
