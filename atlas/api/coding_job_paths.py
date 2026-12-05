"""A coding job's words as the user reads them in its Open view (`coding_job_cards`): its summary,
its messages and its steps, from either machine."""

import re
from collections.abc import Callable

from atlas.coding_agent_kinds import MAC

_REPOSITORY_IN_ITS_FOLDER = {MAC: "repo"}
_BEFORE = r"(?P<before>(?:[^\s`'\"()<>\[\]=,;]*/)?)"
_INSIDE = r"(?P<inside>/[^\s`'\"()<>\[\],;]*)?"
_TRAILING = re.compile(r"[.,:;!?]+$")
_BESIDE = {
    ".tmp": "the job's scratch folder",
    ".transcript.jsonl": "the job's transcript",
    ".work.bundle": "the job's saved work",
}
_SOMETHING_BESIDE = "the job's own files"
_TEMPORARY = re.compile(
    rf"(?<![\w./-])(?:/private)?/tmp/atlas-[0-9a-f]{{12}}(?![\w.-]){_INSIDE}", re.IGNORECASE
)


def as_the_user_reads(words: str, job_id: str, place: str) -> str:
    """`words` of the job `job_id`, run at `place`, with every path into its folder written from
    its repository and what is beside it and its temporary folder in words."""
    words = _TEMPORARY.sub(_in("a temporary folder"), words)
    folder = re.compile(
        rf"{_BEFORE}(?<![\w.-]){re.escape(job_id)}"
        rf"(?P<beside>\.[A-Za-z][\w.-]*)?(?![\w-]){_INSIDE}",
        re.IGNORECASE,
    )
    return folder.sub(lambda found: _written(found, _REPOSITORY_IN_ITS_FOLDER.get(place)), words)


def _written(found: re.Match[str], repository: str | None) -> str:
    before, beside, inside = found["before"], found["beside"], found["inside"] or ""
    if before.endswith("atlas/") and "coding-jobs" not in before and not beside:
        return found[0]
    if beside:
        beside, trailing = _split(beside + inside)
        name = next((each for each in _BESIDE if beside.startswith(each)), None)
        inner = beside.removeprefix(name or beside).lstrip("/")
        said = _BESIDE[name] if name else _SOMETHING_BESIDE
        return (f"{inner} in {said}" if inner else said) + trailing
    if not before and not inside:
        return "the job"
    inside, trailing = _split(inside)
    parts = [part for part in inside.split("/") if part]
    if repository is not None and parts[:1] == [repository]:
        parts = parts[1:]
    return ("/".join(parts) or ".") + trailing


def _in(said: str) -> Callable[[re.Match[str]], str]:
    def written(found: re.Match[str]) -> str:
        inside, trailing = _split(found["inside"] or "")
        inner = inside.strip("/")
        return (f"{inner} in {said}" if inner else said) + trailing

    return written


def _split(path: str) -> tuple[str, str]:
    trailing = _TRAILING.search(path)
    return (path[: trailing.start()], trailing[0]) if trailing else (path, "")
