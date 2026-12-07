"""check_changes fails an added comment, docstring or desktop test title that names a Linear
issue or a spec's code, and passes a name that only looks like one."""

from pathlib import Path

from check_changes import problems

from tests.scripts.test_check_changes import repo_on_main, where, write
from tests.scripts.test_check_changes_comments import SPEC_CODE, dead, on_github


def test_an_added_comment_naming_a_linear_issue_or_a_spec_code_fails(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    on_github(tmp_path)
    write(
        tmp_path,
        "desktop/src/renderer/app/shell/palette-rows.ts",
        "/** A routine that runs once ends with its run (ESO-396). */\n"
        "/** What choosing it does (a starter starts its chat, FIX-SPEC-R6 S18). */\n"
        "// Fable's early look (RULINGS-AREAS S-5), one row (REDESIGN-R5 15), live (A-KEYS-7 3a).\n"
        "// Out of reach is said one way (P-R202), its lockup (V-R10), its clock (Q-R5).\n"
        "// A refusal with no key to fix it (REVIEW-1-3, CP1-4), whether kept is engine ask 41.\n"
        "// Chords macOS takes first (ADR-352), its silhouette (DESIGN-ROUND-START-TILES 2.4).\n"
        "// A site view (FIX-SPEC-CODING-1 C1-R6), as a heard notice goes (VERIFY-FIX-R205).\n"
        "// Where focus goes (FABLE-CRITERIA item 3; SAFETY-READ-B1; WALK-B1; A-HELD-3).\n"
        "// Shared words go with the next message (views ask 32).\n",
    )
    found = problems(tmp_path) or []
    assert found[:2] == [
        f"desktop/src/renderer/app/shell/palette-rows.ts:1: {dead('ESO-396', 'a Linear issue')}",
        f"desktop/src/renderer/app/shell/palette-rows.ts:2: {dead('FIX-SPEC-R6', SPEC_CODE)}",
    ]
    assert [problem.split("a comment names ")[1].split(",")[0] for problem in found[2:]] == [
        "S18",
        "RULINGS-AREAS",
        "S-5",
        "REDESIGN-R5",
        "A-KEYS-7",
        "P-R202",
        "V-R10",
        "Q-R5",
        "REVIEW-1-3",
        "CP1-4",
        "engine ask 41",
        "ADR-352",
        "DESIGN-ROUND-START-TILES",
        "FIX-SPEC-CODING-1",
        "C1-R6",
        "VERIFY-FIX-R205",
        "FABLE-CRITERIA",
        "SAFETY-READ-B1",
        "WALK-B1",
        "A-HELD-3",
        "views ask 32",
    ]


def test_an_added_comment_naming_a_specs_section_fails(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    on_github(tmp_path)
    write(
        tmp_path,
        "desktop/src/renderer/app/work/WorkPage.tsx",
        "  // A-R4, A-R23: day one is a page with no need, nothing noticed, nothing on the board\n"
        "    // M-20: a picture whose bytes fail wears its kind's 28 px glyph.\n"
        "// that acts in another app, goes into the box (S-6).\n"
        "      // R194: hover never moves the light (the black key, the say line and a spoken yes\n"
        "// The shadow tokens are a closed set (R44):\n"
        "// A list tile's waiting room is the peek's inset (M-22b); the site's state (C3-1).\n",
    )
    found = problems(tmp_path) or []
    assert [problem.split("a comment names ")[1].split(",")[0] for problem in found] == [
        "A-R4",
        "A-R23",
        "M-20",
        "S-6",
        "R194",
        "R44",
        "M-22b",
        "C3-1",
    ]
    assert found[0] == f"desktop/src/renderer/app/work/WorkPage.tsx:1: {dead('A-R4', SPEC_CODE)}"


def test_a_desktop_test_title_naming_a_spec_code_or_a_linear_issue_fails(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    on_github(tmp_path)
    write(
        tmp_path,
        "desktop/tests/renderer/app-menu.test.ts",
        'describe("one phrase for out of reach (P-R202)", () => {\n'
        '  it("lists Documents after Routines, with no key (R45)", () => {});\n'
        "  it(\n"
        '    "R97: prints only stats above zero, and none when all are zero",\n'
        "    async () => {},\n"
        "  );\n"
        '  it.each([1])("a Finding opened low on the page, %s (R20, ESO-101)", () => {});\n'
        '  it("reads a file an older app wrote as kept", () => {});\n'
        "});\n"
        'const NOTE = "a string (R45)";\n',
    )
    write(tmp_path, "desktop/src/a.ts", 'it("a call outside a test file (R45)");\n')
    found = problems(tmp_path) or []
    assert where(found) == [
        ["desktop/tests/renderer/app-menu.test.ts", "1"],
        ["desktop/tests/renderer/app-menu.test.ts", "2"],
        ["desktop/tests/renderer/app-menu.test.ts", "4"],
        ["desktop/tests/renderer/app-menu.test.ts", "7"],
        ["desktop/tests/renderer/app-menu.test.ts", "7"],
    ]
    assert found[0] == (
        f"desktop/tests/renderer/app-menu.test.ts:1: {dead('P-R202', SPEC_CODE, 'a test title')}"
    )
    assert "a test title names ESO-101, a Linear issue" in found[4]


def test_codes_that_are_no_spec_old_lines_and_strings_pass(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {"atlas/old.py": "# Read once (ESO-308, FIX-SPEC-PILL P8).\n"})
    on_github(tmp_path)
    write(tmp_path, "atlas/old.py", "# Read once (ESO-308, FIX-SPEC-PILL P8).\nx = 1\n")
    write(
        tmp_path,
        "atlas/b.py",
        '# Its short reference in its app ("ENG-412", "atlas#12", "1042").\n'
        "# The spec's variable names, in its order (SEP-1865 draft as kept on 2026-11-10).\n"
        "# A domain search asks 10 at most, Tomba's own default.\n"
        "# A vendor's W-9 or I-9, grades K-12, row N-1, a P-256 key, SHA-256 (RFC 5322).\n"
        'NOTE = "see ESO-12"\n'
        'SAID = """A string: ESO-12, FIX-SPEC-R6."""\n',
    )
    assert problems(tmp_path) == []


def test_a_bracketed_section_code_fails_as_a_spec_code(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    on_github(tmp_path)
    write(
        tmp_path,
        "atlas/a.py",
        "# The pill keeps its place (P34).\n"
        "x = 1\n"
        "# Each row says when (S29); the strip lights first (C4), then the head (H9).\n"
        "y = 2\n"
        "# Day one is a quiet page (7.1, ruling 2).\n"
        "z = 3\n"
        "# Read once (P8, V7, N4, S24).\n"
        "w = 4\n"
        "# Read twice (see R24).\n"
        "v = 5\n"
        "# The fade is one row (10.21 ruling 1).\n",
    )
    write(
        tmp_path,
        "desktop/tests/renderer/strip.test.tsx",
        'it("keeps the strip steady (S12)", () => {});\nit("R97: prints the stats", () => {});\n',
    )
    found = problems(tmp_path) or []
    assert [problem.split(" names ")[1].split(",")[0] for problem in found] == [
        "P34",
        "S29",
        "C4",
        "H9",
        "ruling 2",
        "P8",
        "V7",
        "N4",
        "S24",
        "R24",
        "10.21 ruling 1",
        "S12",
        "R97",
    ]
    assert found[0] == f"atlas/a.py:1: {dead('P34', SPEC_CODE)}"


def test_a_term_that_only_looks_like_a_section_code_passes(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    on_github(tmp_path)
    write(
        tmp_path,
        "atlas/a.py",
        "# DeepSeek R1 thinks before it answers; Cloudflare R2 holds the uploads.\n"
        "# Release R1 of the vendor SDK fixed this.\n"
        "# Waits T-1 day before the meeting; Q-1 revenue lands in the first column.\n"
        "# The F-1 visa field, an A-4 page, the B-2 field and the C-3 bracket.\n"
        "# Keys VERIFY-PEER and VERIFY-HOST come from libcurl.\n"
        "# See ADR-0003 in the upstream LangChain repo.\n"
        "# The engine asks 3 times before it gives up.\n"
        "# The user typed `(R24)` and we keep it.\n"
        "# The bucket's name (R2) is the vendor's.  allow-word: R2\n"
        "# Phone keypads put R and S on 7; R0 is no key.\n"
        "# Profiles need an M1 Mac (M1 or later).\n",
    )
    write(
        tmp_path,
        "desktop/tests/renderer/icons.test.tsx",
        'it("draws the B-52 icon", () => {});\n'
        'it("sorts R2 before R10", () => {});\n'
        'it("keeps the pill", () => {\n  render(foo)("Page (R2)");\n});\n',
    )
    assert problems(tmp_path) == []


def test_an_allow_marker_never_lets_a_linear_issue_through_and_is_not_itself_reported(
    tmp_path: Path,
) -> None:
    repo_on_main(tmp_path, {})
    write(tmp_path, "atlas/a.py", "# Read once (ESO-12).  allow-word: ESO-12\n")
    assert problems(tmp_path) == [f"atlas/a.py:1: {dead('ESO-12', 'a Linear issue')}"]


def test_a_linear_issue_in_backticks_fails(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    write(tmp_path, "atlas/a.py", "x = 1\n# The rule from `ESO-12` holds; `(R24)` is quoted.\n")
    assert problems(tmp_path) == [f"atlas/a.py:2: {dead('ESO-12', 'a Linear issue')}"]


def test_a_spec_named_by_its_section_fails_in_a_comment_and_a_test_title(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    on_github(tmp_path)
    write(
        tmp_path,
        "atlas/a.py",
        "# Per the spec section 4.2, the card holds.\n"
        "x = 1\n"
        "# Spec section 4.2 says the pill lights first.\n"
        "y = 2\n"
        "# As the spec's section 3 puts it, one light.\n"
        "z = 3\n"
        "# Per spec R12, the pill lights first.\n"
        "w = 4\n"
        "# The OpenAPI spec section 3 names the field; RFC 5322 section 3.6 the header.\n",
    )
    write(
        tmp_path,
        "desktop/tests/renderer/pill.test.tsx",
        'it("lights first, per the spec section 4.2", () => {});\n'
        'it("lights first, see the work-areas spec", () => {});\n',
    )
    found = problems(tmp_path) or []
    assert where(found) == [
        ["atlas/a.py", "1"],
        ["atlas/a.py", "3"],
        ["atlas/a.py", "5"],
        ["atlas/a.py", "7"],
        ["desktop/tests/renderer/pill.test.tsx", "1"],
        ["desktop/tests/renderer/pill.test.tsx", "2"],
    ]
    assert found[3] == f"atlas/a.py:7: {dead('R12', SPEC_CODE)}"
    assert found[4].startswith(
        'desktop/tests/renderer/pill.test.tsx:1: a test title says "spec section 4.2"'
    )


def test_a_name_with_a_capital_and_a_digit_passes(tmp_path: Path) -> None:
    """Atlas's workbook writes cells in A1 notation and its key map holds F5, F11 and F12."""
    repo_on_main(tmp_path, {})
    on_github(tmp_path)
    write(
        tmp_path,
        "atlas/a.py",
        "# Cells (A1, B2) are written as the user typed them.\n"
        "# Reload (F5) reloads the page, as in a browser; dev tools open on (F12) only in a dev\n"
        "# build, and full screen is (F11).\n"
        "# The default page size (A4) comes from the locale.\n"
        "x = 1\n"
        "# Object storage (R2) holds the uploads; the reasoning model (R1) streams first.\n"
        "y = 2\n"
        "# H1: the page's one heading; H2 opens a section.\n",
    )
    write(
        tmp_path,
        "desktop/src/renderer/board.ts",
        "const x = 1;\n// The two lanes (L1, L2) of the board.\nexport { x };\n",
    )
    write(
        tmp_path,
        "desktop/tests/renderer/reminder.test.tsx",
        'it("fires the day before (D-1)", () => {});\n'
        'it("D-1: shows yesterday\'s meetings", () => {});\n',
    )
    assert problems(tmp_path) == []


def test_the_codes_past_cleanups_removed_still_fail(tmp_path: Path) -> None:
    """Lines the comment cleanups took out, each naming a spec's section."""
    repo_on_main(tmp_path, {})
    removed = [
        "// Atlas first whenever anything does (A-R18), then today's meetings.",
        "/** What the page draws, last reported (P-R206). */",
        "// V-R20: paper-3 and well are the brand's own light neutrals.",
        "// The question is on the lit card in the window (Q-R7): no words, no check.",
        "// read, then the words, or the glyph when there are none (M-21, M-22).",
        "/** Whether the window has somewhere to go Back and Forward to (R68). */",
        "// Its bytes could not be read: its cover, never an empty cell (E-3, the live run's F3).",
        "// A card the user didn't ask for in this press (N6, P6, L5): a spoken yes decides it.",
        "// its whole sentence there (S-6). Focus goes to the box.",
        "/** The window's width: the widest sheet with room for its shadow (P7). */",
        "/** The user's Show the capsule in recordings switch (D4): off, it hides. */",
        "// Tells are never here: they never count (D2); they are on What Atlas did.",
        "/** A waiting card says when it leaves only when its time is real (V62): the moment. */",
        "// R194: hover never moves the light.",
        "// M-20, S-6: the list sorts newest first.",
        "// Read once (P8, V7, N4, S24), as the window does (4015, V7).",
        "// The rail's pages with their keys (S3); until it has, none.",
        "// What needs the user (ESO-101 D3, D4): the menu bar's menu says how many.",
    ]
    write(tmp_path, "desktop/src/renderer/a.ts", "".join(f"{line}\n" for line in removed))
    write(
        tmp_path,
        "desktop/tests/renderer/removed.test.tsx",
        'it("holds each area\'s order as the steward set it (S-9)", () => {});\n'
        'describe("a page you come back to returns to where you left it (R4, R5, R6)", () => {});\n'
        'describe("on a followed cards page, keyed to main\'s reach (R2)", () => {});\n'
        'describe("a notice\'s key (P8)", () => {});\n',
    )
    found = problems(tmp_path) or []
    failing = {(path, int(number)) for path, number in where(found)}
    assert failing == {("desktop/src/renderer/a.ts", n) for n in range(1, len(removed) + 1)} | {
        ("desktop/tests/renderer/removed.test.tsx", n) for n in range(1, 5)
    }


def test_a_linear_issue_in_lower_case_or_with_a_space_fails(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    write(
        tmp_path,
        "atlas/a.py",
        "# Per eso-123 we keep this.\nx = 1\n# Linear ESO 123 asks for this.\n",
    )
    assert problems(tmp_path) == [
        f"atlas/a.py:1: {dead('eso-123', 'a Linear issue')}",
        f"atlas/a.py:3: {dead('ESO 123', 'a Linear issue')}",
    ]


def test_a_curried_calls_string_in_a_test_is_no_title(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    write(
        tmp_path,
        "desktop/tests/renderer/page.test.tsx",
        'it("keeps the pill", () => {\n  render(foo)("Page (R2)");\n});\n'
        'it.each([[1, f(2)]])("keeps the pill (R24) %s", () => {});\n',
    )
    assert where(problems(tmp_path)) == [["desktop/tests/renderer/page.test.tsx", "4"]]
