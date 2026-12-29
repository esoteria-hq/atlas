"""Atlas's own AskUserQuestion over MCP on stdin and stdout, with its real words and its real
checks: each call is appended to the file named first, with what the engine said to it."""

import json
import sys
from pathlib import Path
from typing import Any, cast

import atlas.tools
from atlas.store.question_steps import questions_asked
from atlas.tools.ask_user_question import ASKED, SCHEMA, refused_suggestion

assert atlas.tools


def _answer(arguments: dict[str, Any]) -> str:
    if questions_asked(arguments) is None:
        return "Ask 1 to 3 short questions, each with 2 to 4 short one-line options."
    return refused_suggestion(arguments) or ASKED


def main(calls: Path) -> None:
    for line in sys.stdin:
        request = cast(dict[str, Any], json.loads(line))
        method = request.get("method")
        params = cast(dict[str, Any], request.get("params") or {})
        if "id" not in request:
            continue
        result: dict[str, Any] = {}
        if method == "initialize":
            result = {
                "protocolVersion": params.get("protocolVersion"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "atlas", "version": "1"},
            }
        elif method == "tools/list":
            result = {
                "tools": [
                    {
                        "name": "AskUserQuestion",
                        "description": SCHEMA["description"],
                        "inputSchema": SCHEMA["parameters"],
                    }
                ]
            }
        elif method == "tools/call":
            arguments = cast(dict[str, Any], params["arguments"])
            said = _answer(arguments)
            with calls.open("a") as kept:
                kept.write(json.dumps({"arguments": arguments, "said": said}) + "\n")
            result = {"content": [{"type": "text", "text": said}], "isError": said != ASKED}
        print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}), flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
