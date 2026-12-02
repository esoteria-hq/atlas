"""A coding job's words as the user reads them in its Open view (`coding_job_cards`): its summary,
its messages and its steps, from either machine. A path into the job's folder reads from its
repository, however the job wrote it (`/data/home/coding-jobs/<id>/src/x.py`,
`~/Atlas/coding-jobs/<id>/repo/x`, `.../<id>/repo`, `<id>/README.md`): `src/x.py`, `x`, `.`; a
bare `<id>` reads "the job". What sits beside it under `coding-jobs/` (its scratch folder
`<id>.tmp`, its transcript, its saved work) and a Mac job's temporary folder
(`/private/tmp/atlas-<12 hex>`, desktop/src/main/coding-jobs/box.ts `jobTemp`) read as plain
words, with the path inside them.
The job's folder means nothing to the user. Its Work branch `atlas/<id>` is a real branch and is
left as it is."""

import re
from collections.abc import Callable

from atlas.coding_agent_kinds import MAC

# Where a job's repository is in its folder, by where it runs: the folder itself on the cloud
# computer, `repo` beside the job's record and transcript on the Mac.
_REPOSITORY_IN_ITS_FOLDER = {MAC: "repo"}
# What can come before a job's folder in a path, ending at its last `/`.
_BEFORE = r"(?P<before>(?:[^\s`'\"()<>\[\]=,;]*/)?)"
# A path's own characters after its folder.
_INSIDE = r"(?P<inside>/[^\s`'\"()<>\[\],;]*)?"
# What a path written at the end of a sentence carries that isn't its own.
_TRAILING = re.compile(r"[.,:;!?]+$")
# The files and folders beside a job's folder under `coding-jobs/`, by what follows its id.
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
    """`path` and the sentence's punctuation after it."""
    trailing = _TRAILING.search(path)
    return (path[: trailing.start()], trailing[0]) if trailing else (path, "")
