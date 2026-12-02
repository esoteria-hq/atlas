"""Bounded engine-recorded source references, carried through task-local result transformations."""

import json
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field, replace
from typing import cast


@dataclass(frozen=True)
class SourceRef:
    tool: str = ""
    call_id: str = ""
    connection_id: str = ""
    provider: str = ""
    account: str = ""
    resource: str = ""
    kind: str = ""


@dataclass
class _Capture:
    origin: SourceRef
    references: list[SourceRef] = field(default_factory=list[SourceRef])


_current: ContextVar[_Capture | None] = ContextVar("source_references", default=None)
MAX_REFS = 32


@contextmanager
def capture_sources(
    tool: str = "", call_id: str = "", *, initial: Sequence[SourceRef] = ()
) -> Generator[None]:
    """Collect this operation's evidence; nested captures restore the outer collector on exit."""
    token = _current.set(_Capture(SourceRef(tool=tool, call_id=call_id), list(initial)))
    try:
        yield
    finally:
        _current.reset(token)


def current_sources() -> tuple[SourceRef, ...]:
    """Return collected references, the tool/call origin if none, or empty outside a capture."""
    capture = _current.get()
    if capture is None:
        return ()
    return tuple(capture.references) or (capture.origin,)


def record_source(**fields: str) -> None:
    """Called with verified connection/resource records, never model-supplied source labels."""
    capture = _current.get()
    if capture is None:
        return
    reference = replace(capture.origin, **fields)
    # A verified resource refines the earlier account-only reference from its transport.
    capture.references[:] = [
        ref
        for ref in capture.references
        if not (
            reference.resource
            and not ref.resource
            and ref.connection_id == reference.connection_id
            and ref.call_id == reference.call_id
        )
    ]
    inherit_sources((reference,))


def inherit_sources(references: Sequence[SourceRef]) -> None:
    """Merge without granting authority; at the bound replace the last ref with an omission."""
    capture = _current.get()
    if capture is None:
        return
    for ref in references:
        if ref not in capture.references:
            if len(capture.references) >= MAX_REFS:
                capture.references[-1] = SourceRef(kind="additional sources omitted")
                break
            capture.references.append(ref)


def source_values(references: Sequence[SourceRef]) -> list[dict[str, str]]:
    """Serialize only recorded fields; absent identity fields are never invented."""
    return [{key: value for key, value in asdict(ref).items() if value} for ref in references]


def sources_json(references: Sequence[SourceRef]) -> str:
    """The durable JSON form also used to bind saved-file identity to its provenance."""
    return json.dumps(source_values(references), ensure_ascii=False)


def read_sources(value: str | None) -> tuple[SourceRef, ...]:
    """Old/malformed provenance remains explicitly unknown evidence, never user authority."""
    try:
        raw: object = json.loads(value or "null")
        if not isinstance(raw, list) or len(cast(list[object], raw)) > MAX_REFS:
            raise ValueError("invalid source references")
        references: list[SourceRef] = []
        for item in cast(list[object], raw):
            if not isinstance(item, dict):
                raise ValueError("invalid source reference")
            fields = cast(dict[str, object], item)
            if not all(isinstance(v, str) and len(v) <= 1024 for v in fields.values()):
                raise ValueError("invalid source reference value")
            references.append(SourceRef(**cast(dict[str, str], fields)))
        return tuple(references) or (SourceRef(kind="unknown"),)
    except (ValueError, TypeError):
        return (SourceRef(kind="unknown"),)


def merged_sources(groups: Sequence[Sequence[SourceRef]]) -> tuple[SourceRef, ...]:
    """Deduplicate in first-seen order within the same bounded inheritance contract."""
    with capture_sources():
        for group in groups:
            inherit_sources(group)
        return tuple(ref for ref in current_sources() if ref != SourceRef())
