"""The user's Codex taking coding jobs on a provisioned cloud computer (`coding_job.py --agent
codex`): installed on first use from the release's lockfile, run as one live session per job
(`codex app-server`) in the terminal's sandbox behind the real firewall against a stub of OpenAI's
Responses API on a public-looking loopback address.

With no sign-in and no key a job fails as not signed in; a key the stub refuses fails one as a bad
key; the user's OpenAI API key from their secrets does a job that commits, with the brief and the
coding skills reaching the model and no sign-in kept, and its follow-up takes the same thread up
again. A job on the model the user named, shown an image, has every call on that model with the
image as an image. While a job's slow command runs, a steer joins its turn at the next step, after
the slow command's result; another job's slow command is stopped by an interrupt and the same
thread takes the follow-up. A cancelled job leaves no command of Codex's running. Then an API-key
login is kept in Codex's own folder with the command-line logins (as the device sign-in keeps its
sign-in there), and the next job uses it over the key in its secrets. With `--device-sign-in`, the
device sign-in is started and shows OpenAI's link and a one-time code (this asks OpenAI for a real
code, so it is not run by default), then stopped."""

import base64
import json
import re
import subprocess
import time
from pathlib import Path
from typing import Any, cast

from coding_job import (
    PORT,
    RELEASE,
    Ask,
    Relay,
    not_in_the_image,
    objects_in,
    recorded_relay,
    response_call,
)

OPENAI = "11.0.0.92"
USERS_KEY = "sk-proj-conformance-users-own-key-0123456789"
REFUSED_KEY = "sk-proj-conformance-refused-key-0123456789"
KEPT_KEY = "sk-proj-conformance-kept-login-key-0123456789"
BRIEF_MARK = "ATLAS-BRIEF-MARK: commit on your Work branch."
SLOW_MARK = "atlas-codex-slow-mark"
STEER = "ATLAS-STEER-MARK: also commit steered.txt."
# A slow step a steer lands after: long enough to steer it, short enough to wait for.
STEP = "ATLAS-SLOW-STEP"
INTERRUPT = "ATLAS-INTERRUPT-MARK: stop that and commit interrupted.txt."
# A model Codex knows takes images, so it sends them as images.
IMAGE_MODEL = "gpt-5.5"
# An 8x8 red PNG, the image a job is shown: one Codex can decode (it leaves out one it can't).
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAEklEQVR4nGP4z8CAFWEXHbQSACj/P8Fu7N9hAAAAAElFTkSuQmCC"
)
FINAL = "I committed checked.txt on the Work branch with Codex."
LOADED_SKILL = "systematic-debugging"
REPOSITORYS = "ATLAS-REPOSITORY-INSTRUCTIONS-MARK"
USERS = "ATLAS-USERS-OWN-SETTINGS-MARK"
# Codex's own folder in the home folder, kept with the command-line logins
# (`cloud_computer/cloud_computer/codex.py`), and the binary the first job installs.
CODEX_HOME = "$HOME/.local/share/atlas-codex/home"
_LOCK = json.loads((RELEASE / "codex" / "package-lock.json").read_text())
CODEX = (
    "$HOME/.local/share/atlas-codex/"
    f"{_LOCK['packages']['node_modules/@openai/codex']['version']}/node_modules/.bin/codex"
)
KEPT_LOGIN = Path("/data/cli-logins/home/.local/share/atlas-codex/home/auth.json")


def _commit(turn: str, name: str = "checked") -> str:
    return (
        f"echo {turn} >> {name}.txt && git add {name}.txt && git -c user.email=atlas@example.com"
        f" -c user.name=Atlas commit -qm 'Codex {name} {turn}' && echo committed"
    )


class _OpenAI(Relay):
    """A stub of OpenAI's Responses API, streamed. With a shell offered it answers what was said
    since its last call: an interrupt's or a steer's mark with a shell call committing a file of
    that name, the slow job's mark with a slow shell call, a call's output with the final text, and
    a first message with a shell call that commits. 401 to any key but the two it knows. Its
    WebSocket transport is answered 404, so Codex falls back to HTTPS. Every call is kept with its
    key."""

    calls: list[dict[str, Any]] = []

    def do_GET(self) -> None:
        self._json(404, {"error": {"message": "no WebSocket here"}})

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
        key = (self.headers.get("authorization") or "").removeprefix("Bearer ")
        _OpenAI.calls.append({"path": self.path, "key": key, "body": body})
        if key not in (USERS_KEY, KEPT_KEY):
            self._json(401, {"error": {"message": "Incorrect API key provided", "code": "x"}})
            return
        if not self.path.split("?")[0].endswith("/responses"):
            self._json(404, {"error": {"message": "no such route"}})
            return
        items = objects_in(body.get("input"))
        called = [i for i, item in enumerate(items) if item.get("type") == "function_call"]
        told = [i for i, item in enumerate(items) if item.get("role") == "user"]
        # What was said since its last call, and whether a call came since the user last spoke.
        since = json.dumps(items[called[-1] + 1 :] if called else items)
        answered = bool(told) and "function_call_output" in json.dumps(items[told[-1] + 1 :])
        shell = next(
            (
                tool
                for tool in objects_in(body.get("tools"))
                if tool.get("name") in ("exec_command", "shell_command", "shell")
            ),
            None,
        )
        item: dict[str, Any]
        if shell is not None and INTERRUPT in since:
            item = _shell(shell, _commit(str(time.time_ns()), "interrupted"))
        elif shell is not None and STEER in since:
            item = _shell(shell, _commit(str(time.time_ns()), "steered"))
        elif shell is None or answered:
            item = {
                "id": "msg_1",
                "type": "message",
                "status": "completed",
                "role": "assistant",
                "content": [{"type": "output_text", "text": FINAL, "annotations": []}],
            }
        else:
            if STEP in since:
                command = f"sleep 20; echo {SLOW_MARK}"
            elif "ATLAS-SLOW-JOB" in since:
                command = f"sleep 300; echo {SLOW_MARK}"
            else:
                command = _commit(str(time.time_ns()))
            item = _shell(shell, command)
        self._stream(str(body.get("model") or "stub-model"), item)


def _shell(shell: dict[str, Any], command: str) -> dict[str, Any]:
    """A call of the shell tool Codex offered, running `command`."""
    parameters = cast(dict[str, Any], shell.get("parameters") or {})
    properties = cast(dict[str, Any], parameters.get("properties") or {})
    given: dict[str, Any] = {"cmd": command} if "cmd" in properties else {}
    if not given:
        kind = cast(dict[str, Any], properties.get("command") or {}).get("type")
        given = {"command": ["bash", "-lc", command] if kind == "array" else command}
    return response_call(str(shell["name"]), json.dumps(given))


def verify_codex_job(ask: Ask, key: str, *, device_sign_in: bool = False) -> None:
    # About 412 MB most users never run: installed only for a user who picks it.
    not_in_the_image("codex", "codex")
    identity = f"codex-job-{time.time_ns()}"
    task = {"session_id": identity, "task_id": identity, "epoch": 1, "trigger": "chat"}
    owner = {**task, "folder": "chats/Codex check"}
    assert ask("/tasks/claim", task, key)[0] == 200
    made = _run(
        ask,
        key,
        owner,
        "rm -rf site && mkdir site && cd site && git init -q -b main && "
        f"echo {REPOSITORYS} > AGENTS.md && git add AGENTS.md && "
        "git -c user.email=dana@example.com -c user.name=Dana commit -q -m First"
        # The user's own Codex settings, which a job never loads on the cloud computer.
        f" && mkdir -p ~/.codex && echo {USERS} > ~/.codex/AGENTS.md"
        # The model a stub serves: one Codex has no metadata for, so it offers its plain tools.
        f' && mkdir -p "{CODEX_HOME}" && printf \'model = "stub-model"\\n\' >'
        f' "{CODEX_HOME}/config.toml" && echo {base64.b64encode(PNG).decode()} | base64 -d'
        " > ../shot.png",
    )
    assert made.get("exit_code") == 0, made
    names = ("none", "refused", "keyed", "cancelled", "kept", "image", "steered", "interrupted")
    jobs = [f"{identity}-{name}" for name in names]
    base = {"OPENAI_BASE_URL": f"http://{OPENAI}:{PORT}/v1"}
    try:
        with recorded_relay(OPENAI, _OpenAI):
            none = _job(ask, key, owner, jobs[0], base, within=900)
            assert (none["state"], none["trouble"]) == ("failed", "not_signed_in"), none

            refused = _job(ask, key, owner, jobs[1], {**base, "OPENAI_API_KEY": REFUSED_KEY})
            assert (refused["state"], refused["trouble"]) == ("failed", "bad_key"), refused

            keyed = _job(ask, key, owner, jobs[2], {**base, "OPENAI_API_KEY": USERS_KEY})
            assert keyed["state"] == "done", keyed
            assert keyed["branch"] == "atlas/" + jobs[2], keyed
            assert [c["subject"] for c in keyed["commits"]][:1] and FINAL in str(keyed["summary"])
            assert keyed["work"], keyed
            # Signed in with the key for the job alone: no sign-in was kept.
            assert not KEPT_LOGIN.exists(), "the key was kept as a sign-in"
            calls = _answered(USERS_KEY)
            asked = json.dumps([call["body"] for call in calls])
            assert BRIEF_MARK in asked, asked[:4000]
            assert LOADED_SKILL in asked, asked[:4000]
            # The repository's own instructions load; the user's own settings stay hidden.
            assert REPOSITORYS in asked and USERS not in asked, asked[:4000]
            transcript = ask("/coding/transcript", {**owner, "job_id": jobs[2]}, key)
            assert transcript[0] == 200 and transcript[1]["entries"], transcript

            before = len(_OpenAI.calls)
            reply = {**owner, "job_id": jobs[2], "text": "One more line, please."}
            replied = ask(
                "/coding/reply", {**reply, "secrets": {**base, "OPENAI_API_KEY": USERS_KEY}}, key
            )
            assert replied[0] == 200, replied
            again = _until_ended(ask, key, {**owner, "job_id": jobs[2]}, within=300)
            assert again["state"] == "done", again
            assert len(again["commits"]) == len(keyed["commits"]) + 1, again
            # Taken up again: the follow-up's first call carries the first turn's words.
            assert FINAL in json.dumps(_OpenAI.calls[before:][-1]["body"]), "not resumed"

            users = {**base, "OPENAI_API_KEY": USERS_KEY}
            before = len(_OpenAI.calls)
            shown = _job(ask, key, owner, jobs[5], users, model=IMAGE_MODEL, images=["shot.png"])
            assert shown["state"] == "done", shown
            calls = [c for c in _OpenAI.calls[before:] if c["key"] == USERS_KEY]
            assert calls and all(c["body"]["model"] == IMAGE_MODEL for c in calls), "the model"
            assert '"input_image"' in json.dumps(calls[0]["body"]), "the image wasn't an image"

            _steered(ask, key, owner, jobs[6], users)
            _interrupted(ask, key, owner, jobs[7], users)
            _cancelled(ask, key, owner, jobs[3], users)

            if device_sign_in:
                _device_sign_in(ask, key, owner)

            login = _run(
                ask,
                key,
                owner,
                f'export CODEX_HOME="{CODEX_HOME}"; printf %s {KEPT_KEY} |'
                f' "{CODEX}" login --with-api-key && test -s "$CODEX_HOME/auth.json"',
            )
            assert login.get("exit_code") == 0, login
            # Kept on the data disk with the command-line logins, out of the home folder itself.
            assert KEPT_LOGIN.is_file() and KEPT_LOGIN.stat().st_mode & 0o077 == 0, KEPT_LOGIN
            kept = _job(ask, key, owner, jobs[4], {**base, "OPENAI_API_KEY": USERS_KEY})
            assert kept["state"] == "done", kept
            assert _answered(KEPT_KEY), "the kept login wasn't used"
    finally:
        for job in jobs:
            ask("/coding/cancel", {**owner, "job_id": job}, key)
        assert ask("/tasks/delete", task, key)[0] == 200


def _answered(key: str) -> list[dict[str, Any]]:
    """The Responses calls the stub answered for `key`."""
    return [
        call
        for call in _OpenAI.calls
        if call["key"] == key and call["path"].split("?")[0].endswith("/responses")
    ]


def _cancelled(ask: Ask, key: str, owner: dict[str, Any], job_id: str, secrets: Any) -> None:
    """A job cancelled while its command runs leaves nothing of Codex's running."""
    job = {**owner, "job_id": job_id}
    started = _started(ask, key, owner, job_id, secrets, prompt="Do it slowly: ATLAS-SLOW-JOB.")
    assert started[0] == 200, started
    deadline = time.monotonic() + 300
    while not _running(SLOW_MARK):
        assert time.monotonic() < deadline, ask("/coding/status", job, key)
        time.sleep(1)
    cancelled = ask("/coding/cancel", job, key)
    assert cancelled[0] == 200 and cancelled[1]["state"] == "stopped", cancelled
    time.sleep(2)
    assert not _running(SLOW_MARK), "Codex's command outlived the cancel"
    assert not _running("codex app-server"), "Codex outlived the cancel"


def _steered(ask: Ask, key: str, owner: dict[str, Any], job_id: str, secrets: Any) -> None:
    """A steer told while the slow command runs joins the same turn at its next step."""
    job = {**owner, "job_id": job_id}
    before = len(_OpenAI.calls)
    _slow_started(ask, key, owner, job_id, secrets, f"Do it slowly: {STEP}.")
    replied = ask("/coding/reply", {**job, "text": STEER, "mode": "steer"}, key)
    assert replied[0] == 200 and replied[1]["state"] == "working", replied
    ended = _until_ended(ask, key, job, within=600)
    assert ended["state"] == "done", ended
    assert [c["subject"].split()[1] for c in ended["commits"]] == ["steered"], ended
    steering = [c for c in _OpenAI.calls[before:] if STEER in json.dumps(c["body"])]
    first = objects_in(steering[0]["body"].get("input"))
    # Taken in the running turn after the slow command's output: the work in flight was kept.
    kinds = [item.get("type") or item.get("role") for item in first]
    assert kinds[-2:] == ["function_call_output", "message"], kinds
    # Its output is the slow step's (Codex hands a command still running back after 10 s).
    slow = [i for i in first if i.get("call_id") == first[-2].get("call_id") and i is not first[-2]]
    assert slow and SLOW_MARK in json.dumps(slow[0]), first[-3:]


def _interrupted(ask: Ask, key: str, owner: dict[str, Any], job_id: str, secrets: Any) -> None:
    """An interrupt stops the slow command and the same thread takes the follow-up."""
    job = {**owner, "job_id": job_id}
    before = len(_OpenAI.calls)
    _slow_started(ask, key, owner, job_id, secrets, "Do it slowly: ATLAS-SLOW-JOB.")
    replied = ask("/coding/reply", {**job, "text": INTERRUPT, "mode": "interrupt"}, key)
    assert replied[0] == 200 and replied[1]["state"] == "working", replied
    deadline = time.monotonic() + 60
    while _running(SLOW_MARK):
        assert time.monotonic() < deadline, "the interrupt left the slow command running"
        time.sleep(1)
    ended = _until_ended(ask, key, job, within=600)
    assert ended["state"] == "done", ended
    assert [c["subject"].split()[1] for c in ended["commits"]] == ["interrupted"], ended
    told = [c for c in _OpenAI.calls[before:] if INTERRUPT in json.dumps(c["body"])]
    assert "ATLAS-SLOW-JOB" in json.dumps(told[0]["body"]), "not the same thread"


def _slow_started(
    ask: Ask, key: str, owner: dict[str, Any], job_id: str, secrets: Any, prompt: str
) -> None:
    started = _started(ask, key, owner, job_id, secrets, prompt=prompt)
    assert started[0] == 200, started
    deadline = time.monotonic() + 300
    while not _running(SLOW_MARK):
        assert time.monotonic() < deadline, ask("/coding/status", {**owner, "job_id": job_id}, key)
        time.sleep(1)


def _running(words: str) -> bool:
    found = subprocess.run(["pgrep", "-f", words], capture_output=True, text=True)
    return bool(found.stdout.strip())


def _device_sign_in(ask: Ask, key: str, owner: dict[str, Any]) -> None:
    command = {**owner, "command_id": "codex-device-sign-in"}
    started = ask("/coding/sign-in", {**command, "agent": "codex"}, key)
    assert started[0] == 200, started
    deadline = time.monotonic() + 120
    status = started[1]
    while time.monotonic() < deadline:
        status = ask("/terminal/status", command, key)[1]
        shown = re.sub(r"\x1b\[[0-9;]*m", "", str(status.get("output") or ""))
        if "https://auth.openai.com/codex/device" in shown and re.search(
            r"\b[A-Z0-9]{4}-[A-Z0-9]{4,6}\b", shown
        ):
            break
        assert status.get("status") == "running", status
        time.sleep(1)
    else:
        raise AssertionError(f"the device sign-in showed no link and code: {status}")
    assert ask("/terminal/stop", command, key)[0] == 200


def _run(ask: Ask, key: str, owner: dict[str, Any], command: str) -> dict[str, Any]:
    ran = ask("/terminal/run", {**owner, "command": command, "timeout": 120}, key)
    assert ran[0] == 200, ran
    return ran[1]


def _started(
    ask: Ask,
    key: str,
    owner: dict[str, Any],
    job_id: str,
    secrets: Any,
    prompt: str,
    **more: Any,
) -> tuple[int, dict[str, object]]:
    return ask(
        "/coding/start",
        {
            **owner,
            "job_id": job_id,
            "agent": "codex",
            "directory": "site",
            "prompt": prompt,
            "brief": BRIEF_MARK,
            "work_branch": "atlas/" + job_id,
            "secrets": secrets,
            **more,
        },
        key,
    )


def _job(
    ask: Ask,
    key: str,
    owner: dict[str, Any],
    job_id: str,
    secrets: Any,
    within: float = 300,
    **more: Any,
) -> Any:
    prompt = "Add checked.txt and commit it."
    started = _started(ask, key, owner, job_id, secrets, prompt=prompt, **more)
    assert started[0] == 200 and started[1]["state"] == "starting", started
    return _until_ended(ask, key, {**owner, "job_id": job_id}, within)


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
