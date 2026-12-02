"""The Mac test of the Docker cloud computer (`infra/cloud-computer/try-on-a-mac.sh`) shows
`atlas cloud-computer docker`'s lines as they come and a line every so often while it works, and
that line stops with the script, a Ctrl-C included. It knows Atlas has answered from the chat
itself, the Screen showing or not. Its steps run as written, their waits shortened, with stand-ins
for `uv` and the app's driver."""

import contextlib
import os
import re
import signal
import subprocess
from pathlib import Path

from release import ROOT

from tests.waits import HANG_GUARD, quiet_for, until

SCRIPT = ROOT / "infra" / "cloud-computer" / "try-on-a-mac.sh"
RUN = "run-1"

# The chat's text as the driver saves it, cut from a real run's (2026-11-29): Atlas browsed, so
# the Screen shows beside the chat and its reply's keys step aside.
QUESTION = "    - article: Open example.com in your browser and tell me its page title.\n"
ANSWER = "    - article:\n      - paragraph: The page title is Example Domain.\n"
SCREEN = '  - complementary "Screen":\n    - button "Take over"\n'


def chat(messages: str, key: str) -> str:
    return f'- main:\n  - log "Messages":\n{messages}  - button "{key}"\n{SCREEN}'


def function(text: str, name: str) -> str:
    """The script's definition of `name`: one line, or up to the `}` that closes it."""
    found = re.search(rf"^{name}\(\)\s+\{{.*?(?: \}}$|\n\}}$)", text, re.MULTILINE | re.DOTALL)
    assert found, f"try-on-a-mac.sh no longer defines {name}()"
    return found.group(0)


def steps(tmp_path: Path, then: str, **waits: str) -> Path:
    """A script with every step try-on-a-mac.sh defines, running `then`, each wait in `waits`
    (`sleep 30`) cut to its stand-in; the driver of the app does nothing."""
    text = SCRIPT.read_text()
    names = re.findall(r"^(\w+)\(\)\s+\{", text, re.MULTILINE)
    defined = "\n".join(function(text, name) for name in names)
    for wait, shorter in waits.items():
        defined, found = re.subn(rf"\b{wait}\b", shorter, defined)
        assert found == 1, f"try-on-a-mac.sh's {wait} moved"
    script = tmp_path / "steps.sh"
    script.write_text(
        'set -euo pipefail\nDIM=""; RESET=""; YELLOW=""\n'
        f'REPORT="{tmp_path / "report"}"; HOME_DIR="{tmp_path}"; RUN={RUN}; V=(true)\n'
        f"{defined}\n{then}\n"
    )
    return script


def connecting(tmp_path: Path, uv: str) -> tuple[subprocess.Popen[str], Path, Path]:
    """The script's connect step running in a process group of its own, as a terminal runs it;
    what it printed goes to the screen file and the report to its own."""
    script = steps(tmp_path, "connect\necho connected", **{"sleep 30": "sleep 1"})
    fakes, screen = tmp_path / "bin", tmp_path / "screen"
    fakes.mkdir()
    (fakes / "uv").write_text("#!/bin/bash\n" + uv)
    (fakes / "uv").chmod(0o755)
    process = subprocess.Popen(
        ["bash", str(script)],
        stdout=screen.open("w"),
        stderr=subprocess.STDOUT,
        env={**os.environ, "PATH": f"{fakes}:{os.environ['PATH']}", "GO": str(tmp_path / "go")},
        start_new_session=True,
        text=True,
    )
    return process, screen, tmp_path / "report"


def ticks(screen: Path) -> int:
    return screen.read_text().count("still working")


def asking(tmp_path: Path, before: str, after: str) -> subprocess.CompletedProcess[str]:
    """The script asks Atlas in a chat the driver shows as `before` when it sends and as `after`
    from then on."""
    shots = tmp_path / ".verify" / RUN / "evidence" / "try-on-a-mac"
    shots.mkdir(parents=True)
    (shots / "ask-before.aria.txt").write_text(before)
    (shots / "ask.aria.txt").write_text(after)
    script = steps(
        tmp_path,
        'ask_atlas "Open example.com in your browser and tell me its page title." ask\n'
        "echo answered",
        **{"sleep 10": "sleep 0"},
    )
    return subprocess.run(
        ["bash", str(script)], cwd=tmp_path, capture_output=True, text=True, timeout=HANG_GUARD
    )


def test_the_commands_lines_and_the_ticks_show_while_it_works(tmp_path: Path) -> None:
    process, screen, report = connecting(
        tmp_path,
        'echo "Building the cloud computer\'s image"\n'
        'until [ -e "$GO" ]; do sleep 0.05; done\n'
        'echo "runs in Docker at http://127.0.0.1:18790"\n',
    )
    try:
        until(lambda: "  Building the cloud computer's image" in screen.read_text())
        until(lambda: ticks(screen) >= 1)
        (tmp_path / "go").touch()
        assert process.wait(timeout=HANG_GUARD) == 0, screen.read_text()
        assert "  runs in Docker at http://127.0.0.1:18790" in screen.read_text()
        assert "connected" in screen.read_text()
        assert "Building the cloud computer's image" in report.read_text()
        assert "runs in Docker at" in report.read_text()
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)


def test_the_ticks_stop_when_the_script_is_interrupted(tmp_path: Path) -> None:
    process, screen, _ = connecting(
        tmp_path, 'echo "Building the cloud computer\'s image"\nexec sleep 600\n'
    )
    try:
        until(lambda: ticks(screen) >= 1)
        os.killpg(process.pid, signal.SIGINT)
        process.wait(timeout=HANG_GUARD)
        after = ticks(screen)
        assert quiet_for(3.5, lambda: ticks(screen) > after), (
            "a tick came after Ctrl-C:\n" + screen.read_text()
        )
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)


def test_an_answer_beside_the_screen_counts_once_atlas_is_done(tmp_path: Path) -> None:
    done = asking(tmp_path, chat("", "Send"), chat(QUESTION + ANSWER, "Send"))
    assert done.returncode == 0, done.stdout + done.stderr
    assert "answered" in done.stdout


def test_an_answer_still_at_work_is_not_yet_an_answer(tmp_path: Path) -> None:
    done = asking(tmp_path, chat("", "Send"), chat(QUESTION + ANSWER, "Stop"))
    assert done.returncode == 1
    assert "Atlas didn't answer" in done.stdout


def test_the_question_alone_is_not_an_answer(tmp_path: Path) -> None:
    done = asking(tmp_path, chat("", "Send"), chat(QUESTION, "Send"))
    assert done.returncode == 1
    assert "Atlas didn't answer" in done.stdout
