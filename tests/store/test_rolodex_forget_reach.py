"""What a forget reaches: every line about what is forgotten, however it names them (a link to
their page, their name across a line break or with odd spacing, a company's domain), and nothing
else: not a word that is only how their address reads, not Atlas's own rules, not someone else
of the same name."""

import subprocess

from atlas import paths
from atlas.store.rolodex_forget import forget
from atlas.store.rolodex_pages import Change, first_rules, read, write


def _person(name: str, handle: str, body: str = "", extra: str = "") -> str:
    return (
        f"---\nkind: person\nname: {name}\nhandles: [{handle}]\n{extra}updated: 2026-10-23\n---\n\n"
        f"# {name}\n{body}\nUncertainties: none.\n"
    )


def _everything_in_git() -> str:
    return subprocess.run(
        ["git", "-C", str(paths.rolodex_dir()), "log", "--all", "-p", "--format=%B"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def _text(path: str) -> str:
    page = read(path)
    assert page is not None, path
    return page.text


TOM = _person("Tom Reed", "tom@northwind.com")


def test_every_link_to_a_forgotten_page_goes_index_md_s_among_them() -> None:
    priya = _person(
        "Priya Shah",
        "priya@northwind.com",
        "\n- Works with [her CFO](../people/tom-reed.md) on the pilot.\n"
        "- Reports to [[people/tom-reed|the CFO]].\n- Likes tea.\n",
    )
    write(
        [Change("people/tom-reed.md", TOM), Change("people/priya-shah.md", priya)],
        by="atlas",
        why="r",
    )
    index = read("index.md")
    assert index is not None
    entry = "- [the CFO](people/tom-reed.md): CFO at Northwind\n"
    write([Change("index.md", index.text + entry, index.version)], by="atlas", why="index")

    forget(lines=[], pages=["people/tom-reed.md"], why="the user asked")

    assert "CFO" not in _text("people/priya-shah.md")
    assert "- Likes tea." in _text("people/priya-shah.md")
    assert "tom-reed" not in _text("index.md")
    assert "tom-reed" not in _everything_in_git()


def test_a_name_across_a_line_break_or_spaced_oddly_goes_and_a_companys_domain_too() -> None:
    acme = (
        "---\nkind: company\nname: Acme Robotics\ndomains: [acme.io]\nupdated: 2026-10-23\n---\n\n"
        "# Acme Robotics\n\nUncertainties: none.\n"
    )
    note = (
        "---\n---\nFrom priya@northwind.com: I spoke with Tom\nReed yesterday.\n"
        "Tom Reed said the budget is cut.\n"
    )
    priya = _person(
        "Priya Shah",
        "priya@northwind.com",
        "\n- Spoke with Tom  Reed about the budget ([note](../raw/2026/10/gm-9.md)).\n"
        "- Spoke with Tom\n  Reed again.\n- Their vendor's site is acme.io/pricing.\n"
        "- Likes tea.\n",
    )
    write(
        [
            Change("people/tom-reed.md", TOM),
            Change("companies/acme-robotics.md", acme),
            Change("people/priya-shah.md", priya),
            Change("raw/2026/10/gm-9.md", note),
        ],
        by="atlas",
        why="reading",
    )

    forget(
        lines=[], pages=["people/tom-reed.md", "companies/acme-robotics.md"], why="the user asked"
    )

    assert read("raw/2026/10/gm-9.md") is None
    kept = _text("people/priya-shah.md")
    assert "Reed" not in kept and "acme.io" not in kept
    assert "- Likes tea." in kept
    assert "acme.io" not in _everything_in_git()


def test_a_page_named_by_its_address_takes_no_word_of_it_from_other_pages_or_the_rules() -> None:
    priya = _person(
        "Priya Shah",
        "priya@northwind.com",
        "\n- VP Sales at Northwind since 2024.\n- Likes tea.\n",
        extra="title: VP Sales\n",
    )
    write(
        [
            Change("people/sales.md", _person("sales", "sales@acme.io")),
            Change("people/priya-shah.md", priya),
        ],
        by="atlas",
        why="reading",
    )

    forget(lines=[], pages=["people/sales.md"], why="the user asked")

    assert read("people/sales.md") is None
    assert _text("people/priya-shah.md") == priya
    assert _text("RULES.md") == first_rules()


def test_atlas_s_own_rules_keep_their_lines_whatever_is_forgotten() -> None:
    northwind = (
        "---\nkind: company\nname: Northwind\ndomains: [northwind.com]\nupdated: 2026-10-23\n"
        "---\n\n# Northwind\n\nUncertainties: none.\n"
    )
    write([Change("companies/northwind.md", northwind)], by="atlas", why="reading")
    assert "Northwind" in first_rules()

    forget(lines=["Priya Shah"], pages=["companies/northwind.md"], why="the user asked")

    assert _text("RULES.md") == first_rules()


def test_someone_else_of_the_same_name_keeps_their_page_whole() -> None:
    namesake = _person("Tom Reed", "tom.reed@initech.com", "\n- Buyer at Initech.\n")
    write(
        [Change("people/tom-reed.md", TOM), Change("people/tom-reed-2.md", namesake)],
        by="atlas",
        why="reading",
    )

    forget(lines=[], pages=["people/tom-reed.md"], why="the user asked")

    assert read("people/tom-reed.md") is None
    assert _text("people/tom-reed-2.md") == namesake


def test_a_page_the_forget_finds_nothing_on_keeps_its_version() -> None:
    priya = _person("Priya Shah", "priya@northwind.com", "\n- Likes tea.\n")
    write(
        [Change("people/tom-reed.md", TOM), Change("people/priya-shah.md", priya)],
        by="atlas",
        why="r",
    )
    before = read("people/priya-shah.md")

    forget(lines=["leaving in December"], pages=["people/tom-reed.md"], why="the user asked")

    assert read("people/priya-shah.md") == before


def test_a_file_the_forget_finds_nothing_in_is_never_rewritten_under_a_reader() -> None:
    priya = _person("Priya Shah", "priya@northwind.com", "\n- Likes tea.\n")
    write(
        [Change("people/tom-reed.md", TOM), Change("people/priya-shah.md", priya)],
        by="atlas",
        why="r",
    )
    file = paths.rolodex_dir() / "people/priya-shah.md"
    before = file.stat().st_ino

    forget(lines=[], pages=["people/tom-reed.md"], why="the user asked")

    # A reader that takes no lock finds the same file all along, never a gap.
    assert file.stat().st_ino == before
