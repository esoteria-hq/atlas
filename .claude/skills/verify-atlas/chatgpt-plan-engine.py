"""Disposable run on a ChatGPT plan with no real sign-in: the real `codex` program runs the chat and
makes the pictures, and only OpenAI is stood in for, by a server in this process that Codex is
pointed at (`_OpenAI`). A message asking for a picture is answered with a GenerateImage call, whose
outcome is said back. The stand-in draws the picture itself, marked as one, in the shape asked for.
Codex's sign-in is made up and lives in the run's profile, and anything it sends elsewhere meets a
dead proxy. Each request is logged to `stand-in-openai-calls.log` in the profile's home.

Codex is `codex` on the engine's PATH, else the program in `.verify/codex/` (in the Linux container,
`.verify/linux/codex/`):

    npm pack @openai/codex@0.172.0-linux-x64 && tar xzf openai-codex-*.tgz
    mkdir -p .verify/linux/codex
    cp package/vendor/*/bin/codex .verify/linux/codex/

`--sign-in <plan>` rewrites a run's made-up sign-in to another plan (`free`, `go`, `plus`, `pro`)
and ends; `restart engine` then has Atlas read it."""

import argparse
import base64
import io
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, override

import uvicorn
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from fixture_model import scripted_model  # beside this file, on the script's path

from atlas import config, paths
from atlas.api.app import create_app
from atlas.harness import codex_program, codex_subscription

type Json = dict[str, Any]

ROOT = Path(__file__).resolve().parents[3]

FOX = "A red fox's head on snow under a blue sky."
SIZES = {"1:1": (1024, 1024), "4:3": (1536, 1152), "3:4": (1152, 1536), "16:9": (1536, 864)}


def sign_in(codex_home: Path, plan: str) -> None:
    """A made-up ChatGPT sign-in on `plan`, which only the stand-in takes."""

    def part(value: Json) -> str:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")

    claims: Json = {
        "email": "rowan@example.com",
        "exp": 4102444800,
        "https://api.openai.com/auth": {
            "chatgpt_plan_type": plan,
            "chatgpt_user_id": "user-stand-in",
            "chatgpt_account_id": "account-stand-in",
        },
    }
    made_up = f"{part({'alg': 'none', 'typ': 'JWT'})}.{part(claims)}.{part({'stand': 'in'})}"
    tokens = {"id_token": made_up, "access_token": made_up, "refresh_token": "stand-in"}
    kept = {
        "auth_mode": "chatgpt",
        "tokens": {**tokens, "account_id": "account-stand-in"},
        "last_refresh": "2026-12-22T00:00:00Z",
    }
    (codex_home / "auth.json").write_text(json.dumps(kept))


def _point_at_the_stand_in(codex_home: Path, address: str) -> None:
    (codex_home / "config.toml").write_text(
        f'''model_provider = "stand-in"
chatgpt_base_url = "{address}"
cli_auth_credentials_store = "file"
[features]
enable_request_compression = false
[model_providers.stand-in]
name = "OpenAI"
base_url = "{address}/api/codex"
wire_api = "responses"
supports_websockets = false
requires_openai_auth = true
'''
    )


def _picture(prompt: str) -> bytes:
    ratio = next((each for each in SIZES if each in prompt), "1:1")
    width, height = SIZES[ratio]
    drawn = Image.new("RGB", (width, height), "#9cc4e4")
    pen = ImageDraw.Draw(drawn)
    pen.rectangle((0, height * 0.7, width, height), fill="#f4f7fb")
    x, y, r = width / 2, height * 0.52, height * 0.22
    for side in (-1, 1):
        ear = [(x + side * r, y - r * 0.3), (x + side * r * 0.9, y - r * 1.5), (x, y - r * 0.8)]
        pen.polygon(ear, fill="#c8501e")
    pen.polygon(
        [(x - r * 1.2, y - r * 0.5), (x + r * 1.2, y - r * 0.5), (x, y + r)], fill="#e0662b"
    )
    pen.polygon([(x - r * 0.6, y + r * 0.1), (x + r * 0.6, y + r * 0.1), (x, y + r)], fill="#fff")
    for side in (-1, 0, 1):
        at = (x + side * r * 0.45, y + (r * 0.92 if side == 0 else -r * 0.1))
        pen.ellipse((at[0] - 14, at[1] - 14, at[0] + 14, at[1] + 14), fill="#1d1a22")
    pen.text((24, height - 40), f"Stand-in picture, {ratio}", fill="#5b6472", font_size=24)
    made = io.BytesIO()
    drawn.save(made, format="PNG")
    return made.getvalue()


def _call(name: str, arguments: Json, call_id: str, namespace: str | None = None) -> Json:
    item: Json = {"type": "function_call", "call_id": call_id, "name": name}
    return {
        **item,
        "arguments": json.dumps(arguments),
        **({"namespace": namespace} if namespace else {}),
    }


def _reply(body: Json) -> Json:
    """What the model does next: makes the picture a picture's own Codex was asked for; in a chat,
    asks Atlas for one and says how it went; else a line of words."""
    offered = {str(tool.get("name")) for tool in body.get("tools") or []}
    turn: list[Json] = [
        each
        for each in body.get("input") or []
        if each.get("role") == "user" or each.get("type") == "function_call_output"
    ]
    last: Json = turn[-1] if turn else {}
    if "image_gen" in offered and last.get("role") == "user":
        return _makes(json.loads(_words(last)))
    if "SendToUser" in offered:
        return _chats(last)
    text = [{"type": "output_text", "text": "Red fox picture"}]
    return {"type": "message", "role": "assistant", "id": "words-1", "content": text}


def _words(item: Json) -> str:
    parts = item.get("content") or []
    return "".join(str(part.get("text") or "") for part in parts if isinstance(part, dict))


def _makes(asked: Json) -> Json:
    making: Json = {"prompt": f"{asked['description']} Aspect ratio {asked['shape']}."}
    if given := asked.get("reference_pictures"):
        making["referenced_image_paths"] = given
    return _call("imagegen", making, "make-1", "image_gen")


def _chats(last: Json) -> Json:
    if last.get("type") == "function_call_output":
        outcome = json.dumps(last.get("output"))
        said = "Here is your picture." if "shows in the chat" in outcome else outcome
        return _call("SendToUser", {"content": said, "end_turn": True}, "said-2")
    if "picture" in _words(last).lower():
        wide = {
            "description": FOX,
            "filename": "red-fox",
            "aspect_ratio": "16:9",
            "like_a_photo": True,
        }
        make = {"namespace": "atlas", "toolName": "GenerateImage", "arguments": wide}
        return _call("CallDynamicTool", make, "picture-1")
    return _call("SendToUser", {"content": "Hello.", "end_turn": True}, "said-1")


class _OpenAI(BaseHTTPRequestHandler):
    log: Path

    @override
    def log_message(self, format: str, *args: Any) -> None:
        pass

    def _send(self, body: bytes, kind: str = "application/json", status: int = 200) -> None:
        self.send_response(status)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        account = {
            "id": "account-stand-in",
            "workspace_backend_origin": "https://chatgpt.com",
            "account_routing_override": "NO_CONSTRAINT",
        }
        known = self.path.endswith("/accounts/check")
        self._send(json.dumps({"accounts": [account]} if known else {}).encode())

    def do_POST(self) -> None:
        raw = self.rfile.read(int(self.headers.get("content-length") or 0))
        if self.path.endswith("/responses"):
            body = json.loads(raw)
            tools = [str(tool.get("name")) for tool in body.get("tools") or []]
            self._note(f"model call, offered {len(tools)} tools: {', '.join(tools[:4])}")
            self._send(_events(_reply(body)), "text/event-stream")
        elif "/images/" in self.path:
            asked = json.loads(raw)
            pictures = len(asked.get("images") or [])
            self._note(f"{self.path} {asked['model']} from {pictures} pictures: {asked['prompt']}")
            made = base64.b64encode(_picture(asked["prompt"])).decode()
            self._send(json.dumps({"created": 1, "data": [{"b64_json": made}]}).encode())
        else:
            self._send(b"{}")

    def _note(self, line: str) -> None:
        with self.log.open("a") as log:
            log.write(line + "\n")


def _events(item: Json) -> bytes:
    usage = {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}
    events: list[Json] = [
        {"type": "response.created", "response": {"id": "resp-1"}},
        {"type": "response.output_item.done", "item": item},
        {"type": "response.completed", "response": {"id": "resp-1", "usage": usage}},
    ]
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()


def _codex_folder() -> Path:
    if found := codex_subscription.users_codex():
        return found.parent
    for shared in (Path("/verify-shared/codex"), ROOT / ".verify" / "codex"):
        if (shared / "codex").is_file():
            return shared
    raise SystemExit(f"No Codex here. {__doc__}")


def app_factory():
    home = paths.atlas_home().resolve()
    if home.name != "home" or home.parent.parent != ROOT / ".verify":
        raise ValueError("This fixture requires a disposable verify-atlas profile.")
    codex_home = home / "stand-in-codex-home"
    if not codex_home.exists():
        codex_home.mkdir()
        sign_in(codex_home, "plus")
    _OpenAI.log = home / "stand-in-openai-calls.log"
    server = ThreadingHTTPServer(("127.0.0.1", 0), _OpenAI)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    _point_at_the_stand_in(codex_home, f"http://127.0.0.1:{server.server_port}")
    os.environ["PATH"] = f"{_codex_folder()}:{os.environ['PATH']}"
    os.environ["CODEX_HOME"] = str(codex_home)
    os.environ["HTTPS_PROXY"] = "http://127.0.0.1:9"
    os.environ["NO_PROXY"] = "127.0.0.1,localhost"
    os.environ.pop("OPENAI_API_KEY", None)
    config.save_line("model", "chatgpt-subscription")
    print(f"Codex for this run: {_codex_folder()}, proven with {codex_program.KNOWN_GOOD}")
    return create_app(
        openai=scripted_model().client(),
        learn_your_voice=False,
        run_briefs=False,
        own_work={"page_changes"},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int)
    parser.add_argument("--sign-in")
    args = parser.parse_args()
    if args.sign_in:
        sign_in(paths.atlas_home() / "stand-in-codex-home", args.sign_in)
    else:
        uvicorn.run(app_factory(), host="127.0.0.1", port=args.port, access_log=False)
