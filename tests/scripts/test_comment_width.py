"""An added comment line in the desktop's code fits in 100 characters, as Python's lines do."""

from comment_width import problems

LONG = "// " + "the drawer shows the code to type on GitHub's page, " * 2


def test_an_added_comment_line_past_100_characters_names_the_fix() -> None:
    assert len(LONG) > 100
    found = problems({"desktop/src/renderer/app/connectors/ConsentSheet.tsx": [(3, LONG)]})

    assert found == [
        f"desktop/src/renderer/app/connectors/ConsentSheet.tsx:3: a comment line of {len(LONG)} "
        "characters: rewrap the comment at 100 (the formatter leaves comments as written)"
    ]


def test_block_comment_lines_count_and_code_urls_and_other_files_do_not() -> None:
    block = " * " + "x" * 120
    assert problems({"desktop/src/a.ts": [(1, block)]}) != []
    assert problems({"desktop/src/a.ts": [(1, "const a = '" + "x" * 120 + "';")]}) == []
    assert problems({"desktop/src/a.ts": [(1, "// see https://example.com/" + "x" * 100)]}) == []
    assert problems({"atlas/a.py": [(1, LONG)]}) == []
    directive = "// eslint-disable-next-line tests/wait-reads-at-once -- " + "why " * 20
    assert problems({"desktop/tests/a.test.tsx": [(1, directive)]}) == []
    assert problems({"desktop/src/a.ts": [(1, "// short")]}) == []


def test_the_generated_contract_types_are_left_to_their_generator() -> None:
    assert problems({"desktop/src/contract/generated.ts": [(1, LONG)]}) == []
