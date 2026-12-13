"""P2-C4: Rolodex manual creation (`rolodex.create`) and atomic duplicate merge."""

from __future__ import annotations

from atlas.store import rolodex_pages as pages
from tests.api.rpc import Rpc


def test_rolodex_create_and_atomic_merge_with_link_rewrite_and_undo(rpc: Rpc) -> None:
    created_co = rpc.call(
        "rolodex.create",
        {
            "kind": "company",
            "name": "Northwind Logistics",
            "domains": ["northwind.io"],
            "website": "https://northwind.io",
            "industry": "Freight",
            "relationship": "client",
            "request_key": "create-co-1",
        },
    )
    assert created_co["path"] == "companies/northwind-logistics.md"

    p1 = rpc.call(
        "rolodex.create",
        {
            "kind": "person",
            "name": "Priya Shah",
            "handles": ["priya@northwind.io"],
            "title": "VP Operations",
            "company": "Northwind Logistics",
            "relationship": "client",
            "notes": "Key executive sponsor.",
            "request_key": "create-p-1",
        },
    )
    assert p1["path"] == "people/priya-shah.md"

    p2 = rpc.call(
        "rolodex.create",
        {
            "kind": "person",
            "name": "Priya S.",
            "handles": ["priya.shah@gmail.com"],
            "notes": "Personal email from conference.",
            "request_key": "create-p-2",
        },
    )
    assert p2["path"] == "people/priya-s.md"

    # Another person page referencing the duplicate via wikilink.
    p3 = rpc.call(
        "rolodex.create",
        {
            "kind": "person",
            "name": "Leo Vance",
            "notes": "Introduced by [[people/priya-s|Priya S.]].",
            "request_key": "create-p-3",
        },
    )
    assert p3["path"] == "people/leo-vance.md"

    # Merge p2 into p1: handles/aliases/notes fold into p1, p2 deleted, p3 wikilink rewritten.
    merged = rpc.call(
        "rolodex.merge",
        {
            "keep_path": p1["path"],
            "merge_path": p2["path"],
            "request_key": "merge-1",
        },
    )
    assert merged["path"] == p1["path"]
    assert merged["merged"] == p2["path"]
    assert p3["path"] in merged["rewritten"]

    assert pages.read(p2["path"]) is None
    kept = rpc.call("rolodex.page", {"path": p1["path"]})["page"]
    assert set(kept["handles"]) == {"priya@northwind.io", "priya.shah@gmail.com"}
    assert "Personal email from conference." in kept["body"]

    leo = pages.read(p3["path"])
    assert leo is not None
    assert "[[people/priya-shah|Priya S.]]" in leo.text
    assert "[[people/priya-s|" not in leo.text

    # Single atomic commit means rolodex.undo restores the duplicate and reverts the link rewrite!
    rpc.call("rolodex.undo", {"change": merged["change"]["id"], "request_key": "undo-merge-1"})
    assert pages.read(p2["path"]) is not None
    leo_after = pages.read(p3["path"])
    assert leo_after is not None
    assert "[[people/priya-s|Priya S.]]" in leo_after.text


def test_rolodex_create_updates_index_and_merge_strips_duplicate_touches(rpc: Rpc) -> None:
    p1 = rpc.call(
        "rolodex.create",
        {
            "kind": "person",
            "name": "Dana Park",
            "handles": ["+14155550199"],
            "title": "Founder",
            "request_key": "create-dana-1",
        },
    )
    index = pages.read("index.md")
    assert index is not None
    assert "[[people/dana-park]]: Dana Park" in index.text

    p2 = rpc.call(
        "rolodex.create",
        {
            "kind": "person",
            "name": "Dana P.",
            "handles": ["dana@example.com"],
            "notes": "Met at demo day.",
            "request_key": "create-dana-2",
        },
    )
    # Give both pages Touches and a differently formatted duplicate phone handle on p2;
    # merging must keep one Touches section and dedupe handles via normal_handle.
    for path, touch, extra_handle in (
        (p1["path"], "2026-12-10 · email · Kickoff", ""),
        (p2["path"], "2026-12-09 · email · Intro", "+1 (415) 555-0199"),
    ):
        page = pages.read(path)
        assert page is not None
        text = page.text
        if extra_handle:
            text = text.replace(
                "  - dana@example.com",
                f"  - dana@example.com\n  - '{extra_handle}'",
            )
        pages.write(
            [
                pages.Change(
                    path,
                    text + f"\n\n## Touches from mail and calendar\n\n- {touch}\n",
                    page.version,
                )
            ],
            by="atlas",
            why="seed touches",
            touches=True,
            from_code=True,
        )

    rpc.call(
        "rolodex.merge",
        {"keep_path": p1["path"], "merge_path": p2["path"], "request_key": "merge-dana"},
    )
    merged = pages.read(p1["path"])
    assert merged is not None
    assert merged.text.count("## Touches from mail and calendar") == 1
    assert "Met at demo day." in merged.text
    assert merged.text.index("## Merged from Dana P.") < merged.text.index(
        "## Touches from mail and calendar"
    )
    assert merged.top is not None
    assert merged.top.handles == ("+14155550199", "dana@example.com")
