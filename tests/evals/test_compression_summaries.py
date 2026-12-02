"""The compression-summary eval: its scorer names each planted fact a summary lost, and a run
compresses a made-up session through Atlas's Compressor, here on the fake OpenAI."""

import asyncio
import importlib.util
from pathlib import Path
from typing import Any

from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_compression_call

HERE = Path(__file__).parents[2] / "evals" / "compression-summaries"


def module(name: str) -> Any:
    specification = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    assert specification and specification.loader
    loaded = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(loaded)
    return loaded


def test_the_scorer_names_each_fact_the_summary_lost_whatever_its_case() -> None:
    scored = module("scoring").scored(
        "email-thread",
        "Priya (PRIYA.RAO@acme-logistics.com) offered $48,500.",
        ["priya.rao@acme-logistics.com", "$48,500", "2026-11-03"],
    )

    assert scored == {
        "case": "email-thread",
        "passed": False,
        "lost": ["2026-11-03"],
        "summary_chars": 53,
    }


def test_every_case_plants_its_facts_in_the_part_compression_summarizes() -> None:
    for case in module("cases").cases():
        older = " ".join(message.content for message in case.messages[:-12])
        assert all(fact in older for fact in case.facts), case.name


def test_a_run_compresses_the_case_and_reads_back_the_summary_written(
    fake_openai: FakeOpenAI,
) -> None:
    [case, *_] = module("cases").cases()
    fake_openai.reply(
        "Priya (priya.rao@acme-logistics.com) offers $48,500 if the pilot starts 2026-11-03; "
        "the rep said: don't send it.",
        when=is_compression_call,
    )

    summary = asyncio.run(module("run").summary_of(case, "gpt-6-luna", fake_openai.client()))

    assert module("scoring").scored(case.name, summary, case.facts)["passed"] is True
