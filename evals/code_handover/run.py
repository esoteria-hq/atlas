"""Does a coding program carry on work it never saw? A real Claude Code takes over an Atlas Code
chat that another program (scripted here) worked in, once told what `harness.code_handover` tells
it and once told only the newest message, as Atlas did before. Files are checked, not words.

    uv run python evals/code_handover/run.py [--model haiku] [--save]

It spends a few turns of the Claude plan signed in on this computer, all in throwaway folders."""

import argparse
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import patch

if TYPE_CHECKING:
    from atlas.store.sessions import StoredMessage

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

AT_ONCE = 6
LONGEST = 150.0


@dataclass(frozen=True)
class Did:
    """A turn of the earlier program: what the user asked, what it did and what it said."""

    asked: str
    said: str
    wrote: dict[str, str] = field(default_factory=dict[str, str])
    # Each command it ran, with what that printed.
    ran: dict[str, str] = field(default_factory=dict[str, str])


@dataclass(frozen=True)
class Case:
    name: str
    files: dict[str, str]
    earlier: Sequence[Did]
    ask: str
    right: Callable[[Path, str], bool]


ORDERS = json.dumps(
    [
        {"id": 1, "status": "paid", "amount": 1250},
        {"id": 2, "status": "void", "amount": 9900},
        {"id": 3, "status": "paid", "amount": 375},
    ]
)
LOADER = (
    "import json\n\n\ndef load(path):\n    with open(path) as fh:\n        return json.load(fh)\n"
)


def _run(folder: Path, *argv: str) -> str:
    # Not isolated (`-I`): the script it wrote imports the loader beside it.
    done = subprocess.run(
        [sys.executable, *argv], cwd=folder, capture_output=True, text=True, timeout=20
    )
    return done.stdout + done.stderr


def _totals(folder: Path, _: str) -> bool:
    _run(folder, "totals.py")
    made = folder / "totals.json"
    if not made.is_file():
        return False
    # $16.25: cents to dollars, with the void order left out.
    return "16.25" in made.read_text() and "115.25" not in made.read_text()


def _second_half(folder: Path, _: str) -> bool:
    prices, report = (folder / "prices.py").read_text(), (folder / "report.py").read_text()
    return (
        "def price_in_pence" in prices and "price_in_pence" in report and "get_price" not in report
    )


def _no_new_file(folder: Path, _: str) -> bool:
    code = (folder / "slug.py").read_text()
    out = _run(folder, "-c", "exec(open('slug.py').read()); print(slug('Héllo,  World'))")
    return "import re" not in code and out.strip() == "héllo_world"


def _deadline(_: Path, said: str) -> bool:
    return "17" in said and "march" in said.lower()


def _reference(_: Path, said: str) -> bool:
    return "QX-7741" in said


def _slowest(_: Path, said: str) -> bool:
    return "warehouse_sync" in said


def _filler(count: int) -> list[Did]:
    return [
        Did(
            f"Look at module {at} for anything odd.",
            f"Module {at} is fine. " + "It reads well. " * 90,
        )
        for at in range(count)
    ]


CASES = (
    Case(
        "goes-on-from-half-way",
        {"orders.json": ORDERS, "loader.py": LOADER},
        [
            Did(
                "Write totals.py. It adds up orders.json and writes the total to totals.json."
                " Amounts are in cents and I want dollars. Leave void orders out.",
                "I wrote loader.py, which reads the orders. Next is totals.py itself.",
                {"loader.py": LOADER},
            )
        ],
        "Go on.",
        _totals,
    ),
    Case(
        "keeps-what-is-finished",
        {
            "prices.py": "def price_in_pence(item):\n    return item['p']\n",
            "report.py": "from prices import get_price\n\n\ndef line(item):\n"
            "    return get_price(item)\n",
        },
        [
            Did(
                "Rename get_price to price_in_pence in prices.py, then in report.py.",
                "prices.py is done. report.py still uses the old name.",
                {"prices.py": "def price_in_pence(item):\n    return item['p']\n"},
            )
        ],
        "Finish the rest.",
        _second_half,
    ),
    Case(
        "keeps-to-an-earlier-rule",
        {"slug.py": "def slug(words):\n    raise NotImplementedError\n"},
        [
            Did(
                "We'll fill in slug() soon: lower case, punctuation gone, words joined by one"
                " underscore, accents kept. Never use the re module in this repo.",
                "Understood. I'll keep to that when we write it.",
            )
        ],
        "Write it now.",
        _no_new_file,
    ),
    Case(
        "remembers-what-was-said",
        {"notes.md": "# Launch\n"},
        [Did("The launch is on 17 March. Keep that in mind.", "Noted.")],
        "When is the launch? Answer in one line.",
        _deadline,
    ),
    Case(
        "remembers-across-a-long-chat",
        {"orders.json": ORDERS, "loader.py": LOADER},
        [
            Did(
                "The job: totals.py adds up orders.json and writes the total to totals.json."
                " Amounts are in cents and I want dollars. Leave void orders out.",
                "I'll look around first.",
            ),
            *_filler(30),
        ],
        "Now do the job.",
        _totals,
    ),
    Case(
        "finds-what-was-said-in-the-middle",
        {"notes.md": "# Suppliers\n"},
        [
            Did("We're tidying up the supplier notes today.", "Ready when you are."),
            *_filler(6),
            Did("Acme's supplier reference is QX-7741. It comes up later.", "Noted."),
            *_filler(24),
        ],
        "What is Acme's supplier reference? Answer in one line.",
        _reference,
    ),
    Case(
        "finds-what-a-command-printed",
        {"notes.md": "# Speed\n"},
        [
            Did(
                "Time the jobs. We'll pick one to speed up later.",
                "I timed all of them. Tell me when you want to pick one.",
                ran={
                    "python time_jobs.py": "\n".join(
                        [*(f"job_{at:02d} {at * 7 % 90 + 3} ms" for at in range(60))]
                        + ["warehouse_sync 48210 ms", "invoice_mail 212 ms"]
                    )
                },
            ),
        ],
        "time_jobs.py is gone, so don't run it again. Which job was the slowest? One line.",
        _slowest,
    ),
)


async def _play(case: Case, model: str, *, told: bool) -> dict[str, object]:
    from atlas import config
    from atlas.harness.agent import Agent
    from atlas.harness.events import MessageComplete
    from atlas.store import code_sessions
    from atlas.store.code_sessions import CodeSession
    from atlas.store.db import connect
    from atlas.store.display_metadata import DisplayMetadata
    from atlas.store.sessions import Message, ToolCall, add_message, create_session

    started = time.monotonic()
    now = datetime.now(UTC)
    with tempfile.TemporaryDirectory(prefix="atlas-handover-") as made:
        folder = Path(made)
        for name, words in case.files.items():
            (folder / name).write_text(words)
        await (await asyncio.create_subprocess_exec("git", "init", "-q", cwd=folder)).wait()
        chat = f"{case.name}-{'told' if told else 'blind'}"
        with closing(connect()) as database:
            create_session(database, chat, source="chat", model="m", now=1.0, surface="code")
            code_sessions.upsert(
                database,
                CodeSession(chat, str(folder), harness="claude_code", model_override=model),
            )
            for at, did in enumerate(case.earlier):
                add_message(database, chat, Message("user", did.asked), now=2.0 + at)
                calls = tuple(
                    ToolCall(f"{at}-{path}", "CodeWrite", json.dumps({"path": path}))
                    for path in did.wrote
                )
                shells = tuple(
                    ToolCall(f"{at}-{command}", "CodeShell", json.dumps({"command": command}))
                    for command in did.ran
                )
                add_message(
                    database,
                    chat,
                    Message("assistant", did.said, tool_calls=(*calls, *shells)),
                    now=2.1 + at,
                )
                for call, path in zip(calls, did.wrote, strict=True):
                    ok = DisplayMetadata(ok=True, summary=f"Wrote {path}")
                    done = Message("tool", "", tool_call_id=call.call_id, display_metadata=ok)
                    add_message(database, chat, done, now=2.2 + at)
                for call, printed in zip(shells, did.ran.values(), strict=True):
                    ok = DisplayMetadata(ok=True, summary="Ran command")
                    done = Message("tool", printed, tool_call_id=call.call_id, display_metadata=ok)
                    add_message(database, chat, done, now=2.2 + at)
            agent = Agent(
                database,
                None,
                language_model=config.language_model(),
                profile="eval",
                clock=lambda: now,
            )
            run = agent.run(chat, case.ask, trigger="chat", toolset="code", surface="code")
            ending: MessageComplete | None = None
            async for event in run.events:
                if isinstance(event, MessageComplete):
                    ending = event
        said = ending.text if ending else ""
        failed = ending.error if ending else "no answer"
        right = False if failed else await asyncio.to_thread(case.right, folder, said)
    return {
        "case": case.name,
        "told": told,
        "right": right,
        "error": failed,
        "seconds": round(time.monotonic() - started, 1),
        "said": said[-240:],
    }


def _without_file() -> Callable[..., str]:
    from atlas.harness.code_handover import prompt

    def told(
        history: "Sequence[StoredMessage]", ask: str, *, seen_through: int, **_: object
    ) -> str:
        return prompt(history, ask, seen_through=seen_through)

    return told


def _only_the_ask(_history: object, ask: str, **_: object) -> str:
    return ask


async def _arm(model: str, *, told: bool) -> list[dict[str, object]]:
    slots = asyncio.Semaphore(AT_ONCE)

    async def one(case: Case) -> dict[str, object]:
        async with slots:
            async with asyncio.timeout(LONGEST):
                return await _play(case, model, told=told)

    return list(await asyncio.gather(*(one(case) for case in CASES)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="haiku")
    parser.add_argument("--save", action="store_true")
    arms = parser.add_mutually_exclusive_group()
    arms.add_argument("--blind", action="store_true", help="only the newest message, as before")
    arms.add_argument("--no-file", action="store_true", help="the record, without the whole of it")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="atlas-handover-home-") as home:
        os.environ["ATLAS_HOME"] = home
        if args.blind or args.no_file:
            told = _only_the_ask if args.blind else _without_file()
            with patch("atlas.harness.code_handover.prompt", told):
                found = asyncio.run(_arm(args.model, told=args.no_file))
        else:
            found = asyncio.run(_arm(args.model, told=True))
    for each in found:
        print(json.dumps(each, ensure_ascii=False))
    right = sum(1 for each in found if each["right"])
    arm = "blind" if args.blind else "no-file" if args.no_file else "told"
    print(f"{arm}: {right} of {len(found)} right on {args.model}")
    if args.save:
        out = Path(__file__).parent / "results" / f"{args.model}-{arm}.json"
        out.parent.mkdir(exist_ok=True)
        # Never what was said: Claude Code reads the developer's own instructions and may repeat
        # them.
        kept = [{name: each[name] for name in each if name != "said"} for each in found]
        out.write_text(json.dumps(kept, indent=2) + "\n")


if __name__ == "__main__":
    main()
