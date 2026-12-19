"""Connection paths for a People page: mutual contacts, multi-hop warm paths, and intro targets."""

from __future__ import annotations

from datetime import date

from atlas.store import rolodex_connections, rolodex_pages
from atlas.store.rolodex_pages import Change


def _write(path: str, text: str) -> None:
    rolodex_pages.write([Change(path=path, text=text)], why="seed", by="atlas", from_code=True)


def _person(
    slug: str,
    name: str,
    *,
    last_touch: str | None = None,
    title: str | None = None,
    company: str | None = None,
    relationship: str = "prospect",
    pitch: bool = False,
    left_out: str | None = None,
    body: str = "",
) -> None:
    lines = [
        "---",
        "kind: person",
        f"name: {name}",
        f"relationship: {relationship}",
        f"updated: {date(2026, 10, 10).isoformat()}",
    ]
    if title:
        lines.append(f"title: {title}")
    if company:
        lines.append(f"company: {company}")
    if last_touch:
        lines.append(f"last_touch: {last_touch}")
    if pitch:
        lines.append("pitch: true")
    if left_out:
        lines.append(f"left_out: {{by: {left_out}, source: chat, why: asked}}")
    lines.extend(["---", "", f"# {name}", "", body or "Uncertainties: none.", ""])
    if "Uncertainties:" not in body:
        lines.append("Uncertainties: none.")
    _write(f"people/{slug}.md", "\n".join(lines))


def test_person_connections_include_mutual_multihop_and_intro_targets() -> None:
    _person(
        "priya-shah",
        "Priya Shah",
        last_touch="2026-10-08",
        body="- Advised [[people/kush-thakker]] on enterprise pilots (raw/2026/10/gm-1.md).",
    )
    _person(
        "marcus-lee",
        "Marcus Lee",
        last_touch="2026-10-05",
        body="- Works closely with [[people/sam-cole]].",
    )
    _person(
        "sam-cole",
        "Sam Cole",
        body="- Co-spoke with [[people/kush-thakker]] at NeurIPS workshop.",
    )
    _person(
        "kush-thakker",
        "Kush Thakker",
        last_touch="2026-10-09",
        body="- [[people/nadia-chen]] led Brace's seed round.",
    )
    _person(
        "nadia-chen",
        "Nadia Chen",
        title="Partner",
        body="Invests in AI infrastructure.",
    )
    _person(
        "cold-pitch",
        "Spam Pitch",
        pitch=True,
        body="- Messaged [[people/kush-thakker]].",
    )
    _person(
        "opted-out",
        "Opted Out",
        left_out="them",
        body="- Linked to [[people/kush-thakker]].",
    )

    every = rolodex_pages.listed()
    found = rolodex_connections.connections_for("people/kush-thakker.md", every)

    assert [(c.kind, c.via) for c in found] == [
        ("mutual", ("people/priya-shah.md",)),
        ("path", ("people/marcus-lee.md", "people/sam-cole.md")),
        ("intro", ("people/nadia-chen.md",)),
    ]
    assert found[0].reason == "Advised Kush Thakker on enterprise pilots."
    assert found[1].reason == "Co-spoke with Kush Thakker at NeurIPS workshop."
    assert found[2].reason == "Nadia Chen led Brace's seed round."


def test_unmet_person_gets_warm_paths_without_self_loops() -> None:
    _person(
        "priya-shah",
        "Priya Shah",
        last_touch="2026-10-08",
        body="- Advised [[people/kush-thakker]] at Brace.",
    )
    _person(
        "kush-thakker",
        "Kush Thakker",
        last_touch="2026-10-09",
        body="- [[people/nadia-chen]] sits on Brace's board.",
    )
    _person(
        "nadia-chen",
        "Nadia Chen",
        body="Partner at Signal Fund.",
    )

    every = rolodex_pages.listed()
    found = rolodex_connections.connections_for("people/nadia-chen.md", every)

    assert [(c.kind, c.via) for c in found] == [
        ("mutual", ("people/kush-thakker.md",)),
    ]
    assert found[0].reason == "Nadia Chen sits on Brace's board."
