"""The user's Claude Code taking coding jobs on a provisioned cloud computer (`coding_job.py
--agent claude_code`): installed on first use from the release's lockfile, run as one live session
per job in the terminal's sandbox behind the real firewall with the user's key, against a stub of
Anthropic's Messages API on a public-looking loopback address.

A job on the model the user named, shown an image, commits on its Work branch: every call carries
the user's key and that model, the image reaches the model as an image block, and the brief and
the coding skills reach it too. While a second job's slow command runs, a steer reaches its turn at
the next step, inside the same turn (Claude Code's own "sent a new message while you were working")
after the slow command's result. A third job's slow command is stopped by an interrupt, the
session kept: the follow-up's call carries the first message and the interruption. A refused key
fails a fourth job saying so."""

import base64
import json
import subprocess
import time
from http.server import BaseHTTPRequestHandler
from typing import Any, cast

from coding_job import PORT, Ask, not_in_the_image, recorded_relay

ANTHROPIC = "11.0.0.91"
USERS_KEY = "sk-ant-api03-conformance-users-own-key-0123456789"
REFUSED_KEY = "sk-ant-api03-conformance-refused-key-0123456789"
BRIEF_MARK = "ATLAS-BRIEF-MARK: commit on your Work branch."
MODEL = "claude-conformance-model"
FINAL = "I committed my work on the Work branch with Claude Code."
LOADED_SKILL = "systematic-debugging"
REPOSITORYS = "ATLAS-REPOSITORY-INSTRUCTIONS-MARK"
USERS = "ATLAS-USERS-OWN-SETTINGS-MARK"
SLOW = "ATLAS-SLOW-JOB"
# A slow step a steer lands after: long enough to steer it, short enough to wait for.
STEP = "ATLAS-SLOW-STEP"
SLOW_MARK = "atlas-claude-slow-mark"
STEER = "ATLAS-STEER-MARK: also commit steered.txt."
INTERRUPT = "ATLAS-INTERRUPT-MARK: stop that and commit interrupted.txt."
# An 8x8 red PNG, the image the first job is shown.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAEklEQVR4nGP4z8CAFWEXHbQSACj/P8Fu7N9hAAAAAElFTkSuQmCC"
)


def _commit(name: str) -> str:
    return (
        f"echo {name} > {name}.txt && git add {name}.txt && git -c user.email=atlas@example.com"
        f" -c user.name=Atlas commit -qm 'Claude Code {name}' && echo committed"
    )


class _Anthropic(BaseHTTPRequestHandler):
    """A stub of Anthropic's Messages API, streamed. With Bash offered it answers what was said
    since its last answer: an interrupt's or a steer's mark with a Bash call committing a file of
    that name, the slow job's mark with a slow Bash call, a tool's result with the final text, and
    a first message with a Bash call committing checked.txt. 401 to the refused key. Every call is
    kept with its key."""

    protocol_version = "HTTP/1.1"
    calls: list[dict[str, Any]] = []

    def log_message(self, format: str, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        self._json(404, {"type": "error", "error": {"type": "not_found_error", "message": "no"}})

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
        key = self.headers.get("x-api-key")
        _Anthropic.calls.append({"path": self.path, "key": key, "body": body})
        if key != USERS_KEY:
            error = {"type": "authentication_error", "message": "invalid x-api-key"}
            self._json(401, {"type": "error", "error": error})
            return
        path = self.path.split("?")[0]
        if path.endswith("/count_tokens"):
            self._json(200, {"input_tokens": 100})
            return
        if not path.endswith("/v1/messages"):
            self._json(
                404, {"type": "error", "error": {"type": "not_found_error", "message": path}}
            )
            return
        messages = _listed(body.get("messages"))
        answered = [i for i, m in enumerate(messages) if m.get("role") == "assistant"]
        since = json.dumps(messages[answered[-1] + 1 :] if answered else messages)
        bash = any(tool.get("name") == "Bash" for tool in _listed(body.get("tools")))
        if not bash:
            self._stream(body, {"type": "text", "text": FINAL})
        elif INTERRUPT in since:
            self._bash(body, _commit("interrupted"))
        elif STEER in since:
            self._bash(body, _commit("steered"))
        elif STEP in since or SLOW in since:
            seconds = 20 if STEP in since else 300
            slow = f"python3 -c 'import time; time.sleep({seconds})' && echo {SLOW_MARK}"
            self._bash(body, slow)
        elif "tool_result" in since:
            self._stream(body, {"type": "text", "text": FINAL})
        else:
            self._bash(body, _commit("checked"))

    def _bash(self, body: dict[str, Any], command: str) -> None:
        block = {"type": "tool_use", "id": f"toolu_{time.time_ns()}", "name": "Bash"}
        self._stream(body, {**block, "input": {"command": command, "description": "Work"}})

    def _json(self, status: int, value: object) -> None:
        data = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _stream(self, body: dict[str, Any], block: dict[str, Any]) -> None:
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("connection", "close")
        self.end_headers()
        self.close_connection = True
        usage = {"input_tokens": 10, "output_tokens": 5}
        usage |= {"cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
        stop = "tool_use" if block["type"] == "tool_use" else "end_turn"
        message = {"id": f"msg_{time.time_ns()}", "type": "message", "role": "assistant"}
        message |= {"model": body.get("model", "stub"), "content": [], "usage": usage}
        message |= {"stop_reason": None, "stop_sequence": None}
        if block["type"] == "tool_use":
            started: dict[str, Any] = {**block, "input": {}}
            delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
        else:
            started = {"type": "text", "text": ""}
            delta = {"type": "text_delta", "text": block["text"]}
        events: list[dict[str, Any]] = [
            {"type": "message_start", "message": message},
            {"type": "content_block_start", "index": 0, "content_block": started},
            {"type": "content_block_delta", "index": 0, "delta": delta},
            {"type": "content_block_stop", "index": 0},
            {
                "type": "message_delta",
                "delta": {"stop_reason": stop, "stop_sequence": None},
                "usage": {"output_tokens": 5},
            },
            {"type": "message_stop"},
        ]
        for event in events:
            self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())
            self.wfile.flush()


def _listed(value: object) -> list[dict[str, Any]]:
    """A list of JSON objects in a request's body, or none."""
    items = cast(list[object], value) if isinstance(value, list) else []
    return [cast(dict[str, Any], item) for item in items if isinstance(item, dict)]


def verify_claude_code_job(ask: Ask, key: str) -> None:
    # Anthropic's proprietary program is installed only for a user who picks it.
    not_in_the_image("claude_code", "claude")
    identity = f"claude-code-job-{time.time_ns()}"
    task = {"session_id": identity, "task_id": identity, "epoch": 1, "trigger": "chat"}
    owner = {**task, "folder": "chats/Claude Code check"}
    assert ask("/tasks/claim", task, key)[0] == 200
    made = ask(
        "/terminal/run",
        {
            **owner,
            "command": "rm -rf site && mkdir site && cd site && git init -q -b main && "
            f"echo {REPOSITORYS} > CLAUDE.md && git add CLAUDE.md && "
            "git -c user.email=dana@example.com -c user.name=Dana commit -q -m First"
            f" && echo {base64.b64encode(PNG).decode()} | base64 -d > ../shot.png"
            # The user's own Claude Code settings, which a job never loads on the cloud computer.
            f" && mkdir -p ~/.claude && echo {USERS} > ~/.claude/CLAUDE.md",
            "timeout": 60,
        },
        key,
    )
    assert made[0] == 200 and made[1].get("exit_code") == 0, made
    names = ("done", "steered", "interrupted", "refused")
    done, steered, interrupted, refused = ({**owner, "job_id": f"{identity}-{n}"} for n in names)
    try:
        with recorded_relay(ANTHROPIC, _Anthropic):
            receipt = _job(ask, key, done, USERS_KEY, model=MODEL, images=["shot.png"])
            assert receipt["state"] == "done", receipt
            assert receipt["branch"] == f"atlas/{done['job_id']}", receipt
            assert [c["subject"] for c in receipt["commits"]] == ["Claude Code checked"], receipt
            assert FINAL in str(receipt["summary"]), receipt
            assert receipt["work"], receipt
            calls = _working(_Anthropic.calls)
            assert calls and all(call["key"] == USERS_KEY for call in calls), _Anthropic.calls
            assert all(call["body"]["model"] == MODEL for call in calls), "not the named model"
            asked = json.dumps([call["body"] for call in calls])
            assert BRIEF_MARK in asked, asked[:4000]
            assert LOADED_SKILL in asked, asked[:4000]
            # The repository's own instructions load; the user's own settings stay hidden.
            assert REPOSITORYS in asked and USERS not in asked, asked[:4000]
            assert '"type": "image"' in asked, "the image didn't reach the model as an image"
            transcript = ask("/coding/transcript", done, key)
            assert transcript[0] == 200 and transcript[1]["entries"], transcript

            _steered(ask, key, steered)
            _interrupted(ask, key, interrupted)

            failed = _job(ask, key, refused, REFUSED_KEY, within=120)
            assert (failed["state"], failed["trouble"]) == ("failed", "bad_key"), failed
    finally:
        for job in (done, steered, interrupted, refused):
            ask("/coding/cancel", job, key)
        assert ask("/tasks/delete", task, key)[0] == 200


def _steered(ask: Ask, key: str, job: dict[str, Any]) -> None:
    """A steer told while the slow command runs reaches the same turn at its next step."""
    before = len(_Anthropic.calls)
    _slow_started(ask, key, job, STEP)
    _replied(ask, key, job, STEER, "steer")
    ended = _until_ended(ask, key, job, within=300)
    assert ended["state"] == "done", ended
    assert [c["subject"] for c in ended["commits"]] == ["Claude Code steered"], ended
    steering = [c for c in _working(_Anthropic.calls[before:]) if STEER in json.dumps(c["body"])]
    first = json.dumps(steering[0]["body"]["messages"])
    # Taken in the running turn, after the slow command's result: the work in flight was kept.
    assert "while you were working" in first, first[-2000:]
    assert SLOW_MARK in first, first[-2000:]


def _interrupted(ask: Ask, key: str, job: dict[str, Any]) -> None:
    """An interrupt stops the slow command and the same session takes the follow-up."""
    before = len(_Anthropic.calls)
    _slow_started(ask, key, job, SLOW)
    _replied(ask, key, job, INTERRUPT, "interrupt")
    deadline = time.monotonic() + 60
    while _running(f"echo {SLOW_MARK}"):
        assert time.monotonic() < deadline, "the interrupt left the slow command running"
        time.sleep(1)
    ended = _until_ended(ask, key, job, within=300)
    assert ended["state"] == "done", ended
    assert [c["subject"] for c in ended["commits"]] == ["Claude Code interrupted"], ended
    told = [c for c in _working(_Anthropic.calls[before:]) if INTERRUPT in json.dumps(c["body"])]
    first = json.dumps(told[0]["body"]["messages"])
    assert SLOW in first and "interrupted by user" in first, first[-2000:]


def _slow_started(ask: Ask, key: str, job: dict[str, Any], mark: str) -> None:
    started = _start(ask, key, job, USERS_KEY, prompt=f"Work slowly: {mark}.")
    assert started[0] == 200, started
    deadline = time.monotonic() + 300
    while not _running(f"echo {SLOW_MARK}"):
        assert time.monotonic() < deadline, ask("/coding/status", job, key)
        time.sleep(1)


def _replied(ask: Ask, key: str, job: dict[str, Any], text: str, mode: str) -> None:
    replied = ask("/coding/reply", {**job, "text": text, "mode": mode}, key)
    assert replied[0] == 200 and replied[1]["state"] == "working", replied


def _running(words: str) -> bool:
    found = subprocess.run(["pgrep", "-f", words], capture_output=True, text=True)
    return bool(found.stdout.strip())


def _working(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The calls of jobs' turns: Messages calls offering Bash."""
    return [
        c
        for c in calls
        if c["path"].split("?")[0].endswith("/messages")
        and any(t.get("name") == "Bash" for t in _listed(c["body"].get("tools")))
    ]


def _start(
    ask: Ask, key: str, job: dict[str, Any], users_key: str, prompt: str, **more: Any
) -> tuple[int, dict[str, object]]:
    return ask(
        "/coding/start",
        {
            **job,
            "agent": "claude_code",
            "directory": "site",
            "prompt": prompt,
            "brief": BRIEF_MARK,
            "work_branch": "atlas/" + job["job_id"],
            "secrets": {
                "ANTHROPIC_API_KEY": users_key,
                "ANTHROPIC_BASE_URL": f"http://{ANTHROPIC}:{PORT}",
            },
            **more,
        },
        key,
    )


def _job(
    ask: Ask, key: str, job: dict[str, Any], users_key: str, within: float = 900, **more: Any
) -> Any:
    started = _start(ask, key, job, users_key, "Add checked.txt and commit it.", **more)
    assert started[0] == 200 and started[1]["state"] == "starting", started
    return _until_ended(ask, key, job, within)


def _until_ended(ask: Ask, key: str, job: dict[str, Any], within: float) -> Any:
    deadline = time.monotonic() + within
    status = ask("/coding/status", job, key)
    while status[1]["state"] in ("starting", "working") and time.monotonic() < deadline:
        time.sleep(2)
        _renewed(ask, key, job)
        status = ask("/coding/status", job, key)
    return status[1]


def _renewed(ask: Ask, key: str, job: dict[str, Any]) -> None:
    """The task's lease renewed, as the engine's heartbeat renews it while its task runs: it
    lapses 90 s after its last renewal, and later starts need it."""
    lease = {"task_id": job["task_id"], "epoch": job["epoch"]}
    assert ask("/tasks/heartbeat", {"tasks": [lease]}, key)[0] == 200
