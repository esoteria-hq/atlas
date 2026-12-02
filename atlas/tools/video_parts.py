"""A video over the model's duration or inline byte limit, cut into parts by ffmpeg and watched
in turn, each part's times given back as times in the whole video
(.scratch/files-and-documents/issues/09-long-videos-in-parts.md)."""

import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from atlas import paths

# The longest stretch of video one watch takes: Gemini watches about an hour at once, so a part
# leaves room for the prompt, the part's transcript and the answer.
PART_SECONDS = 20 * 60
_SECONDS = 120
# Codec timestamps can pad the remuxed container beyond the video's segment boundary.
_CONTAINER_PADDING_SECONDS = 0.25
_TIME = re.compile(r"\b(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\b")


@dataclass(frozen=True)
class Part:
    """One part of a video: where it starts in the whole and its bytes."""

    starts: float
    ends: float
    content: bytes


def cuts() -> bool:
    """Whether ffmpeg and ffprobe are here to measure and cut a video, on the PATH the programs
    the engine starts get (`paths.program_environment`)."""
    return all(shutil.which(name, path=paths.PROGRAMS) for name in ("ffmpeg", "ffprobe"))


def parts(content: bytes, ending: str = ".mp4", *, most_bytes: int = 20_000_000) -> list[Part]:
    """Cut into playable parts within both the duration and inline byte limits. Refuse an
    oversized video that cannot be split safely, rather than sending invalid model input."""
    with tempfile.TemporaryDirectory(prefix="atlas-video-") as folder:
        source = Path(folder) / ("video" + ending)
        source.write_bytes(content)
        length = _length(source)
        if (length is None or length <= PART_SECONDS) and len(content) <= most_bytes:
            return [Part(0, length or 0, content)]
        if length is None or length <= 0:
            raise ValueError("Atlas couldn't measure this video to split it for its video model.")
        seconds = min(PART_SECONDS, length * most_bytes / len(content) * 0.75)
        for _ in range(8):
            found = _cut(source, folder, ending, seconds)
            if not found:
                raise ValueError("Atlas couldn't split this video for its video model.")
            if all(
                len(part.content) <= most_bytes
                and part.ends - part.starts <= PART_SECONDS + _CONTAINER_PADDING_SECONDS
                for part in found
            ):
                return found
            seconds /= 2
        raise ValueError("Atlas couldn't split this video into parts its video model can take.")


def _cut(source: Path, folder: str, ending: str, seconds: float) -> list[Part]:
    """Remux only picture and sound, keeping the container and the source's keyframes."""
    for old in Path(folder).glob("part-*" + ending):
        old.unlink()
    pattern = Path(folder) / ("part-%03d" + ending)
    try:
        subprocess.run(
            [
                *("ffmpeg", "-loglevel", "error", "-i", str(source)),
                *("-map", "0:v", "-map", "0:a?", "-c", "copy"),
                *("-f", "segment", "-segment_time", str(seconds)),
                *("-reset_timestamps", "1", str(pattern)),
            ],
            check=True,
            capture_output=True,
            timeout=_SECONDS,
            env=paths.program_environment(),
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return []
    found: list[Part] = []
    starts = 0.0
    for each in sorted(Path(folder).glob("part-*" + ending)):
        duration = _length(each) or seconds
        found.append(Part(starts, starts + duration, each.read_bytes()))
        starts += duration
    return found


def _length(video: Path) -> float | None:
    try:
        measured = subprocess.run(
            [
                *("ffprobe", "-v", "error", "-show_entries", "format=duration"),
                *("-of", "default=noprint_wrappers=1:nokey=1", str(video)),
            ],
            capture_output=True,
            text=True,
            timeout=_SECONDS,
            check=False,
            env=paths.program_environment(),
        )
        return float(measured.stdout.strip())
    except (subprocess.TimeoutExpired, ValueError):
        return None


def clock(seconds: float) -> str:
    """A time in a video as people write it: `4:05`, or `1:04:05` past an hour."""
    whole = int(seconds)
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"


def seconds_of(written: str) -> float | None:
    """`m:ss` or `h:mm:ss` as seconds; None for anything else."""
    found = _TIME.fullmatch(written.strip())
    if found is None:
        return None
    hours, minutes, secs = (int(found[1] or 0), int(found[2]), int(found[3]))
    return hours * 3600 + minutes * 60 + secs


def shifted(text: str, by: float) -> str:
    """`text` with every time in it moved on by `by` seconds: a part's times as the whole's."""
    if not by:
        return text

    def moved(found: re.Match[str]) -> str:
        at = int(found[1] or 0) * 3600 + int(found[2]) * 60 + int(found[3])
        return clock(at + by)

    return _TIME.sub(moved, text)


def transcript_between(transcript: str, starts: float, ends: float) -> str:
    """The transcript's lines whose times fall in [starts, ends): a line a turn, as kept
    ("Speaker 1 (0:01:23): …"); one with no time is kept."""
    kept: list[str] = []
    for line in transcript.splitlines():
        found = _TIME.search(line)
        if found is None:
            kept.append(line)
            continue
        at = int(found[1] or 0) * 3600 + int(found[2]) * 60 + int(found[3])
        if starts <= at < ends:
            kept.append(line)
    return "\n".join(kept)
