#!/usr/bin/env python3
"""Proves a coding job on a provisioned cloud computer: Atlas's coding agent (the OpenCode the
image installs) takes a small job in a local test repository and comes back with a commit on its
Work branch, behind the real firewall and the terminal's sandbox.

    python3 coding_job.py --key <the profile's key>

The model is a recorded relay, so no real key is needed: a stand-in for the engine's model relay,
on a public-looking address on loopback (the terminal reaches only public addresses), speaking
the Responses wire OpenCode is configured with. It answers the first call by loading a coding
skill, the call after that with one slow shell call that commits a file and saves a screenshot,
and the call after its result with a final text naming the screenshot; every call must carry the
job's token, and none may carry a model key. Every call of the job's turn must carry the `atlas`
agent's system text (Atlas's identity, then the job's brief) and never OpenCode's own prompt. The
first call must list every coding skill the release installs (`coding_agent/skills/`) and none of
OpenCode's built-in skills that work outside the job (`report`, `opencode`, `browser`), and the
loaded skill's text must come back to the model. While the commit runs, a steer is sent: it must
reach the model at the turn's next step, after the commit's result (the work in flight kept), and
the model acts on it in the same turn. The receipt must carry the job's change counts and the
screenshot as an artifact.

The user's Claude Code takes the same small job (`--agent claude_code`, or all by default;
`claude_code_job.py`): the service installs it on first use from the release's lockfile
(Anthropic's program is in no image) and runs it as one live session per job with the user's key
from their secrets against a stub of Anthropic's Messages API on another public-looking loopback
address (`ANTHROPIC_BASE_URL`, a secret too): a job on the model the user named, shown an image,
commits, every call carrying the user's key and that model, the image as an image block, the brief
and the coding skills; a steer reaches a slow job's turn at its next step, and an interrupt stops
another's slow command with the session kept. A key the stub refuses (401) ends a job failed,
saying the key was refused.

So does the user's Codex (`--agent codex`; `codex_job.py`), installed on first use as well and
run as one `codex app-server` per job, against a stub of OpenAI's Responses API on a third such
address (`OPENAI_BASE_URL`, a secret): no sign-in and no key, and a refused key, each fail a job
saying so; the user's OpenAI API key does one that commits, which a follow-up takes up again on
the same thread; a job on a named model shown an image, a steer and an interrupt as for Claude
Code; a cancel leaves nothing running; and a login kept in Codex's folder with the command-line
logins does the next job. `--device-sign-in` also starts the device sign-in and checks it shows
OpenAI's link and a one-time code (a real request to OpenAI, so not run by default).
"""

import argparse
import hashlib
import json
import secrets
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast

# Public-looking, as the Mac route's checks use (11.0.0.0/8 is globally routed).
RELAY = "11.0.0.90"
PORT = 8787
PROFILE = "conformance"
TOKEN = secrets.token_urlsafe(32)
# A PNG's signature and a little more, as a screenshot the coding agent saved.
SHOT = "check.png"
COMMIT = (
    "sleep 6 && echo checked > checked.txt && git add checked.txt && "
    "git -c user.email=atlas@example.com -c user.name=Atlas commit -qm 'Coding job check' && "
    f"mkdir -p atlas-artifacts && printf '\\211PNG\\r\\n\\032\\nshot' > atlas-artifacts/{SHOT} "
    "&& echo committed"
)
STEER = "STEER: also echo steered."
STEERED = "echo steered"
FINAL = f"I committed checked.txt on the Work branch and saved atlas-artifacts/{SHOT}."
BRIEF = "You are a coding job; commit your work."
SYSTEM = "You are Atlas's coding agent.\n\n" + BRIEF
CODING_SKILLS = (
    "code-review",
    "fix-ci",
    "fix-merge-conflicts",
    "simplify-code",
    "spike",
    "systematic-debugging",
    "test-driven-development",
)
LOADED = "systematic-debugging"
# A line of the loaded skill's text, which only its SKILL.md holds.
LOADED_TEXT = "NO FIXES WITHOUT ROOT CAUSE INVESTIGATION FIRST"

type Ask = Callable[[str, Mapping[str, object] | None, str | None], tuple[int, dict[str, object]]]

# The installed release, and the path a command's sandbox searches for programs.
RELEASE = Path("/opt/cloud-computer/current")
COMMAND_PATH = "/usr/local/bin:/usr/bin:/bin:/opt/homebrew/bin"


def not_in_the_image(folder: str, binary: str) -> None:
    """The release pins a program in `folder`'s lockfile, but the image installed none of it: not
    in the release, and no `binary` on a command's path; the first job installs it."""
    assert (RELEASE / folder / "package-lock.json").is_file(), f"no lockfile for {folder}"
    assert not (RELEASE / folder / "node_modules").exists(), f"the image installed {folder}"
    assert shutil.which(binary, path=COMMAND_PATH) is None, f"the image has {binary}"


class Relay(BaseHTTPRequestHandler):
    """The recorded relay: Responses calls, streamed, each kept with its Authorization."""

    protocol_version = "HTTP/1.1"
    calls: list[dict[str, Any]] = []
    committing = threading.Event()

    def log_message(self, format: str, *args: object) -> None:
        pass

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
        Relay.calls.append(
            {"path": self.path, "authorization": self.headers.get("authorization"), "body": body}
        )
        if self.headers.get("authorization") != f"Bearer {TOKEN}":
            self._json(401, {"error": {"message": "wrong token"}})
            return
        if self.path != f"/model-relay/{PROFILE}/v1/responses":
            self._json(404, {"error": {"message": "no such route"}})
            return
        items = objects_in(body.get("input"))
        said = json.dumps(items)
        answered = bool(items) and items[-1].get("type") == "function_call_output"
        shell = any((tool.get("name") == "shell") for tool in objects_in(body.get("tools")))
        item: dict[str, Any]
        if shell and STEER in said and STEERED not in said:
            arguments = json.dumps({"command": STEERED, "description": "Act on the steer"})
            item = response_call("shell", arguments)
        elif not shell or (answered and "<skill_content" not in json.dumps(items[-1])):
            item = {
                "id": "msg_1",
                "type": "message",
                "status": "completed",
                "role": "assistant",
                "content": [{"type": "output_text", "text": FINAL, "annotations": []}],
            }
        elif answered:
            arguments = json.dumps({"command": COMMIT, "description": "Commit the check file"})
            item = response_call("shell", arguments)
            Relay.committing.set()
        else:
            item = response_call("skill", json.dumps({"id": LOADED}))
        self._stream(body.get("model", "coding"), item)

    def _json(self, status: int, value: object) -> None:
        data = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _stream(self, model: str, item: dict[str, Any]) -> None:
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("connection", "close")
        self.end_headers()
        self.close_connection = True
        now = int(time.time())
        usage = {
            "input_tokens": 10,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens": 5,
            "output_tokens_details": {"reasoning_tokens": 0},
            "total_tokens": 15,
        }
        response = {
            "id": f"resp_{time.time_ns()}",
            "object": "response",
            "created_at": now,
            "status": "completed",
            "model": model,
            "output": [item],
            "usage": usage,
            "error": None,
            "incomplete_details": None,
        }
        started = {**response, "status": "in_progress", "output": []}
        added: dict[str, Any]
        if item["type"] == "message":
            added = {**item, "status": "in_progress", "content": []}
        else:
            added = {**item, "status": "in_progress", "arguments": ""}
        events: list[dict[str, Any]] = [
            {"type": "response.created", "response": started},
            {"type": "response.output_item.added", "output_index": 0, "item": added},
        ]
        if item["type"] == "message":
            text = item["content"][0]["text"]
            part: dict[str, Any] = {"type": "output_text", "text": "", "annotations": []}
            events += [
                {
                    "type": "response.content_part.added",
                    "item_id": item["id"],
                    "output_index": 0,
                    "content_index": 0,
                    "part": part,
                },
                {
                    "type": "response.output_text.delta",
                    "item_id": item["id"],
                    "output_index": 0,
                    "content_index": 0,
                    "delta": text,
                    "logprobs": [],
                },
                {
                    "type": "response.output_text.done",
                    "item_id": item["id"],
                    "output_index": 0,
                    "content_index": 0,
                    "text": text,
                    "logprobs": [],
                },
            ]
        else:
            events += [
                {
                    "type": "response.function_call_arguments.delta",
                    "item_id": item["id"],
                    "output_index": 0,
                    "delta": item["arguments"],
                },
                {
                    "type": "response.function_call_arguments.done",
                    "item_id": item["id"],
                    "output_index": 0,
                    "arguments": item["arguments"],
                },
            ]
        events += [
            {"type": "response.output_item.done", "output_index": 0, "item": item},
            {"type": "response.completed", "response": response},
        ]
        for number, event in enumerate(events):
            said = json.dumps({**event, "sequence_number": number})
            self.wfile.write(f"event: {event['type']}\ndata: {said}\n\n".encode())
            self.wfile.flush()


def response_call(name: str, arguments: str) -> dict[str, Any]:
    return {
        "id": f"fc_{time.time_ns()}",
        "type": "function_call",
        "status": "completed",
        "call_id": f"call_{time.time_ns()}",
        "name": name,
        "arguments": arguments,
    }


def objects_in(value: object) -> list[dict[str, Any]]:
    """A list of JSON objects in a request's body (`input`, `tools`), or none."""
    return cast(list[dict[str, Any]], value or [])


def _working(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The calls of the job's turn: those offering the coding agent its tools (not the title's)."""
    return [
        c
        for c in calls
        if any(t.get("name") == "shell" for t in objects_in(c["body"].get("tools")))
    ]


def _the_atlas_agent_spoke(calls: list[dict[str, Any]]) -> None:
    """Every call of the turn carried the `atlas` agent's system text, never OpenCode's prompt."""
    working = _working(calls)
    assert working, calls
    for call in working:
        system = str(call["body"].get("instructions") or "")
        assert system.startswith(SYSTEM), system[:400]
        assert "You are opencode" not in json.dumps(call["body"]), system[:400]


def _temporary_folder_is_the_jobs(calls: list[dict[str, Any]], job_id: str) -> None:
    """OpenCode told the model to prefer the job's own temporary folder, never the sandbox's /tmp,
    so the paths a job prints and shows are its own folder's."""
    working = _working(calls)
    assert working, calls
    for call in working:
        said = json.dumps(call["body"])
        assert f"/coding-jobs/{job_id}.tmp/opencode" in said, said[:4000]
        assert "/tmp/opencode " not in said, said[:4000]


def _steer_landed(calls: list[dict[str, Any]]) -> None:
    """The steer reached the model after the commit's result, in the same turn, and was acted on."""
    steered = [c for c in _working(calls) if STEER in json.dumps(c["body"].get("input"))]
    assert steered, [json.dumps(c["body"].get("input"))[-600:] for c in _working(calls)]
    first = json.dumps(steered[0]["body"]["input"])
    assert "committed" in first and first.index("committed") < first.index(STEER), first[-1500:]
    assert any(STEERED in json.dumps(c["body"].get("input")) for c in steered), steered


def _skills_heard(calls: list[dict[str, Any]]) -> None:
    """The coding agent's first call listed every coding skill, and the one it loaded came back."""
    working = _working(calls)
    assert working, calls
    listed = json.dumps(working[0]["body"])
    unlisted = [
        name
        for name in CODING_SKILLS
        if f"<name>{name}</name>" not in listed and f"**{name}**" not in listed
    ]
    assert unlisted == [], (unlisted, listed[:4000])
    # OpenCode's built-in skills that work outside the job are turned off (`report` files issues).
    offered = [
        name for name in ("report", "opencode", "browser") if f"<name>{name}</name>" in listed
    ]
    assert offered == [], (offered, listed[:4000])
    outputs = [
        json.dumps(item)
        for call in working
        for item in objects_in(call["body"].get("input"))
        if item.get("type") == "function_call_output"
    ]
    assert any("<skill_content" in o and LOADED_TEXT in o for o in outputs), outputs


@contextmanager
def recorded_relay(
    address: str = RELAY, handler: type[BaseHTTPRequestHandler] = Relay
) -> Generator[None]:
    subprocess.run(["ip", "address", "add", address + "/32", "dev", "lo"], check=True)
    server = ThreadingHTTPServer((address, PORT), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield
    finally:
        server.shutdown()
        subprocess.run(["ip", "address", "del", address + "/32", "dev", "lo"], check=True)


def _job_file(job: Mapping[str, object], digest: str, key: str) -> bytes:
    """`/coding/file`'s bytes: the job's Work branch bundle or an artifact, as the engine reads
    them at its end."""
    from run import SERVICE

    request = urllib.request.Request(
        f"{SERVICE}/coding/file",
        data=json.dumps({**job, "expected_digest": digest}).encode(),
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return cast(bytes, response.read())
    except urllib.error.HTTPError as refused:
        raise AssertionError(f"/coding/file answered {refused.code}: {refused.read()!r}") from None


def verify_coding_job(ask: Ask, key: str) -> None:
    identity = f"coding-job-{time.time_ns()}"
    task = {"session_id": identity, "task_id": identity, "epoch": 1, "trigger": "chat"}
    owner = {**task, "folder": "chats/Coding check"}
    claimed = ask("/tasks/claim", task, key)
    assert claimed[0] == 200, claimed
    made = ask(
        "/terminal/run",
        {
            **owner,
            "command": "rm -rf site && mkdir site && cd site && git init -q -b main && "
            "git -c user.email=dana@example.com -c user.name=Dana commit -q --allow-empty -m First",
            "timeout": 60,
        },
        key,
    )
    assert made[0] == 200 and made[1].get("exit_code") == 0, made
    job = {**owner, "job_id": identity}
    try:
        with recorded_relay():
            started = ask(
                "/coding/start",
                {
                    **job,
                    "directory": "site",
                    "prompt": "Add checked.txt and commit it.",
                    "brief": BRIEF,
                    "work_branch": "atlas/" + identity,
                    "model_relay": {
                        "base_url": f"http://{RELAY}:{PORT}/model-relay/{PROFILE}/v1",
                        "token": TOKEN,
                    },
                },
                key,
            )
            assert started[0] == 200 and started[1]["state"] == "starting", started
            assert Relay.committing.wait(120), Relay.calls
            time.sleep(2)
            steered = ask("/coding/reply", {**job, "text": STEER, "mode": "steer"}, key)
            assert steered[0] == 200 and steered[1]["state"] == "working", steered
            deadline = time.monotonic() + 300
            status = started
            while status[1]["state"] in ("starting", "working") and time.monotonic() < deadline:
                time.sleep(2)
                status = ask("/coding/status", job, key)
        receipt = status[1]
        assert receipt["state"] == "done", receipt
        assert receipt["branch"] == "atlas/" + identity, receipt
        commits = objects_in(receipt["commits"])
        assert [c["subject"] for c in commits] == ["Coding job check"], receipt
        assert FINAL in str(receipt["summary"]), receipt
        assert receipt["changes"] == {"added": 1, "removed": 0, "files": 1}, receipt
        [shot] = objects_in(receipt["artifacts"])
        assert shot["path"].endswith(f"/site/atlas-artifacts/{SHOT}"), shot
        assert (shot["kind"], shot["bytes"]) == ("image", 12), shot
        assert Relay.calls and all(
            call["authorization"] == f"Bearer {TOKEN}" for call in Relay.calls
        ), Relay.calls
        _the_atlas_agent_spoke(Relay.calls)
        _skills_heard(Relay.calls)
        _steer_landed(Relay.calls)
        _temporary_folder_is_the_jobs(Relay.calls, identity)
        transcript = ask("/coding/transcript", job, key)
        assert transcript[0] == 200 and transcript[1]["entries"], transcript
        # Each step says what it acted on, the repository's paths written from it.
        steps = [s for e in objects_in(transcript[1]["entries"]) for s in objects_in(e["tools"])]
        assert steps and all(s["title"] for s in steps), steps
        assert not any("/site/" in s["title"] for s in steps), steps
        # The engine reads the job's work at its end, by when the chat's next message may have
        # claimed a later execution of its task: the job's owner is checked, not the lease.
        task = {**task, "epoch": 2}
        assert ask("/tasks/claim", task, key)[0] == 200
        for kept in (cast(dict[str, Any], receipt["work"]), shot):
            read = _job_file({**job, "epoch": 1, "path": kept["path"]}, str(kept["digest"]), key)
            assert hashlib.sha256(read).hexdigest() == kept["digest"], kept
    finally:
        ask("/coding/cancel", job, key)
        assert ask("/tasks/delete", task, key)[0] == 200


def main() -> None:
    from run import ask, ready

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", required=True)
    parser.add_argument("--agent", choices=("atlas", "claude_code", "codex", "all"), default="all")
    parser.add_argument("--device-sign-in", action="store_true")
    named = parser.parse_args()
    key = named.key
    ready(key)
    if named.agent in ("atlas", "all"):
        verify_coding_job(ask, key)
        print(
            "ok    a coding job in a local repository comes back with a commit on its Work branch"
        )
        print("ok    its coding agent lists the coding skills and loads one")
        print("ok    it runs as the atlas agent, whose prompt is Atlas's brief, never OpenCode's")
        print("ok    a steer reaches its turn at the next step, keeping the work in flight")
        print("ok    its receipt carries its change counts and its screenshot")
        print("ok    its work and screenshot read by its owner once its task moved on")
    if named.agent in ("claude_code", "all"):
        from claude_code_job import verify_claude_code_job

        verify_claude_code_job(ask, key)
        print(
            "ok    the user's Claude Code is installed on first use and commits on its Work branch"
        )
        print("ok    on the model the user named, shown the image as an image")
        print("ok    a steer reaches its running turn at the next step")
        print("ok    an interrupt stops its turn and the same session takes the follow-up")
        print("ok    a Claude API key Anthropic refuses fails its job, saying so")
    if named.agent in ("codex", "all"):
        from codex_job import verify_codex_job

        verify_codex_job(ask, key, device_sign_in=named.device_sign_in)
        print("ok    the user's Codex is installed on first use and commits on its Work branch")
        print("ok    with no sign-in, or a key OpenAI refuses, its job fails saying so")
        print("ok    a follow-up takes its thread up again, and a cancel leaves nothing running")
        print("ok    on the model the user named, shown the image as an image")
        print("ok    a steer joins its running turn, an interrupt keeps its thread")
        print("ok    a sign-in kept with the command-line logins does later jobs")
        if named.device_sign_in:
            print("ok    the device sign-in shows OpenAI's link and a one-time code")


if __name__ == "__main__":
    main()
