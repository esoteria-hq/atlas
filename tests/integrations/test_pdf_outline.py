"""Tests for native PDF outline extraction (bookmarks, heading fallback, and pruning)."""

from atlas.integrations.pdf_outline import extract_outline


def test_bookmarks_produce_exact_nested_page_ranges() -> None:
    pages = [f"Page {i} content" for i in range(1, 21)]
    bookmarks = [
        (1, "ARTICLE 1. DEFINITIONS", 1),
        (2, "1.1 Scope", 1),
        (2, "1.2 Terms", 3),
        (1, "ARTICLE 2. FEES", 8),
        (2, "2.1 Late Fees", 12),
        (1, "ARTICLE 3. TERMINATION", 16),
        (1, "Invalid out of range", 99),
        (1, "   ", 5),
    ]

    outline = extract_outline(bookmarks, pages)
    assert outline.origin == "bookmarks"
    assert not outline.truncated
    formatted = outline.format()
    assert "PDF Outline (bookmarks, 20 pages):" in formatted
    assert "- ARTICLE 1. DEFINITIONS (pp. 1-7)" in formatted
    assert "  - 1.1 Scope (pp. 1-2)" in formatted
    assert "  - 1.2 Terms (pp. 3-7)" in formatted
    assert "- ARTICLE 2. FEES (pp. 8-15)" in formatted
    assert "  - 2.1 Late Fees (pp. 12-15)" in formatted
    assert "- ARTICLE 3. TERMINATION (pp. 16-20)" in formatted
    assert "Invalid out of range" not in formatted


def test_headings_fallback_strips_repeating_headers_and_table_rows() -> None:
    pages: list[str] = []
    for n in range(1, 11):
        lines = ["ACME CORP FY2026 FORM 10-K", f"Page {n} of 10"]
        if n == 1:
            lines.append("ITEM 1. BUSINESS")
        elif n == 4:
            lines.append("ITEM 3. LEGAL PROCEEDINGS")
            lines.append("REVENUE        $1,200,000        $1,500,000")
        elif n == 7:
            lines.append("Note 12 - Debt Obligations")
            lines.append("7.3 Liquidity and Capital Resources")
        lines.append(f"Body text for page {n} with enough prose.")
        pages.append("\n".join(lines))

    outline = extract_outline((), pages)
    assert outline.origin == "headings"
    formatted = outline.format()
    assert "ACME CORP" not in formatted
    assert "REVENUE" not in formatted
    assert "- ITEM 1. BUSINESS (pp. 1-3)" in formatted
    assert "- ITEM 3. LEGAL PROCEEDINGS (pp. 4-10)" in formatted
    assert "  - Note 12 - Debt Obligations (p. 7)" in formatted
    assert "  - 7.3 Liquidity and Capital Resources (pp. 7-10)" in formatted


def test_breadth_first_pruning_preserves_top_levels_on_large_outlines() -> None:
    pages = [f"Page {i}" for i in range(1, 61)]
    bookmarks: list[tuple[int, str, int]] = []
    for chapter in range(1, 16):
        start = (chapter - 1) * 4 + 1
        bookmarks.append((1, f"Chapter {chapter}", start))
        for sub in range(1, 4):
            bookmarks.append((2, f"{chapter}.{sub} Topic", start + sub - 1))
            for leaf in range(1, 5):
                bookmarks.append((3, f"{chapter}.{sub}.{leaf} Detail", start + sub - 1))

    outline = extract_outline(bookmarks, pages, max_entries=60)
    assert outline.truncated
    assert len(outline.entries) == 60
    assert all(e.level <= 2 for e in outline.entries)
    assert any(e.title == "Chapter 15" and e.end_page == 60 for e in outline.entries)


def test_single_page_and_blank_pdfs_return_empty_outline() -> None:
    assert extract_outline([(1, "Cover", 1)], ["Only page"]).format() == ""
    assert extract_outline((), ["", "   ", ""]).format() == ""


def test_pruning_keeps_shallowest_level_when_entries_start_below_level_one() -> None:
    pages = [f"Page {i}" for i in range(1, 81)]

    all_level_two = [(2, f"2.{i} Section", i) for i in range(1, 71)]
    pruned_flat = extract_outline(all_level_two, pages, max_entries=60)
    assert pruned_flat.truncated
    assert len(pruned_flat.entries) == 60
    assert pruned_flat.entries[0].title == "2.1 Section"
    assert pruned_flat.format() != ""

    nested_from_two: list[tuple[int, str, int]] = []
    for section in range(1, 11):
        start = (section - 1) * 7 + 1
        nested_from_two.append((2, f"Section {section}", start))
        for item in range(1, 8):
            nested_from_two.append((3, f"Section {section}.{item}", start + item - 1))
    pruned_nested = extract_outline(nested_from_two, pages, max_entries=60)
    assert pruned_nested.truncated
    assert len(pruned_nested.entries) == 10
    assert all(entry.level == 2 for entry in pruned_nested.entries)

    topics = [f"{a}{b}" for a in "abcdefghij" for b in "klmnopq"]
    note_pages = [
        f"Note {i} - {topics[i - 1]} Disclosure\nBody prose for note {i}." for i in range(1, 71)
    ]
    pruned_headings = extract_outline((), note_pages, max_entries=60)
    assert pruned_headings.origin == "headings"
    assert pruned_headings.truncated
    assert len(pruned_headings.entries) == 60
    assert pruned_headings.format() != ""
