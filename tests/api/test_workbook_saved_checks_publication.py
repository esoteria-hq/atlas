"""A spreadsheet published from the cloud computer has its saved formula values compared with an
independent recalculation, its bytes kept as they are, and is certified neither when the
recalculation is unavailable."""

import base64
from pathlib import Path

import pytest

from atlas import paths
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.api.workbook_check_cases import workbook
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI


@pytest.mark.parametrize(("cached", "calculation"), [(999, "failed"), (360, "passed")])
def test_cloud_publication_checks_formula_caches_without_replacing_bytes(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    cached: int,
    calculation: str,
) -> None:
    name_cloud_computer()
    original = workbook(cached)
    fake_cloud_computer.file("work/revenue.xlsx", original)

    called = run_tool(fake_openai, rpc, "PublishFile", {"path": "work/revenue.xlsx"})

    assert called.result.get("verification", {}).get("calculation") == calculation
    file = called.result["file"]
    assert (
        rpc.call("artifact.get", {"id": file["id"]})["file"]["verification"]["calculation"]
        == calculation
    )
    assert base64.b64decode(rpc.call("artifact.read", {"id": file["id"]})["data"]) == original


def test_unavailable_recalculation_does_not_certify_saved_formula_caches(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("work/revenue.xlsx", workbook(999))
    # The document worker finds LibreOffice on the engine's own PATH alone.
    monkeypatch.setattr(paths, "PROGRAMS", str(tmp_path))

    called = run_tool(fake_openai, rpc, "PublishFile", {"path": "work/revenue.xlsx"})

    assert called.result["verification"]["calculation"] == "unavailable"
    assert "unavailable" in str(called.result["verification"]["warnings"]).lower()
