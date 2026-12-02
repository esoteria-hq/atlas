"""Ask a real model to title each case's first message with Atlas's own title call and check it
names the questions and requests and leaves only greetings, thanks and tests unnamed.

    DEEPSEEK_API_KEY=sk-... PYTHONPATH=. uv run python evals/chat-titles/run.py [--model M]

with each model's own key (OPENAI_API_KEY for gpt-6-luna).

Paid (one tiny title call a case and model) and never part of scripts/check; the report goes to
results/."""

import asyncio
import importlib.util
import os
import tempfile
from pathlib import Path
from types import ModuleType
from typing import Any

from openai import AsyncOpenAI

from evals.runner import models, write_report

HERE = Path(__file__).parent

type Json = dict[str, Any]


def module(name: str) -> ModuleType:
    specification = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    assert specification and specification.loader
    loaded = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(loaded)
    return loaded


async def answer_to(opener: str, model: str, openai: AsyncOpenAI) -> str:
    """The model's raw answer to the title call for a chat opened with `opener`."""
    from atlas import config
    from atlas.harness.openai_transport import OpenAITransport
    from atlas.harness.titles import title_request

    transport = OpenAITransport(openai, model=model, profile="eval")
    effort = config.language_model().effort.title
    return (await transport.reply(title_request(opener, effort))).text


def run(model: str, openai: AsyncOpenAI) -> list[Json]:
    cases, scoring = module("cases"), module("scoring")
    return [
        scoring.scored(
            case.name, case.has_topic, asyncio.run(answer_to(case.opener, model, openai))
        )
        for case in cases.cases()
    ]


def main() -> None:
    os.environ["ATLAS_HOME"] = tempfile.mkdtemp(prefix="atlas-eval-")
    from atlas.harness.model_apis import api_of
    from atlas.harness.openai_transport import client_from_config

    for model in models(__doc__):
        openai = client_from_config(model)
        if openai is None:
            raise SystemExit(f"Set {api_of(model).key_name} to run {model}.")
        write_report(HERE, model, run(model, openai))


if __name__ == "__main__":
    main()
