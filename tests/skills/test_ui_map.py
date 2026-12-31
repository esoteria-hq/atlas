"""The app map (`atlas/ui_map.json`) stays true to the desktop it describes."""

import json
import re
from pathlib import Path

from atlas import paths
from atlas.skills import catalog

RENDERER = Path(__file__).resolve().parents[2] / "desktop" / "src" / "renderer" / "app"
MAP = json.loads(paths.ui_map_file().read_text())
ROWS = [(surface["id"], row) for surface in MAP["surfaces"] for row in surface["rows"]]


def _source(name: str) -> str:
    return (RENDERER / name).read_text()


_COMMENT = re.compile(r"^\s*(//|/\*|\*|\{/\*)")


_JSX_ENTITIES = {"&apos;": "'", "&quot;": '"', "&amp;": "&", "&nbsp;": " "}


def _drawn(name: str) -> str:
    return "\n".join(line for line in _source(name).splitlines() if not _COMMENT.match(line))


def _drawn_words(source: str | list[str]) -> str:
    names = [source] if isinstance(source, str) else source
    drawn = "\n".join(_drawn(name) for name in names)
    return re.sub("|".join(_JSX_ENTITIES), lambda m: _JSX_ENTITIES[m[0]], drawn)


def _sections() -> set[str]:
    sections: set[str] = set()
    for page in RENDERER.glob("**/page.ts"):
        places = re.search(r"interface Places \{(.*?)\}", page.read_text(), re.S)
        assert places, page
        lines = [line.strip() for line in places.group(1).splitlines() if line.strip()]
        wrong = [line for line in lines if not re.fullmatch(r"(\w+): typeof pages\.\1;", line)]
        assert wrong == [], f"{page}: add each place to Places as `id: typeof pages.id;`"
        sections |= {line.split(":")[0] for line in lines}
    assert {"home", "settings", "person"} <= sections
    return sections


def _settings_tabs() -> dict[str, str]:
    tabs = re.search(
        r"export const TABS[^=]*=\s*\[(.*?)\];", _source("settings/settings-parts.tsx"), re.S
    )
    assert tabs
    return dict(re.findall(r'\["(\w+)", "([^"]+)"', tabs.group(1)))


def _settings_titles() -> dict[str, str]:
    """Each part's title: the section that holds it, then its own name where the page draws one."""
    source = _source("settings/settings-parts.tsx")
    tabs = _settings_tabs()
    held = {
        part: section
        for section, parts in re.findall(
            r'label: "([^"]+)",\s*icon: "\w+",\s*parts: \[([^\]]*)\]', source
        )
        for part in re.findall(r'"(\w+)"', parts)
    }
    named = re.search(r"TITLED_BY_SECTION[^=]*= new Set\(\[(.*?)\]\)", source, re.S)
    assert named
    titled = set(re.findall(r'"(\w+)"', named.group(1)))
    assert set(tabs) - set(held) == {"tellUs"}
    return {
        tab: " › ".join(
            [
                "Settings",
                *([held[tab]] if tab in held else []),
                *([] if tab in held and tab in titled else [label]),
            ]
        )
        for tab, label in tabs.items()
    }


def test_every_rows_words_are_in_the_file_that_draws_them() -> None:
    missing = [
        (surface, row["anchor"], words)
        for surface, row in ROWS
        for words in [
            row["label"],
            *row.get("controls", []),
            *filter(None, [row.get("confirm"), row.get("self_hosted_label")]),
        ]
        if words not in _drawn_words(row["source"])
    ]
    assert missing == []


def _place(link: str) -> tuple[str, str | None, str | None] | None:
    parts = link.removeprefix("#atlas/").split("/") if link.startswith("#atlas/") else []
    page, rest = (parts[0], parts[1:]) if parts else ("", [])
    if page == "settings" and len(rest) <= 2:
        return page, rest[0] if rest else None, rest[1] if len(rest) == 2 else None
    if page and len(rest) <= 1:
        return page, None, rest[0] if rest else None
    return None


def test_every_link_opens_a_page_or_settings_section_that_exists() -> None:
    sections, tabs = _sections(), _settings_tabs()
    wrong: list[tuple[str, str, str]] = []
    for surface, row in ROWS:
        link = row.get("link")
        if link is None:
            continue
        place = _place(link)
        if (
            place is None
            or place[0] not in sections
            or (place[1] is not None and (place[0], place[1] in tabs) != ("settings", True))
        ):
            wrong.append((surface, row["anchor"], link))
    assert wrong == []


def _marked(row: dict[str, str]) -> bool:
    quoted = f'"{row["anchor"]}"'
    drawn = _drawn(row.get("anchor_source", row["source"]))
    return any(quoted in line and "anchor" in line.lower() for line in drawn.splitlines())


def test_a_row_inside_a_page_links_to_itself_and_is_marked_where_it_is_drawn() -> None:
    wrong: list[tuple[str, str, str | None]] = []
    for surface in MAP["surfaces"]:
        own = surface.get("link")
        for row in surface["rows"]:
            link = row.get("link")
            if own is None or link is None or not link.startswith(own):
                continue
            if row.get("inside_an_item") or row.get("is_the_page"):
                if link != own:
                    wrong.append((surface["id"], row["anchor"], link))
            elif link != f"{own}/{row['anchor']}" or not _marked(row):
                wrong.append((surface["id"], row["anchor"], link))
    assert wrong == []


def test_every_page_and_settings_section_says_its_own_link() -> None:
    linked = {s["id"]: s.get("link") for s in MAP["surfaces"]}
    assert linked["settings/vault"] == "#atlas/settings/vault"
    assert linked["connectors"] == "#atlas/connectors"
    assert linked["sidebar"] is None and linked["chat"] is None


def test_every_settings_section_and_sidebar_page_has_its_place() -> None:
    surfaces = {surface["id"]: surface for surface in MAP["surfaces"]}
    for tab, title in _settings_titles().items():
        surface = surfaces[f"settings/{tab}"]
        assert surface["title"] == title
        assert all(row["path"].startswith(title) for row in surface["rows"])
    labels = {row["label"] for row in surfaces["sidebar"]["rows"]}
    pages = re.findall(r'label: "([^"]+)"', _source("shell/nav.ts"))
    shown = [p for p in pages if p not in {"Documents", "What Atlas did", "What Atlas knows"}]
    assert set(shown) <= labels


def test_the_settings_sections_are_mapped_in_the_order_the_list_shows_them() -> None:
    mapped = [s["id"] for s in MAP["surfaces"] if s["id"].startswith("settings/")]
    assert mapped == [f"settings/{tab}" for tab in _settings_tabs()]
    assert next(iter(_settings_tabs().items())) == ("account", "Account")
    assert _settings_tabs()["reach"] == "Auto-review"


def test_anchors_are_unique_within_each_surface() -> None:
    for surface in MAP["surfaces"]:
        anchors = [row["anchor"] for row in surface["rows"]]
        assert len(anchors) == len(set(anchors)), surface["id"]


def test_the_skill_names_exactly_the_maps_surfaces() -> None:
    [skill] = [s for s in catalog.catalog() if s.name == "atlas-app-map"]
    text = catalog.read_member(skill.directory, "SKILL.md").decode()
    named = set(re.findall(r"^- `([\w/-]+)`", text, re.M))
    assert named == {surface["id"] for surface in MAP["surfaces"]}
    assert "ReadUiMap" in skill.requires_tools
