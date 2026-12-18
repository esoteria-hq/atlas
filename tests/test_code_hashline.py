import pytest

from atlas.code_hashline import (
    HashlineEdit,
    HashlineMismatchError,
    apply_exact_edit,
    apply_hashline_edits,
    format_hashlines,
    line_hash,
    unified_diff,
)


def test_line_hash_matches_fnv1a_32bit_folded_spec() -> None:
    # Empty string: offset basis 0x811c9dc5 -> 0x81 ^ 0x1c ^ 0x9d ^ 0xc5 == 0xc5
    assert line_hash("") == "c5"
    # Trailing CR is stripped so CRLF and LF produce identical anchors.
    assert line_hash("hello world") == line_hash("hello world\r")
    assert len(line_hash("def foo(x: int) -> int:")) == 2
    assert line_hash("café") == line_hash("café\r")


def test_format_hashlines_numbers_and_hashes_each_line() -> None:
    formatted = format_hashlines(["alpha", "beta"], start_line=10)
    assert formatted == f"10:{line_hash('alpha')}|alpha\n11:{line_hash('beta')}|beta"

    with pytest.raises(ValueError, match="start_line must be >= 1"):
        format_hashlines(["a"], start_line=0)


def test_apply_hashline_edits_replace_insert_delete_bottom_up() -> None:
    original = "one\ntwo\nthree\nfour\nfive\n"
    h1, h2, h3, h4, h5 = (line_hash(x) for x in ("one", "two", "three", "four", "five"))

    updated = apply_hashline_edits(
        original,
        [
            HashlineEdit(op="insert_after", start_ref=f"1:{h1}", content="one-and-half"),
            HashlineEdit(
                op="replace", start_ref=f"2:{h2}", end_ref=f"3:{h3}", content="TWO\nTHREE"
            ),
            HashlineEdit(op="delete", start_ref=f"5:{h5}"),
        ],
    )
    assert updated == "one\none-and-half\nTWO\nTHREE\nfour\n"
    assert h4 == line_hash("four")


def test_apply_hashline_edits_preserves_crlf_and_no_trailing_newline() -> None:
    original = "a\r\nb\r\nc"
    hb = line_hash("b")
    updated = apply_hashline_edits(
        original,
        [HashlineEdit(op="replace", start_ref=f"2:{hb}", content="B1\nB2\n")],
    )
    assert updated == "a\r\nB1\r\nB2\r\nc"


def test_apply_hashline_edits_validates_all_refs_and_returns_fresh_snippets() -> None:
    original = "l1\nl2\nl3\nl4\nl5\n"
    h1 = line_hash("l1")
    wrong = "00" if line_hash("l3") != "00" else "ff"

    with pytest.raises(HashlineMismatchError) as exc_info:
        apply_hashline_edits(
            original,
            [
                HashlineEdit(op="replace", start_ref=f"1:{h1}", content="CHANGED"),
                HashlineEdit(op="replace", start_ref=f"3:{wrong}", content="NEVER"),
            ],
        )

    err = exc_info.value
    assert "line 3 hash mismatch" in str(err)
    assert f"3:{line_hash('l3')}|l3" in err.snippets
    assert f"2:{line_hash('l2')}|l2" in err.snippets
    assert f"4:{line_hash('l4')}|l4" in err.snippets


def test_apply_hashline_edits_rejects_out_of_range_and_overlaps() -> None:
    original = "a\nb\nc\n"
    ha, hb, hc = (line_hash(x) for x in ("a", "b", "c"))

    with pytest.raises(HashlineMismatchError, match="out of range"):
        apply_hashline_edits(original, [HashlineEdit(op="delete", start_ref="9:aa")])

    with pytest.raises(ValueError, match="Overlapping"):
        apply_hashline_edits(
            original,
            [
                HashlineEdit(op="replace", start_ref=f"1:{ha}", end_ref=f"2:{hb}", content="x"),
                HashlineEdit(op="delete", start_ref=f"2:{hb}", end_ref=f"3:{hc}"),
            ],
        )

    with pytest.raises(ValueError, match="Overlapping"):
        apply_hashline_edits(
            original,
            [
                HashlineEdit(op="insert_after", start_ref=f"1:{ha}", content="x"),
                HashlineEdit(op="insert_after", start_ref=f"1:{ha}", content="y"),
            ],
        )


def test_apply_exact_edit_unique_and_replace_all() -> None:
    assert apply_exact_edit("foo bar foo", "bar", "baz") == "foo baz foo"
    assert apply_exact_edit("foo bar foo", "foo", "qux", replace_all=True) == "qux bar qux"

    with pytest.raises(ValueError, match="matched 2 places"):
        apply_exact_edit("foo bar foo", "foo", "qux")

    with pytest.raises(ValueError, match="not found"):
        apply_exact_edit("foo", "missing", "x")

    with pytest.raises(ValueError, match="non-empty"):
        apply_exact_edit("foo", "", "x")


def test_unified_diff_counts_added_and_removed_lines() -> None:
    diff, added, removed = unified_diff("src/app.py", "a\nb\nc\n", "a\nB1\nB2\nc\n")
    assert "--- a/src/app.py" in diff
    assert "+++ b/src/app.py" in diff
    assert added == 2
    assert removed == 1

    empty_diff, empty_add, empty_rem = unified_diff("same.py", "x\n", "x\n")
    assert empty_diff == ""
    assert empty_add == 0
    assert empty_rem == 0
