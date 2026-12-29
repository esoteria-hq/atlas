"""Which files handed in for the Rolodex wait for a reading, through `rolodex_uploads`: a record
a stop cut short never stops the others waiting, and a later part of a file already read waits
on its own, counted with the file it continues."""

from atlas import paths
from atlas.store import rolodex_uploads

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
