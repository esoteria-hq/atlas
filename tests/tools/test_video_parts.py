"""Engine helpers that locate external tools on paths.PROGRAMS pass the resolved executable path
so Windows CreateProcessW finds tools outside the parent process's PATH."""

import subprocess
from pathlib import Path

import pytest

from atlas import paths
from atlas.integrations import document_office
from atlas.tools import video_parts


def _fake_program(folder: Path, name: str) -> Path:
    program = folder / name
    program.write_text("#!/bin/sh\n", encoding="utf-8")
    program.chmod(0o755)
    return program


def test_video_parts_passes_resolved_paths_from_programs_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tools_dir = tmp_path / "tools"
    tools_dir.mkdir()
    ffmpeg = _fake_program(tools_dir, "ffmpeg")
    ffprobe = _fake_program(tools_dir, "ffprobe")
    monkeypatch.setattr(paths, "PROGRAMS", str(tools_dir))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))

    seen: list[list[str]] = []

    def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        seen.append(command)
        if command[0] == str(ffprobe):
            duration = "600.0\n" if "part-" in command[-1] else "1500.0\n"
            return subprocess.CompletedProcess(command, 0, stdout=duration, stderr="")
        if command[0] == str(ffmpeg):
            pattern = Path(command[-1])
            (pattern.parent / "part-000.mp4").write_bytes(b"short")
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
        raise AssertionError(f"bare executable passed: {command[0]!r}")

    monkeypatch.setattr(video_parts.subprocess, "run", fake_run)

    assert video_parts.cuts()
    found = video_parts.parts(b"x" * 100, most_bytes=50)
    assert len(found) == 1
    assert seen[0][0] == str(ffprobe)
    assert seen[1][0] == str(ffmpeg)


def test_document_office_looks_up_libreoffice_and_pdftoppm_on_paths_programs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tools_dir = tmp_path / "office-tools"
    tools_dir.mkdir()
    soffice = _fake_program(tools_dir, "soffice")
    pdftoppm = _fake_program(tools_dir, "pdftoppm")
    monkeypatch.setattr(paths, "PROGRAMS", str(tools_dir))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))

    seen_office: list[str] = []

    def fake_office_run(
        executable: str, profile: Path, source: Path, suffix: str, destination: Path
    ) -> bool:
        seen_office.append(executable)
        (destination / f"{source.stem}.{suffix}").write_bytes(b"%PDF-1.4\n")
        return True

    def no_started_profile(_exe: str) -> Path | None:
        return None

    monkeypatch.setattr(document_office, "_started_profile", no_started_profile)
    monkeypatch.setattr(document_office, "_run", fake_office_run)

    source = tmp_path / "note.txt"
    source.write_text("hello", encoding="utf-8")
    out = tmp_path / "out"
    out.mkdir()
    converted = document_office.convert(source, "pdf", out)
    assert converted.is_file()
    assert seen_office == [str(soffice)]

    seen_poppler: list[list[str]] = []

    def fake_poppler(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        seen_poppler.append(command)
        return subprocess.CompletedProcess(command, 1)

    monkeypatch.setattr(document_office.subprocess, "run", fake_poppler)
    pdf = tmp_path / "sample.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")

    class _FakeReader:
        pages = [object()]

    def fake_reader(_p: Path) -> _FakeReader:
        return _FakeReader()

    monkeypatch.setattr("pypdf.PdfReader", fake_reader)

    with pytest.raises(ValueError, match="Page rendering failed"):
        document_office.render(pdf, out)
    assert seen_poppler and seen_poppler[0][0] == str(pdftoppm)
