"""The tools Atlas's commands find in the terminal's sandbox on the machine image: npm installs
and runs a package, and Python 3.13, Node 24, npm, gh, ripgrep and the image's other tools are on
the path."""

from collections.abc import Callable, Mapping
from typing import Any

type Ask = Callable[..., tuple[int, dict[str, Any]]]


def verify_npm_install(ask: Ask, key: str, asker: Mapping[str, object]) -> None:
    """A command installs a package from npm in its work folder and runs it."""
    command = (
        "mkdir conformance-npm && cd conformance-npm"
        " && npm install --silent --no-audit --no-fund is-number"
        ' && node -e \'console.log("is-number", require("is-number")(5))\''
        "; status=$?; cd .. && rm -rf conformance-npm; exit $status"
    )
    ran = ask("/terminal/run", {"command": command, "timeout": 300, **asker}, key, expect=200)[1]
    assert ran["exit_code"] == 0, ran["output"]
    assert "is-number true" in str(ran["output"]), ran["output"]


# The image's tools, as Atlas's commands see them inside the terminal's sandbox.
IMAGE_TOOLS = (
    "soffice ffmpeg jq pdftotext pdftoppm convert magick rsvg-convert sqlite3 git curl zip unzip"
)


def verify_image_tools(ask: Ask, key: str, asker: Mapping[str, object]) -> None:
    """The terminal's sandbox has the image's Python, Node, npm, gh, ripgrep and tools."""
    command = (
        "python3 -c 'import sys; print(\"python %d.%d\" % sys.version_info[:2])'"
        "; echo node $(node --version); echo npm $(npm --version)"
        "; gh --version | head -n1; rg --version | head -n1"
        f"; for tool in {IMAGE_TOOLS}; do command -v $tool >/dev/null || echo missing $tool; done"
    )
    ran = ask("/terminal/run", {"command": command, "timeout": 120, **asker}, key, expect=200)[1]
    lines = str(ran["output"]).splitlines()
    assert "python 3.13" in lines, ran["output"]
    assert any(line.startswith("node v24.") for line in lines), ran["output"]
    assert any(line.startswith("npm ") and line[4:5].isdigit() for line in lines), ran["output"]
    assert any(line.startswith("gh version ") for line in lines), ran["output"]
    assert any(line.startswith("ripgrep ") for line in lines), ran["output"]
    assert not [line for line in lines if line.startswith("missing ")], ran["output"]
