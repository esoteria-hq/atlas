"""Unit tests for bounded unified diffs between Doc and Canvas versions."""

from atlas.api.version_diff import DIFF_LINE_LIMIT, diff_versions


def test_identical_versions_have_zero_diff_lines() -> None:
    result = diff_versions("hello\nworld\n", "hello\nworld\n", from_version=1, to_version=2)

    assert (result.added, result.removed, result.lines, result.truncated) == (0, 0, [], False)


def test_large_diff_bounds_lines_and_keeps_full_counts() -> None:
    before = "\n".join(f"old-{i}" for i in range(DIFF_LINE_LIMIT + 50))
    after = "\n".join(f"new-{i}" for i in range(DIFF_LINE_LIMIT + 50))

    result = diff_versions(before, after, from_version=1, to_version=2)

    assert result.truncated is True
    assert len(result.lines) == DIFF_LINE_LIMIT
    assert result.added == DIFF_LINE_LIMIT + 50
    assert result.removed == DIFF_LINE_LIMIT + 50
