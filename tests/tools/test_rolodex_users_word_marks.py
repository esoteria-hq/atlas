"""The user's word on a page is always marked as theirs: a change given `users_word` that adds
words to a page marks them **You said** (in any of the forms a model writes it) or is refused,
since that mark is what keeps a later reading from writing over them; and a page stores Left
out's why about "the user", never addressed to them (RULES.md, The user's word;
docs/adr/2026-11-03-memory-is-stored-about-the-user-and-shown-as-you.md)."""

from atlas.store.rolodex_pages import Change, read, write
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI
from tests.tools.test_rolodex_page_tools import run

PRIYA = (
    "---\nkind: person\nname: Priya Shah\nhandles: [priya@northwind.com]\nupdated: 2026-10-23\n"
    "---\n\n# Priya Shah\n\nVP Sales at Northwind.\n\nUncertainties: none.\n"
)
SAID = "Priya Shah is VP Operations at Northwind now"


def _edit(new: str, **more: str) -> dict[str, object]:
    page = read("people/priya-shah.md")
    assert page is not None
    return {
        "action": "edit",
        "path": "people/priya-shah.md",
        "version": page.version,
        "edits": [{"old": "VP Sales at Northwind.", "new": new}],
        "why": "the user's correction",
        **more,
    }


def test_the_users_word_added_to_a_page_unmarked_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")

    (unmarked,) = run(
        fake_openai,
        rpc,
        SAID,
        (
            "UpdateRolodex",
            _edit("VP Operations at Northwind (user's word, 16 Nov 2026).", users_word=SAID),
        ),
    )

    assert "**You said**" in unmarked["error"]
    assert "VP Operations" not in read("people/priya-shah.md").text  # pyright: ignore[reportOptionalMemberAccess] - the page was written above


def test_the_users_word_marked_in_any_form_is_written(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")

    for mark in ("**You said** (16 Nov):", "**You said:**", "__You said__ (16 Nov)"):
        (wrote,) = run(
            fake_openai,
            rpc,
            SAID,
            ("UpdateRolodex", _edit(f"{mark} VP Operations at Northwind.", users_word=SAID)),
        )
        assert "change" in wrote, wrote
        write(
            [Change("people/priya-shah.md", PRIYA, wrote["versions"]["people/priya-shah.md"])],
            by="atlas",
            why="back",
        )


def test_left_outs_why_addressed_to_the_user_is_refused(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")
    said = "Don't email Priya again"
    page = read("people/priya-shah.md")
    assert page is not None

    def left(why: str) -> dict[str, object]:
        text = PRIYA.replace(
            "updated:", f"left_out: {{by: user, source: chat, why: {why}}}\nupdated:"
        ).replace("Uncertainties", f"**You said** (16 Nov): {said}.\n\nUncertainties")
        return {
            "action": "write",
            "files": [{"path": "people/priya-shah.md", "text": text, "version": page.version}],
            "why": "left out",
            "users_word": said,
        }

    addressed, stored = run(
        fake_openai,
        rpc,
        said,
        ("UpdateRolodex", left("you asked that Priya not be emailed again")),
        ("UpdateRolodex", left("the user asked that Priya not be emailed again")),
    )

    assert "the user" in addressed["error"]
    assert "change" in stored, stored
