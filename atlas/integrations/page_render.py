"""Disposable rendering of one PDF page as a JPEG by poppler's pdftoppm, invoked only by
integrations.file_text.page_picture: the PDF in on stdin, the picture or why there is none out on
stdout, pdftoppm held to the reader's memory and time limits."""

import base64
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from atlas import paths
from atlas.file_limits import FileReadingSettings
from atlas.integrations.file_text import Rendered
from atlas.pictures import JPEG_QUALITY, LONG_SIDE

_MB = 1024 * 1024


def _render(pdf: Path, page: int, settings: FileReadingSettings) -> bytes:
    executable = shutil.which("pdftoppm")
    if executable is None:
        raise ValueError("Atlas can't read scanned pages here: poppler isn't installed.")
    out = pdf.with_name("page")
    command = [
        executable,
        # The longest side the model takes, so a page goes as rendered: about 186 dots an inch
        # on a Letter page, 175 on A4, enough to read small print.
        *("-jpeg", "-jpegopt", f"quality={JPEG_QUALITY}", "-scale-to", str(LONG_SIDE)),
        *("-f", str(page), "-l", str(page), "-singlefile", str(pdf), str(out)),
    ]
    try:
        subprocess.run(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=settings.timeout_seconds,
            check=True,
            env=paths.program_environment(),
        )
        picture = out.with_suffix(".jpg").read_bytes()
    except subprocess.TimeoutExpired as error:
        raise ValueError("Rendering the page exceeded Atlas's time limit.") from error
    except (subprocess.CalledProcessError, OSError) as error:
        raise ValueError("The page couldn't be rendered.") from error
    if len(picture) > settings.output_mb * _MB:
        raise ValueError("The rendered page exceeds Atlas's output limit.")
    return picture


def _main() -> None:
    request = json.loads(sys.stdin.buffer.read())
    settings = FileReadingSettings(**request["settings"])
    if sys.platform == "linux":
        import resource

        # pdftoppm inherits the cap.
        memory = int(settings.memory_mb * _MB)
        resource.setrlimit(resource.RLIMIT_DATA, (memory, memory))
    try:
        with tempfile.TemporaryDirectory() as folder:
            pdf = Path(folder) / "file.pdf"
            pdf.write_bytes(base64.b64decode(request["content"], validate=True))
            picture = _render(pdf, int(request["page"]), settings)
        result = Rendered(picture=base64.b64encode(picture).decode())
    except ValueError as error:
        result = Rendered(problem=str(error)[:240])
    sys.stdout.write(result.model_dump_json())


if __name__ == "__main__":
    _main()
