"""The skill catalog is built for every model request, so it reads a package again only once
something in it has changed, and a change is never missed. A package changed in the last two
seconds is always read in full; tests of the fingerprint itself treat every file as settled. Each
root is kept on its own, so a new profile's home leaves the bundled tree as it was found, and the
bundled tree is looked at again only every few seconds."""

import os
from pathlib import Path

import pytest

from atlas.skills import catalog


def _package(home: Path, name: str, body: str = "Procedure.") -> Path:
    root = home / "skills" / name
    (root / "references").mkdir(parents=True)
    (root / "SKILL.md").write_text(f"---\nname: {name}\ndescription: A process\n---\n{body}")
    (root / "references" / "notes.md").write_text("Notes.")
    return root


def _personal(name: str) -> catalog.Skill:
    return next(s for s in catalog.catalog() if s.id == "personal:" + name)


def _reads(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    reads: list[str] = []
    read_member = catalog.read_member

    def counted(root: Path, name: str) -> bytes:
        reads.append(f"{root.name}/{name}")
        return read_member(root, name)

    monkeypatch.setattr(catalog, "read_member", counted)
    return reads


def _looked(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """The packages the catalog looks through one by one from now on."""
    looked: list[Path] = []
    fingerprint = catalog._fingerprint  # pyright: ignore[reportPrivateUsage] - the test checks the catalogue's fingerprint alone

    def counted(folder: Path) -> tuple[object, ...] | None:
        looked.append(folder)
        return fingerprint(folder)

    monkeypatch.setattr(catalog, "_fingerprint", counted)
    return looked


@pytest.fixture
def settled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(catalog, "_SETTLING_NS", 0)


@pytest.mark.usefixtures("settled")
def test_an_unchanged_package_is_not_read_again(
    isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _package(isolated_home, "steady")
    first = _personal("steady")
    reads = _reads(monkeypatch)

    assert _personal("steady") == first
    assert not [r for r in reads if r.startswith("steady/")]


def test_a_file_rewritten_at_once_at_the_same_size_gives_a_new_version(
    isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _package(isolated_home, "edited", body="Old procedure.")
    before = _personal("edited").version
    reads = _reads(monkeypatch)
    (root / "SKILL.md").write_text("---\nname: edited\ndescription: A process\n---\nNew procedure.")

    assert _personal("edited").version != before
    assert "edited/SKILL.md" in reads


@pytest.mark.usefixtures("settled")
def test_a_supporting_file_added_or_swapped_for_a_link_is_noticed(isolated_home: Path) -> None:
    root = _package(isolated_home, "growing")
    before = _personal("growing").version
    (root / "references" / "more.md").write_text("More.")
    assert _personal("growing").version != before

    (root / "references" / "more.md").unlink()
    os.symlink(isolated_home / "elsewhere.md", root / "references" / "more.md")
    assert _personal("growing").problem == "Skill files cannot be symlinks."


@pytest.mark.usefixtures("settled")
def test_an_unchanged_tree_is_not_looked_through_package_by_package_again(
    isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _package(isolated_home, "steady")
    first = catalog.catalog()
    looked = _looked(monkeypatch)

    assert catalog.catalog() == first
    assert looked == []


@pytest.mark.usefixtures("settled")
def test_another_profiles_home_doesnt_look_through_the_bundled_packages_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Each test and each profile has its own home: the bundled tree they share was looked
    # through package by package for every new one, most of a chat turn's time (2026-10-30).
    catalog.catalog()
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path / "another-home"))
    looked = _looked(monkeypatch)

    assert any(s.origin == "bundled" for s in catalog.catalog())
    assert looked == []


def test_the_bundled_packages_are_not_looked_through_again_however_many_homes_came_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Past 64 roots every listing was dropped, the bundled tree's with the homes', so a test
    # process looked through every bundled package again after every 64 tests' homes.
    catalog.catalog()
    looked = _looked(monkeypatch)
    for n in range(70):
        monkeypatch.setenv("ATLAS_HOME", str(tmp_path / f"home-{n}"))
        assert any(s.origin == "bundled" for s in catalog.catalog())

    assert looked == []


@pytest.mark.usefixtures("settled")
def test_a_bundled_package_changed_is_noticed_once_the_bundled_tree_is_looked_at_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas import paths

    shipped = _package(tmp_path, "shipped-skill", body="Old procedure.").parent
    monkeypatch.setattr(paths, "bundled_skills_dir", lambda: shipped)
    before = next(s for s in catalog.catalog() if s.origin == "bundled").version
    (shipped / "shipped-skill" / "SKILL.md").write_text(
        "---\nname: shipped-skill\ndescription: A process\n---\nNew procedure, longer."
    )
    monkeypatch.setattr(catalog, "_BUNDLED_LOOKED_AT_EVERY", 0)

    assert next(s for s in catalog.catalog() if s.origin == "bundled").version != before


@pytest.mark.usefixtures("settled")
def test_the_same_tree_still_answers_for_the_tools_offered_and_the_skills_switched_off(
    isolated_home: Path,
) -> None:
    from atlas.skills.management import set_enabled

    root = _package(isolated_home, "needy")
    (root / "SKILL.md").write_text(
        "---\nname: needy\ndescription: A process\nrequires_tools: [WebSearch]\n---\nSteps."
    )
    assert _personal("needy").enabled

    set_enabled("personal:needy", False)
    without = next(s for s in catalog.catalog(frozenset()) if s.id == "personal:needy")

    assert not _personal("needy").enabled
    assert without.problem == "Missing tools: WebSearch"


def test_300_personal_skills_leave_every_bundled_skill_scanned(isolated_home: Path) -> None:
    bundled = {s.id for s in catalog.catalog() if s.origin == "bundled"}
    for number in range(300):
        _package(isolated_home, f"mine-{number:03}")

    skills = catalog.catalog()

    assert bundled <= {s.id for s in skills}
    assert sum(s.origin == "personal" for s in skills) == 300


def test_subagent_only_must_be_true_or_false(isolated_home: Path) -> None:
    root = _package(isolated_home, "sweep")
    (root / "SKILL.md").write_text(
        "---\nname: sweep\ndescription: A process\nsubagent_only: sometimes\n---\nSweep."
    )

    assert _personal("sweep").problem == "subagent_only must be true or false."
