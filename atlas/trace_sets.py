"""Test sets: real runs an Admin saves by name in the Langfuse Traces are copied to (a
dataset), and Reruns whole before a release (`rerun_run`), each from its own profile, its
results there as an experiment.

An item names its rep and run and holds the recorded answer, never more of the rep's words: the
Trace stays in the profile, so a Rerun reads it there, and an item from a session the rep deleted
is deleted with it (`trace_copy`). Saved items stay until someone removes them; experiment
copies expire after 90 days and follow their source session's deletion.
"""

import json
import sqlite3
import tempfile
import time
import uuid
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openai import AsyncOpenAI

from atlas import rerun_run
from atlas.integrations.langfuse import Langfuse
from atlas.proactive import trace_spans
from atlas.release import release
from atlas.store import run_marks, runs, trace_outbox, traces

type Json = dict[str, Any]
type OpenProfile = Callable[[str], AbstractContextManager[sqlite3.Connection]]


class NoSuchSet(Exception):
    """Langfuse has no test set of that name."""


@dataclass(frozen=True)
class Result:
    """One saved run Rerun: its answer then and now, and where it went another way, if it did."""

    profile: str
    run_id: str
    recorded: str
    answer: str
    diverged: rerun_run.Step | None


async def save(
    langfuse: Langfuse, database: sqlite3.Connection, run_id: str, *, test_set: str, profile: str
) -> None:
    """Save the run, of `profile`, in the test set (made if new); saved again, it stays one item.
    The run is marked `run_marks.TEST_SET`, so the start a whole Rerun reads stays as long as its
    work (`finished_work.START_KEEP_DAYS`). Raises rerun_run.NotRerunnable for a run there is no
    Trace of. The source database must
    permit lifecycle metadata writes, so deletion during a send can queue cleanup again."""
    run = runs.find(database, run_id)
    if run is None:
        raise rerun_run.NotRerunnable(f"There is no run {run_id}.")
    own = [call for call in traces.calls(database, run_id) if call.kind == "run"]
    try:
        await langfuse.save_dataset_item(
            {
                "id": f"{profile}-{run_id}",
                "datasetName": test_set,
                "sourceTraceId": run_id,
                "input": {"profile": profile, "run_id": run_id, "trigger": run.trigger},
                "expectedOutput": own[-1].output.text if own else "",
                "metadata": {"profile": profile, "session_id": run.session_id},
            }
        )
    finally:
        trace_outbox.after_run_export(database, run_id, run_id, at=None, now=time.time())  # noqa: TID251 - a developer command, stamped with real time
    if runs.find(database, run_id) is not None:
        run_marks.mark(database, run_id, run_marks.TEST_SET, 1, now=time.time(), comment=test_set)  # noqa: TID251 - a developer command, stamped with real time


async def rerun(
    langfuse: Langfuse,
    test_set: str,
    client: AsyncOpenAI,
    *,
    open_profile: OpenProfile,
    name: str,
) -> list[Result]:
    """Rerun every run of the set whole, each in its profile (`open_profile`), and record the
    results in Langfuse as the experiment `name`. Raises NoSuchSet."""
    dataset = await langfuse.dataset(test_set)
    if dataset is None:
        raise NoSuchSet(f"There is no test set {test_set}.")
    experiment = uuid.uuid4().hex
    results: list[Result] = []
    for item in await langfuse.dataset_items(test_set):
        profile, run_id = item["input"]["profile"], item["input"]["run_id"]
        started = time.time()  # noqa: TID251 - a developer command, stamped with real time
        with open_profile(profile) as database, tempfile.TemporaryDirectory() as scratch:
            again = await rerun_run.whole(database, run_id, client, home=Path(scratch) / "home")
            result = Result(profile, run_id, again.recorded_answer, again.answer, again.diverged)
            results.append(result)
            trace_id = uuid.uuid4().hex
            if trace_outbox.experiment(database, run_id, trace_id, now=started):
                try:
                    await langfuse.send_spans(
                        _experiment_item(
                            item,
                            result,
                            trace_id=trace_id,
                            experiment=experiment,
                            name=name,
                            dataset=dataset,
                            started=started,
                        )
                    )
                finally:
                    ended = time.time()  # noqa: TID251 - a developer command, stamped with real time
                    trace_outbox.after_run_export(database, run_id, trace_id, at=started, now=ended)
    return results


def _experiment_item(
    item: Json,
    result: Result,
    *,
    trace_id: str,
    experiment: str,
    name: str,
    dataset: Json,
    started: float,
) -> Json:
    """A Rerun of one item as Langfuse v4 reads an experiment's item: a trace of its own whose
    root span names the experiment, dataset and item."""
    root = trace_id[:16]
    said: dict[str, str] = {
        **trace_spans.Labels("rerun", release()).attributes(),
        "langfuse.user.id": result.profile,
        "langfuse.trace.name": f"rerun of {result.run_id}",
        "langfuse.observation.type": "agent",
        "langfuse.observation.input": json.dumps(item["input"]),
        "langfuse.observation.output": json.dumps(result.answer),
        "langfuse.experiment.id": experiment,
        "langfuse.experiment.name": name,
        "langfuse.experiment.dataset.id": str(dataset.get("id", "")),
        "langfuse.experiment.item.id": item["id"],
        "langfuse.experiment.item.root_observation_id": root,
        "langfuse.experiment.item.expected_output": json.dumps(item.get("expectedOutput")),
        "langfuse.observation.metadata.diverged": json.dumps(
            None
            if result.diverged is None
            else {"name": result.diverged.name, "arguments": result.diverged.arguments}
        ),
    }
    ended = time.time()  # noqa: TID251 - a developer command, stamped with real time
    return trace_spans.export(
        [trace_spans.span(trace_id, root, None, f"rerun of {result.run_id}", started, ended, said)],
        scope="atlas.test_sets",
    )
