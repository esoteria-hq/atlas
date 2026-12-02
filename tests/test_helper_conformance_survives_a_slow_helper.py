"""The helper conformance (desktop/native/conformance/run.py, asking through helper_replies.py)
reports a helper that answers too slowly as a failure, with the replies it did get, instead of
crashing on the time limit."""

import importlib.util
import stat
import sys
from pathlib import Path
from types import ModuleType

import pytest

CONFORMANCE = Path(__file__).parents[1] / "desktop/native/conformance"


@pytest.fixture
def conformance(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.setattr(sys, "path", [str(CONFORMANCE), *sys.path])
    specification = importlib.util.spec_from_file_location(
        "helper_conformance_replies", CONFORMANCE / "helper_replies.py"
    )
    assert specification and specification.loader
    run = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(run)
    monkeypatch.setattr(run, "REPLY_LIMIT_S", 1)
    return run


def test_a_helper_past_the_time_limit_fails_with_what_it_answered(
    conformance: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    helper = tmp_path / "atlas-helper"
    helper.write_text(
        f"#!{sys.executable}\n"
        "import sys, time\n"
        "sys.stdin.readline()\n"
        'print(\'{"ok": true, "platform": "macos"}\', flush=True)\n'
        "time.sleep(60)\n"
    )
    helper.chmod(helper.stat().st_mode | stat.S_IXUSR)

    answered = conformance.replies(str(helper), ['{"cmd": "ping"}', '{"cmd": "clock"}'])

    assert answered == [{"ok": True, "platform": "macos"}]
    printed = capsys.readouterr().out
    assert "FAIL" in printed and "1 of 2" in printed
