"""The Canvas compiler kept beside the engine: a Canvas it died on goes once more to a fresh
process."""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from atlas import paths
from atlas.integrations import canvas_compiler

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(shutil.which("node") is None, reason="Canvases compile with Node"),
]

_STAND_IN = """import fs from "node:fs";
import readline from "node:readline";
const [log, mode] = [%s, %s];
fs.appendFileSync(log, JSON.stringify(process.execArgv) + "\\n");
const starts = fs.readFileSync(log, "utf8").trim().split("\\n").length;
for await (const line of readline.createInterface({ input: process.stdin })) {
  if (mode === "hangs") continue;
  if (mode === "dies once" && starts === 1) process.exit(1);
  process.stdout.write(JSON.stringify({ ok: true, module: "drawn" }) + "\\n");
}
"""


def stand_in(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str) -> Path:
    log = tmp_path / "starts.log"
    script = tmp_path / "compile.mjs"
    script.write_text(_STAND_IN % (json.dumps(str(log)), json.dumps(mode)))
    (tmp_path / "node_modules" / "typescript").mkdir(parents=True)
    monkeypatch.setattr(paths, "canvas_compiler", lambda: (script, tmp_path))
    return log


def starts(log: Path) -> list[list[str]]:
    return [json.loads(line) for line in log.read_text().splitlines()]


async def test_a_canvas_the_compiler_died_on_goes_once_more_to_a_fresh_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = stand_in(tmp_path, monkeypatch, "dies once")

    compiled = await canvas_compiler.compile_canvas("export default 1;")

    assert compiled.module == "drawn"
    assert [("--max-old-space-size=512" in flags) for flags in starts(log)] == [True, True]


async def test_a_compile_that_takes_too_long_isn_t_sent_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stand_in(tmp_path, monkeypatch, "hangs")
    monkeypatch.setattr(canvas_compiler, "MOST_SECONDS", 5)
    # Node can take over 5 s to start on a fresh Windows runner, so a start is counted as it begins.
    started: list[list[str]] = []
    popen = subprocess.Popen

    def counted(command: list[str], **options: Any) -> subprocess.Popen[Any]:
        started.append(command)
        return popen(command, **options)

    monkeypatch.setattr(subprocess, "Popen", counted)

    with pytest.raises(TimeoutError):
        await canvas_compiler.compile_canvas("export default 1;")

    assert len(started) == 1
