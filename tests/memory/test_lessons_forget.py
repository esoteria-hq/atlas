"""Forget and Forget everything cover LESSONS.md (.scratch/proactivity-lessons/spec.md, LESSONS.md):
the file, its change log and its copies lose the forgotten words, and Forget everything empties
them."""

from datetime import UTC, date, datetime

from atlas import paths
from atlas.memory import forget, lessons
from atlas.memory.lessons import Add, Evidence, Remove

NOW = datetime(2026, 11, 19, 10, 0, tzinfo=UTC)
CI = "The user leaves CI failure mail from GitHub alone."
ACME = "The user answers Acme's procurement mail the same day."
SEEN = Evidence(date(2026, 11, 3), date(2026, 11, 19), 5, 0, 2, ("ec_81",))


def written() -> None:
    lessons.edit(
        [Add("Bring less", CI, SEEN, "left alone"), Add("Keep bringing", ACME, SEEN, "acted")],
        by="review",
        now=NOW,
        forgotten=lambda _: False,
    )
    lessons.edit([Remove(CI)], by="chat", now=NOW, forgotten=lambda _: False)
    lessons.edit(
        [Add("Bring less", CI, SEEN, "again")], by="review", now=NOW, forgotten=lambda _: False
    )
    copy = paths.lessons_file().with_name("LESSONS.md.bak.20261101T000000")
    copy.write_text(f"- {CI} <!-- hand kept -->\n- Something else\n")


def test_forget_takes_the_words_out_of_the_lessons_their_log_and_copies() -> None:
    written()
    forgetting = forget.of_line(CI)
    assert "LESSONS.md" in forget.still_holding(forgetting)

    forget.purge(forgetting)

    assert forget.still_holding(forgetting) == []
    assert [line.words for line in lessons.read().lines] == [ACME]
    assert CI not in paths.lessons_log_file().read_text()
    assert ACME in paths.lessons_log_file().read_text()
    copy = paths.lessons_file().with_name("LESSONS.md.bak.20261101T000000")
    assert copy.read_text() == "- Something else\n"
    assert all(change.line is None or change.line.words != CI for change in lessons.history())


def test_forget_run_again_ends_the_same() -> None:
    written()
    forgetting = forget.of_line(CI)
    forget.purge(forgetting)
    once = (paths.lessons_file().read_text(), paths.lessons_log_file().read_text())

    forget.purge(forgetting)

    assert (paths.lessons_file().read_text(), paths.lessons_log_file().read_text()) == once


def test_forget_everything_empties_the_lessons_and_deletes_their_log_and_copies() -> None:
    written()

    assert forget.forget_all()

    assert lessons.read().lines == ()
    assert not paths.lessons_log_file().exists()
    assert not list(paths.lessons_file().parent.glob("LESSONS.md.bak.*"))
    assert lessons.removed_by_user() == []
