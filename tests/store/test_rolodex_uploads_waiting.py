"""Which files handed in for the Rolodex wait for a reading, through `rolodex_uploads`: a record
a stop cut short never stops the others waiting, and a later part of a file already read waits
on its own, counted with the file it continues."""

from atlas import paths
from atlas.store import rolodex_log, rolodex_pages, rolodex_uploads

HEADER = "First Name,Last Name,URL,Email Address,Company,Position,Connected On\n"
PRIYA = "Priya,Shah,https://www.linkedin.com/in/priya,,Northwind,VP,01 Jan 2024\n"
CY = "Cy,Lee,https://www.linkedin.com/in/cy,,Y,CTO,03 Jan 2024\n"


def test_a_record_cut_short_leaves_the_other_files_waiting() -> None:
    kept = rolodex_uploads.save("a.csv", "Name\nA\n", kind="csv", continues=False, now=1.0)
    cut = paths.rolodex_uploads_dir() / "u_aaaaaaaaaaaa.json"
    cut.write_text('{"id": "u_aaaaaaaaaaaa", "na', encoding="utf-8")

    assert [upload.id for upload in rolodex_uploads.waiting()] == [kept.id]
    again = rolodex_uploads.save("b.csv", "Name\nB\n", kind="csv", continues=False, now=2.0)
    assert [upload.id for upload in rolodex_uploads.waiting()] == [kept.id, again.id]


def test_a_later_part_of_a_linkedin_file_already_read_waits_on_its_own() -> None:
    rolodex_pages.ensure_folder()
    first = rolodex_uploads.save(
        "Connections.csv", HEADER + PRIYA, kind="linkedin", continues=False, now=1.0
    )
    rolodex_log.add("upload", f"{first.id} read", at="2026-10-25 10:00")

    part = rolodex_uploads.save(
        "Connections.csv", HEADER + CY, kind="linkedin", continues=True, now=2.0
    )

    assert [upload.id for upload in rolodex_uploads.waiting()] == [part.id]
    assert rolodex_uploads.rows(part) == 2
