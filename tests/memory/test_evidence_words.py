"""Where a line was learned, in the words a memory read hands the model: a Glance names the
computer whose app records Glances, so a PC's user never reads of a Mac."""

import pytest

from atlas import files_computer
from atlas.files_computer import FilesComputers
from atlas.memory.evidence import said_words


@pytest.mark.parametrize(
    ("computers", "computer"),
    [
        (FilesComputers(), "Mac"),
        (FilesComputers(mac=False, commands=False, windows_app=True), "PC"),
        (FilesComputers(mac=True, windows_app=True), "computer"),
    ],
    ids=["a Mac", "a PC", "a Mac and a PC"],
)
def test_a_glance_learning_names_the_computer_whose_app_records_glances(
    monkeypatch: pytest.MonkeyPatch, computers: FilesComputers, computer: str
) -> None:
    monkeypatch.setattr(files_computer, "_computers", computers)

    assert said_words("you", "glance") == f"you said on your {computer}"
