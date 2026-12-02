"""Compress six made-up long sales sessions with a real model and check that each summary keeps
its planted facts word for word (.scratch/context-and-cache/spec.md, Summary quality evaluation).

    DEEPSEEK_API_KEY=sk-... PYTHONPATH=. uv run python evals/compression-summaries/run.py \
        [--model M]

with each model's own key (OPENAI_API_KEY for gpt-6-luna).

Paid (one summary call a case and model) and never part of scripts/check; the report goes to
results/."""

import asyncio
import importlib.util
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

from openai import AsyncOpenAI

from evals.runner import models, trial_switches, write_report

HERE = Path(__file__).parent
NOW = datetime(2026, 10, 15, 12, 0, tzinfo=UTC)

type Json = dict[str, Any]


def module(name: str) -> ModuleType:
    specification = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    assert specification and specification.loader
    loaded = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(loaded)
    return loaded


async def summary_of(case: Any, model: str, openai: AsyncOpenAI) -> str:
    """Compress the case's session in a throwaway profile with `model`; the summary written."""
    from atlas.harness.compression import Compressor
    from atlas.harness.openai_transport import OpenAITransport
    from atlas.store import frozen_prompts, sessions
    from atlas.store.db import connect

    connection = connect()
    try:
        session_id = f"eval-{model}-{case.name}"
        sessions.create_session(
            connection, session_id, source="chat", model=model, now=NOW.timestamp()
        )
        frozen_prompts.freeze_system_prompt(connection, session_id, "You are Atlas, a sales agent.")
        for message in case.messages:
            sessions.add_message(connection, session_id, message, now=NOW.timestamp())
        compressor = Compressor(
            connection,
            OpenAITransport(openai, model=model, profile="eval", database=connection),
            threshold_tokens=250_000,
            effort="high",
            clock=lambda: NOW,
            rebuild_prompt=lambda _: "You are Atlas, a sales agent.",
        )
        plan = compressor.plan(session_id, overflowed=True)
        assert plan is not None, f"{case.name}: nothing before the tail to summarize"
        await compressor.compress(session_id, plan)
        written = [
            stored.message.api_content or stored.message.content
            for stored in sessions.active_history(connection, session_id)
            if stored.message.summary
        ]
        return written[0] if written else ""
    finally:
        connection.close()


def run(model: str, openai: AsyncOpenAI) -> list[Json]:
    cases, scoring = module("cases"), module("scoring")
    return [
        scoring.scored(case.name, asyncio.run(summary_of(case, model, openai)), case.facts)
        for case in cases.cases()
    ]


def main() -> None:
    os.environ["ATLAS_HOME"] = tempfile.mkdtemp(prefix="atlas-eval-")
    if switches := trial_switches():
        # Imported here: atlas reads ATLAS_HOME when it is used, and the eval sets it first.
        from atlas import paths

        paths.config_file().write_text(switches)
    from atlas.harness.model_apis import api_of
    from atlas.harness.openai_transport import client_from_config

    for model in models(__doc__):
        openai = client_from_config(model)
        if openai is None:
            raise SystemExit(f"Set {api_of(model).key_name} to run {model}.")
        write_report(HERE, model, run(model, openai))


if __name__ == "__main__":
    main()
