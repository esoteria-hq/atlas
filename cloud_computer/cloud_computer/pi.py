"""Pi (`pi --mode rpc`) as an open-source coding agent on the cloud computer (`own_agents.Program`).
Pi runs headlessly over newline-delimited JSON on stdin/stdout with its own config kept inside
`$HOME/.local/share/atlas-pi` and per-job sessions in `$HOME/coding-jobs/<session>.pi-sessions`."""

import base64
import json
import shlex
import uuid
from dataclasses import dataclass, field
from typing import Any, ClassVar, cast

from cloud_computer import cli_logins
from cloud_computer.contracts_coding import ModelRelay
from cloud_computer.opencode import RELEASE
from cloud_computer.own_agents import (
    NOT_INSTALLED,
    Install,
    Line,
    Outcome,
    Shown,
    Trouble,
    inbox_reader,
    install_or_mark,
)
from cloud_computer.own_agents import installed as installed_in

PACKAGE = RELEASE / "pi"
HOME_FOLDER = cli_logins.PI_FOLDER
PROVIDER = "atlas"
MODEL = "coding"
TOKEN_VARIABLE = "CODING_JOB_TOKEN"
CONTEXT_TOKENS = 128_000
OUTPUT_TOKENS = 32_000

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


def relay_models_config(relay: ModelRelay) -> dict[str, Any]:
    """Pi `models.json` pointing provider `atlas` at Atlas's model relay via `CODING_JOB_TOKEN`."""
    base_url = (
        relay.base_url.rstrip("/").removesuffix("/v1")
        if relay.wire == "messages"
        else relay.base_url
    )
    api = "anthropic-messages" if relay.wire == "messages" else "openai-responses"
    return {
        "providers": {
            PROVIDER: {
                "baseUrl": base_url,
                "api": api,
                "apiKey": TOKEN_VARIABLE,
                "models": [
                    {
                        "id": MODEL,
                        "name": "Atlas's model",
                        "reasoning": True,
                        "input": ["text", "image"],
                        "contextWindow": CONTEXT_TOKENS,
                        "maxTokens": OUTPUT_TOKENS,
                    }
                ],
            }
        }
    }


@dataclass(frozen=True)
class Pi:
    """Pi (`pi --mode rpc`) driving one coding job session."""

    binary: str | None = None
    install: Install | None = field(default_factory=lambda: Install(PACKAGE))
    agent: ClassVar[str] = "pi"
    name: ClassVar[str] = "Pi"
    key: ClassVar[str] = ""
    needs_key: ClassVar[bool] = False
    secrets: ClassVar[tuple[str, ...]] = _SECRETS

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
        relay: ModelRelay | None = None,
    ) -> str:
        del harness
        assert session is not None, "Pi sessions are named before their first turn"
        marker = shlex.quote(json.dumps(NOT_INSTALLED))
        if self.binary is not None:
            quoted_bin = shlex.quote(self.binary)
            check = (
                f"[ -x {quoted_bin} ]"
                if "/" in self.binary
                else f"command -v -- {quoted_bin} >/dev/null 2>&1"
            )
            setup = f'{check} || {{ echo {marker} >>"{output}"; exit 3; }}'
            binary_expr = quoted_bin
        else:
            assert self.install is not None, "Pi requires either a binary path or an Install"
            pinned = installed_in(HOME_FOLDER, self.install.version)
            setup = install_or_mark(self.install, pinned, "pi", output=output, log=log)
            binary_expr = f'"{pinned}/node_modules/.bin/pi"'

        skills_dst = f'"$HOME/{HOME_FOLDER}/skills"'
        steps: list[str] = [setup]
        if self.install is not None:
            skills_src = shlex.quote(str(self.install.skills))
            steps.append(
                f"rm -rf {skills_dst}"
                f' && if [ -d {skills_src} ]; then mkdir -p "$HOME/{HOME_FOLDER}"'
                f" && {{ cp -R {skills_src} {skills_dst} || true; }}; fi"
            )

        sessions_dir = f'"$HOME/coding-jobs/{session}.pi-sessions"'
        steps.append(f"mkdir -p {sessions_dir}")

        use_relay = relay is not None and model is None
        flags = ["--mode", "rpc", "--offline"]
        if resume:
            flags.append("--continue")
        if use_relay:
            assert relay is not None
            agent_dir = f'"$HOME/coding-jobs/{session}.pi-agent"'
            models_json = shlex.quote(json.dumps(relay_models_config(relay), separators=(",", ":")))
            steps.append(
                f"mkdir -p {agent_dir} && chmod 700 {agent_dir}"
                f" && printf '%s\\n' {models_json} > {agent_dir}/models.json"
            )
            flags.extend(["--provider", PROVIDER, "--model", MODEL])
        else:
            agent_dir = f'"$HOME/{HOME_FOLDER}"'
            if model:
                flags.extend(["--model", model])
        if brief:
            flags.extend(["--append-system-prompt", brief])

        joined = " ".join(shlex.quote(flag) for flag in flags)
        arg_setup = f"set -- {joined} --session-dir {sessions_dir};"
        if use_relay and self.install is not None:
            arg_setup += f' if [ -d {skills_dst} ]; then set -- "$@" --skill {skills_dst}; fi;'
        steps.append(
            f"cd {shlex.quote(directory)}"
            f" && export PI_OFFLINE=1 PI_TELEMETRY=0 PI_CODING_AGENT_DIR={agent_dir}"
            f" && {{ {arg_setup}"
            f' exec {binary_expr} "$@" < <({inbox_reader(inbox)}) >>"{output}" 2>>"{log}"; }}'
        )
        return "; ".join(steps)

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
        self,
        said: list[Line],
        number: int,
        text: str,
        shown: list[Shown],
        model: str | None = None,
    ) -> list[Line] | None:
        del model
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
        tool_by_id: dict[str, dict[str, Any]] = {}
        for event in said:
            kind = event.get("type")
            if kind == "tool_execution_start":
                tool = str(event.get("toolName") or event.get("tool") or "tool")
                args = event.get("args")
                part: dict[str, Any] = {
                    "type": "tool",
                    "tool": tool,
                    "state": {
                        "status": "running",
                        "input": args if isinstance(args, dict) else {},
                    },
                }
                pending_tools.append(part)
                if call_id := event.get("toolCallId"):
                    tool_by_id[str(call_id)] = part
            elif kind == "tool_execution_end":
                tool = str(event.get("toolName") or event.get("tool") or "tool")
                is_error = bool(event.get("isError"))
                call_id = event.get("toolCallId")
                matched = tool_by_id.get(str(call_id)) if call_id else None
                if matched is None:
                    matched = next(
                        (
                            item
                            for item in reversed(pending_tools)
                            if item.get("tool") == tool and item["state"]["status"] == "running"
                        ),
                        None,
                    )
                if matched is not None:
                    matched["state"]["status"] = "error" if is_error else "completed"
                    if output := _tool_result_text(event.get("result")):
                        matched["state"]["output"] = output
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
                    tool_by_id = {}
                    if text:
                        parts.append({"type": "text", "text": text})
                    if parts:
                        collected.append({"info": {"role": "assistant"}, "parts": parts})
            elif kind == "agent_end" and pending_tools:
                collected.append({"info": {"role": "assistant"}, "parts": [*pending_tools]})
                pending_tools = []
                tool_by_id = {}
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


def _tool_result_text(result: Any) -> str:
    if result is None:
        return ""
    if isinstance(result, str):
        return result.strip()
    if isinstance(result, dict):
        payload = cast(dict[str, Any], result)
        text = _message_text(payload) or next(
            (
                val.strip()
                for key in ("text", "output")
                if isinstance(val := payload.get(key), str) and val.strip()
            ),
            "",
        )
        return text or (json.dumps(payload, ensure_ascii=False) if payload else "")
    if isinstance(result, list):
        raw_list = cast(list[Any], result)
        return _message_text({"content": raw_list}) or (
            json.dumps(raw_list, ensure_ascii=False) if raw_list else ""
        )
    return str(result).strip()
