"""Disposable run whose user has a Claude plan and a ChatGPT plan: both programs are asked how much
of each is used, either can be put at its limit, and chats and Atlas Code carry on with the
other. The real `codex` runs, with OpenAI stood in for as in `chatgpt-plan-engine.py`, which
says how to put it in place. `claude` is a stand-in that says the made-up account and figures;
its turns are scripted, or with `live` go to the real Claude Code on this computer, on the plan
signed in there.

What each plan says is in the profile's `two-plans.json`, read at every ask. Change it with

    uv run python .claude/skills/verify-atlas/two-plans-engine.py --set chatgpt.limited=true

Keys: `claude.used` and `chatgpt.used` (`[5-hour, weekly]`), `.limited`, `.limited_for` (at its
limit for that many seconds, then back by itself), and `claude.live`."""

import argparse
import importlib.util
import json
import os
import re
import shutil
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any, override

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from fixture_model import scripted_model  # beside this file, on the script's path

from atlas import paths
from atlas.api.app import create_app
from atlas.store import model_keys
from atlas.store import subscription_waterfall as waterfall
from atlas.store.db import connect

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
spec = importlib.util.spec_from_file_location("chatgpt_plan", HERE / "chatgpt-plan-engine.py")
assert spec is not None and spec.loader is not None
chatgpt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(chatgpt)

type Json = dict[str, Any]

STATE = "two-plans.json"
START: Json = {
    "claude": {"used": [12, 54], "limited": False, "back_at": None, "live": False},
    "chatgpt": {"used": [6, 31], "limited": False, "back_at": None},
}
FIVE_HOURS, WEEK = 5 * 60 * 60, 7 * 24 * 60 * 60
CLAUDE = '''#!{python}
"""Claude Code as Atlas asks for it, with a made-up account (two-plans-engine.py)."""
import json, os, re, sys, time
from datetime import UTC, datetime

argv = sys.argv[1:]
def now_says():
    """The plan as it stands at each ask: one process answers a whole chat."""
    with open({state!r}) as kept:
        says, now = json.load(kept)["claude"], int(time.time())
    back = says["back_at"]
    if back and now >= back:
        says.update(limited=False, used=[0, says["used"][1]])
        back = None
    return says, [back or now + 3 * 60 * 60, now + 3 * 24 * 60 * 60]


said, resets = now_says()


def out(each):
    print(json.dumps(each), flush=True)


def limits():
    ends = [datetime.fromtimestamp(at, UTC).isoformat() for at in resets]
    five, week = said["used"]
    return {{
        "five_hour": {{"utilization": five, "resets_at": ends[0]}},
        "seven_day": {{"utilization": week, "resets_at": ends[1]}},
    }}


def answer(told):
    said, resets = now_says()
    started = {{"type": "system", "subtype": "init", "session_id": "claude-1"}}
    out({{**started, "model": "claude-opus-5-5"}})
    if said["limited"]:
        info = {{"status": "rejected", "resetsAt": resets[0], "rateLimitType": "five_hour"}}
        event = {{"type": "rate_limit_event", "rate_limit_info": info}}
        out({{**event, "uuid": "u", "session_id": "claude-1"}})
        words, error = "You've hit your session limit", {{"error": "rate_limit"}}
    else:
        first = re.search(r"<user>\\n(.*?)\\n", told)
        words, error = "Claude here. You first asked: " + (first[1] if first else told), {{}}
    message = {{"role": "assistant", "model": "claude-opus-5-5", "id": "m1",
               "content": [{{"type": "text", "text": words}}]}}
    out({{"type": "assistant", "message": message, "parent_tool_use_id": None,
         "session_id": "claude-1", "uuid": "u", **error}})
    out({{"type": "result", "subtype": "success", "is_error": bool(error), "result": words,
         "session_id": "claude-1", "duration_ms": 1, "duration_api_ms": 1, "num_turns": 1}})


if argv[:2] == ["auth", "status"]:
    out({{"loggedIn": True, "authMethod": "claude.ai", "email": "rowan@example.com",
         "subscriptionType": "max", "planTier": "max_5x"}})
elif argv[:1] == ["--version"]:
    print("2.1.333 (Claude Code)")
elif argv[:2] == ["-p", "--input-format"]:
    asked = json.loads(sys.stdin.readline())
    reply = {{"subtype": "success", "request_id": asked["request_id"],
             "response": {{"rate_limits": limits()}}}}
    out({{"type": "control_response", "response": reply}})
elif said["live"] and not said["limited"]:
    os.execv({real!r}, [{real!r}, *argv])
elif argv[:1] == ["-p"]:
    answer(sys.stdin.read())
    sys.exit(1 if said["limited"] else 0)
else:
    for line in sys.stdin:
        asked = json.loads(line)
        if asked["type"] == "control_request":
            out({{"type": "control_response", "response":
                 {{"subtype": "success", "request_id": asked["request_id"], "response": {{}}}}}})
        elif asked["type"] == "user":
            content = asked["message"]["content"]
            told = content if isinstance(content, str) else "".join(
                each.get("text", "") for each in content)
            answer(told)
'''


def _state() -> Json:
    return json.loads((paths.atlas_home() / STATE).read_text())


def _chatgpt() -> Json:
    """What the ChatGPT plan says now: past `back_at`, it is no longer at its limit."""
    said = _state()["chatgpt"]
    if said["back_at"] and time.time() >= said["back_at"]:
        said.update(limited=False, used=[0, said["used"][1]], back_at=None)
    return said


class _OpenAI(chatgpt._OpenAI):
    """OpenAI for a Codex signed in to a plan with limits: what is used of it, and a refusal once it
    is at one."""

    @override
    def do_GET(self) -> None:
        if not self.path.endswith("/usage"):
            super().do_GET()
            return
        said, now = _chatgpt(), int(time.time())
        five, week = said["used"]

        def window(used: float, lasts: int) -> Json:
            back = said["back_at"] if lasts == FIVE_HOURS else None
            left = back - now if back else lasts // 2
            return {
                "used_percent": used,
                "limit_window_seconds": lasts,
                "reset_after_seconds": left,
                "reset_at": now + left,
            }

        limit = {
            "allowed": True,
            "limit_reached": max(five, week) >= 100,
            "primary_window": window(five, FIVE_HOURS),
            "secondary_window": window(week, WEEK),
        }
        self._send(json.dumps({"plan_type": "plus", "rate_limit": limit}).encode())

    @override
    def do_POST(self) -> None:
        if not self.path.endswith("/responses"):
            super().do_POST()
            return
        body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)))
        if (said := _chatgpt())["limited"]:
            self._note("refused at its limit")
            resets = said["back_at"] or int(time.time()) + FIVE_HOURS // 2
            error = {"type": "usage_limit_reached", "plan_type": "plus", "resets_at": resets}
            self._send(json.dumps({"error": error}).encode(), status=429)
            return
        told = "\n".join(
            chatgpt._words(each) for each in body.get("input") or [] if each.get("role") == "user"
        )
        self._note(f"told: {json.dumps(told[-4000:])}")
        first = re.search(r"<user>\n(.*?)\n", told)
        words = f"ChatGPT here. You first asked: {first[1] if first else told.strip()[-200:]}"
        text = [{"type": "output_text", "text": words}]
        item = {"type": "message", "role": "assistant", "id": "words-1", "content": text}
        self._send(chatgpt._events(item), "text/event-stream")


def _choose_both() -> None:
    now = time.time()
    database = connect()
    try:
        if model_keys.subscription(database) is None:
            model_keys.choose_subscription(database, "claude", now=now)
            backup = waterfall.SubscriptionSpec("chatgpt", version="0.172.0")
            waterfall.save_backup(database, backup, now=now)
    finally:
        database.close()


def app_factory():
    home = paths.atlas_home().resolve()
    if home.name != "home" or home.parent.parent != ROOT / ".verify":
        raise ValueError("This fixture requires a disposable verify-atlas profile.")
    if not (home / STATE).exists():
        (home / STATE).write_text(json.dumps(START))
    programs = home / "stand-in-bin"
    programs.mkdir(exist_ok=True)
    real = shutil.which("claude") or "/no/claude/here"
    claude = programs / "claude"
    if Path(real).resolve() != claude.resolve():
        body = CLAUDE.format(python=sys.executable, state=str(home / STATE), real=real)
        claude.write_text(body)
        claude.chmod(0o755)
    codex_home = home / "stand-in-codex-home"
    if not codex_home.exists():
        codex_home.mkdir()
        chatgpt.sign_in(codex_home, "plus")
    _OpenAI.log = home / "stand-in-openai-calls.log"
    server = ThreadingHTTPServer(("127.0.0.1", 0), _OpenAI)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    chatgpt._point_at_the_stand_in(codex_home, f"http://127.0.0.1:{server.server_port}")
    # Atlas Code starts a program with the user's own environment, which names no CODEX_HOME.
    codex = programs / "codex"
    if not codex.exists():
        real_codex = chatgpt._codex_folder() / "codex"
        codex.write_text(
            f"#!/bin/sh\nexport CODEX_HOME='{codex_home}' NO_PROXY=127.0.0.1\n"
            f"exec '{real_codex}' \"$@\"\n"
        )
        codex.chmod(0o755)
    os.environ["PATH"] = f"{programs}:{os.environ['PATH']}"
    os.environ["CODEX_HOME"] = str(codex_home)
    os.environ["NO_PROXY"] = "127.0.0.1,localhost"
    os.environ.pop("OPENAI_API_KEY", None)
    _choose_both()
    return create_app(
        openai=scripted_model().client(),
        learn_your_voice=False,
        run_briefs=False,
        own_work={"page_changes"},
    )


def change(setting: str) -> None:
    """`plan.key=value` in the run's state, the value as JSON."""
    where, _, value = setting.partition("=")
    plan, _, key = where.partition(".")
    state = _state()
    if plan not in state or key not in {*state[plan], "limited_for"}:
        raise SystemExit(f"No {where!r}. {__doc__}")
    if key == "limited_for":
        week = state[plan]["used"][1]
        back_at = int(time.time()) + json.loads(value)
        state[plan].update(limited=True, used=[100, week], back_at=back_at)
    else:
        state[plan][key] = json.loads(value)
    (paths.atlas_home() / STATE).write_text(json.dumps(state))
    print(json.dumps(state))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int)
    parser.add_argument("--set", action="append", default=[])
    args = parser.parse_args()
    if args.set:
        for each in args.set:
            change(each)
    else:
        uvicorn.run(app_factory(), host="127.0.0.1", port=args.port, access_log=False)
