"""Finding an element in a page view the way the model does: by its role and name, or by the id
the view shows for an element with no name."""

import re

_LINE = re.compile(
    r'^(?:## )?\*?\[(?P<ref>\d+)\] (?P<role>\S+)(?: "(?P<name>[^"]*)")?'
    r"(?P<rest>.*?)(?: \(in (?P<wrappers>(?:\*?\[\d+\] ?)+)\))?$"
)


def line_of(snapshot: str, role: str | None, name: str | None = None, *, identity: str = "") -> str:
    """The one line of `snapshot` showing `role "name"`, or the `role` whose `#identity` it
    shows (any role for None); `name` matches a prefix when it ends in `…`."""
    found = [
        line
        for line in snapshot.splitlines()
        if (match := _LINE.match(line))
        and role in (None, match["role"])
        and (
            name is None
            or match["name"] == name
            or (name.endswith("…") and (match["name"] or "").startswith(name[:-1]))
        )
        and (not identity or match["rest"].endswith(f" #{identity}"))
    ]
    assert len(found) == 1, f"{len(found)} lines show {role} {name!r} #{identity} in:\n{snapshot}"
    return found[0]


def ref(snapshot: str, role: str | None, name: str | None = None, *, identity: str = "") -> int:
    """The reference the model would click for `role "name"`: the element's own, the number
    its line starts with."""
    match = _LINE.match(line_of(snapshot, role, name, identity=identity))
    assert match
    return int(match["ref"])


def refs(snapshot: str) -> list[int]:
    """Every reference the view shows, wrappers' included, in order."""
    return [
        int(number)
        for line in snapshot.splitlines()
        if (match := _LINE.match(line))
        for number in [match["ref"], *re.findall(r"\d+", match["wrappers"] or "")]
    ]
