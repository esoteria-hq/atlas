"""scripts/install.ps1 puts Microsoft's Visual C++ runtime files beside the install's Python from
Microsoft's own download, checked as Microsoft's own files by their signature, name and version,
and fails with exit 7 and its reason when it can't; on a test PC of stand-ins
(install_ps1_harness.py). Windows only (the windows-engine workflow)."""

import functools
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
from collections.abc import Iterator
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from tests.scripts.install_ps1_harness import PARTS, Computer, call, computer, lines, stand_in
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="Windows PowerShell runs on Windows"
)


@pytest.fixture(scope="session")
def standin(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return stand_in(tmp_path_factory.mktemp("standin"))


@pytest.fixture
def pc(tmp_path: Path, standin: Path) -> Iterator[Computer]:
    yield from computer(tmp_path, standin)


PYTHON_HOME = "cpython-3.12.13-windows-x86_64-none"
RUNTIME_FILES = ["msvcp140.dll", "msvcp140_1.dll"]
RUNTIME_FLOOR = (14, 40)


def steps_fetching_runtime_from(folder: Path, url: str, *, any_signature: bool = False) -> Path:
    """This checkout's steps with the Visual C++ runtime's download at `url`; with
    `any_signature`, every file passes the signature check, for a bundle Microsoft would never
    sign."""
    shutil.copytree(PARTS, folder)
    code = folder / "code.ps1"
    steps = re.sub(r'(?m)^\$RuntimeUrl = ".*"$', f'$RuntimeUrl = "{url}"', code.read_text())
    if any_signature:
        steps += "\nfunction Test-Microsoft([string]$Path) { return $true }\n"
    code.write_text(steps)
    return folder


def burn_bundle(folder: Path, manifest: bytes | None) -> Path:
    """A bundle laid out as Burn lays out Microsoft's: a program whose .wixburn section places its
    two containers, cabinets made with Windows's makecab.exe. The first holds `manifest` as Burn's
    manifest, `0`, or no file of that name when it is None. Each cabinet holds two files: expand.exe
    names the one file of a cabinet that holds only one after the cabinet."""
    cabinets: list[bytes] = []
    contents: list[tuple[str, dict[str, bytes]]] = [
        ("ux", {"0": manifest} if manifest is not None else {"1": b"<Other />"}),
        ("attached", {"a0": b"a package"}),
    ]
    for name, files in contents:
        files = {**files, "readme": b"another file"}
        (folder / name).mkdir(parents=True)
        directives = [
            f".Set CabinetNameTemplate={name}.cab",
            f".Set DiskDirectoryTemplate={folder}",
            ".Set InfFileName=NUL",
            ".Set RptFileName=NUL",
        ]
        for inside, data in files.items():
            (folder / name / inside).write_bytes(data)
            directives.append(f'"{folder / name / inside}" "{inside}"')
        (folder / f"{name}.ddf").write_text("\n".join(directives) + "\n")
        subprocess.run(
            ["makecab.exe", "/F", str(folder / f"{name}.ddf")],
            check=True,
            capture_output=True,
            timeout=HANG_GUARD,
            cwd=folder,
        )
        cabinets.append((folder / f"{name}.cab").read_bytes())
    ux, attached = cabinets
    program = bytearray(0x200)
    program[0:2] = b"MZ"
    struct.pack_into("<I", program, 0x3C, 0x40)
    program[0x40:0x44] = b"PE\0\0"
    struct.pack_into("<H", program, 0x40 + 6, 1)
    program[0x58:0x60] = b".wixburn"
    struct.pack_into("<I", program, 0x58 + 20, 0x100)
    stub, signature = len(program), len(program) + len(ux)
    struct.pack_into(
        "<I20xI4xII4I",
        program,
        0x100,
        0x00F14300,
        stub,
        signature,
        0,
        1,
        2,
        len(ux),
        len(attached),
    )
    bundle = folder / "vc_redist.x64.exe"
    bundle.write_bytes(bytes(program) + ux + attached)
    return bundle


def python_home(pc: Computer, *dlls: tuple[str, bytes]) -> Path:
    """The Python home uv installs, holding python.exe and `dlls` (name, bytes)."""
    home = pc.install_dir / "python" / PYTHON_HOME
    home.mkdir(parents=True)
    (home / "python.exe").write_text("python")
    for name, data in dlls:
        (home / name).write_bytes(data)
    return home


def file_version(path: Path) -> tuple[int, ...]:
    said = call(
        "common",
        f"$v = [Diagnostics.FileVersionInfo]::GetVersionInfo('{path}');"
        " '{0}.{1}.{2}.{3}' -f $v.FileMajorPart, $v.FileMinorPart, $v.FileBuildPart,"
        " $v.FilePrivatePart",
    )
    return tuple(int(part) for part in said.split("."))


def signer_root(path: Path) -> str:
    """The subject of the root that `path`'s valid signature chains to, or its status."""
    return call(
        "common",
        f"$s = Get-AuthenticodeSignature -LiteralPath '{path}';"
        " if ($s.Status -ne 'Valid') { $s.Status }"
        " else { $c = New-Object Security.Cryptography.X509Certificates.X509Chain;"
        " [void]$c.Build($s.SignerCertificate);"
        " $c.ChainElements[$c.ChainElements.Count - 1].Certificate.Subject }",
    )


# Python's own vcruntime140.dll: a file Microsoft signed, at a version this test PC has.
MICROSOFT_DLL = Path(sys.base_prefix) / "vcruntime140.dll"
# Microsoft's runtime as this test PC has it installed, at the floor or newer.
SYSTEM32 = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"
# A driver Windows vouches for through its catalog of signatures, not a signature in the file.
CATALOG_SIGNED_DRIVER = SYSTEM32 / "drivers" / "beep.sys"


def test_a_runtime_download_microsoft_didnt_sign_is_refused_and_nothing_kept(
    pc: Computer, tmp_path: Path
) -> None:
    served = tmp_path / "vc_redist.x64.exe"
    served.write_bytes(b"MZ another program")
    home = python_home(pc)
    steps = steps_fetching_runtime_from(tmp_path / "steps", served.as_uri())

    refused = pc.install("-From", str(pc.source), "-Machine", ATLAS_INSTALL_PARTS=str(steps))

    assert refused.returncode == 7, refused.stdout + refused.stderr
    assert lines(refused.stdout)[-1] == [
        "failed",
        "7",
        f"couldn't get the Visual C++ runtime from Microsoft: what {served.as_uri()} served doesn't"
        " carry Microsoft's signature, so none of it was kept.",
    ]
    assert [p.name for p in home.iterdir()] == ["python.exe"]
    assert [p.name for p in (pc.install_dir / "python").iterdir()] == [PYTHON_HOME]


def test_a_runtime_download_from_an_address_that_isnt_https_is_refused_and_nothing_kept(
    pc: Computer, tmp_path: Path
) -> None:
    served = tmp_path / "served"
    served.mkdir()
    (served / "vc_redist.x64.exe").write_bytes(b"MZ another program")
    home = python_home(pc)
    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(served))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/vc_redist.x64.exe"
        steps = steps_fetching_runtime_from(tmp_path / "steps", url)

        refused = pc.install("-From", str(pc.source), "-Machine", ATLAS_INSTALL_PARTS=str(steps))
        server.shutdown()

    assert refused.returncode == 7, refused.stdout + refused.stderr
    assert lines(refused.stdout)[-1] == [
        "failed",
        "7",
        f"couldn't get the Visual C++ runtime from Microsoft: the download came from {url}, which"
        " isn't https, so none of it was kept.",
    ]
    assert [p.name for p in home.iterdir()] == ["python.exe"]
    assert [p.name for p in (pc.install_dir / "python").iterdir()] == [PYTHON_HOME]


@pytest.mark.parametrize(
    "manifest", [None, b"not xml"], ids=["no manifest", "a manifest that isn't XML"]
)
def test_a_bundle_without_a_manifest_atlas_can_read_ends_7_and_leaves_nothing(
    pc: Computer, tmp_path: Path, manifest: bytes | None
) -> None:
    bundle = burn_bundle(tmp_path / "bundle", manifest)
    home = python_home(pc)
    steps = steps_fetching_runtime_from(tmp_path / "steps", bundle.as_uri(), any_signature=True)

    refused = pc.install("-From", str(pc.source), "-Machine", ATLAS_INSTALL_PARTS=str(steps))

    assert refused.returncode == 7, refused.stdout + refused.stderr
    assert lines(refused.stdout)[-1] == [
        "failed",
        "7",
        "couldn't get the Visual C++ runtime from Microsoft: Microsoft's redistributable has no"
        " manifest Atlas can read.",
    ]
    assert [p.name for p in home.iterdir()] == ["python.exe"]
    assert [p.name for p in (pc.install_dir / "python").iterdir()] == [PYTHON_HOME]


def test_a_python_home_with_microsofts_runtime_at_the_floor_fetches_nothing(
    pc: Computer, tmp_path: Path
) -> None:
    current = {name: (SYSTEM32 / name).read_bytes() for name in RUNTIME_FILES}
    for name in RUNTIME_FILES:
        assert file_version(SYSTEM32 / name) >= RUNTIME_FLOOR, name
    home = python_home(pc, *current.items())
    served = tmp_path / "vc_redist.x64.exe"
    served.write_bytes(b"MZ another program")
    steps = steps_fetching_runtime_from(tmp_path / "steps", served.as_uri())

    installed = pc.install("-From", str(pc.source), ATLAS_INSTALL_PARTS=str(steps))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert {name: (home / name).read_bytes() for name in RUNTIME_FILES} == current
    assert sorted(p.name for p in home.iterdir()) == sorted(["python.exe", *RUNTIME_FILES])


def test_a_catalog_signed_driver_copied_over_msvcp140_is_refused(tmp_path: Path) -> None:
    """Windows vouches for its own drivers, and the third parties' it ships, through its catalog
    of signatures, which chains to Microsoft's root; Microsoft's runtime files carry Microsoft's
    signature themselves."""
    copied = tmp_path / "msvcp140.dll"
    shutil.copy(CATALOG_SIGNED_DRIVER, copied)

    said = call("code", f"Get-RuntimeFileProblem '{copied}' ([version]'0.0')")

    assert said == (
        "the msvcp140.dll in Microsoft's redistributable doesn't carry Microsoft's signature"
    )


def test_a_microsoft_file_by_another_name_is_refused(tmp_path: Path) -> None:
    copied = tmp_path / "msvcp140.dll"
    shutil.copy(MICROSOFT_DLL, copied)

    said = call("code", f"Get-RuntimeFileProblem '{copied}' ([version]'0.0')")

    assert said == (
        "the msvcp140.dll in Microsoft's redistributable is Microsoft Corporation's"
        " vcruntime140.dll"
    )


def test_a_microsoft_file_older_than_the_floor_is_refused_with_its_version() -> None:
    version = ".".join(str(part) for part in file_version(MICROSOFT_DLL))

    said = call("code", f"Get-RuntimeFileProblem '{MICROSOFT_DLL}' ([version]'99.0')")

    assert said == f"Microsoft's vcruntime140.dll is {version}, older than the 99.0 Atlas needs"
    assert call("code", f"Get-RuntimeFileProblem '{MICROSOFT_DLL}' ([version]'14.0')") == ""


def test_the_runtime_comes_from_microsoft_and_only_the_files_python_lacks_go_beside_it(
    pc: Computer,
) -> None:
    """Microsoft's real download, so this test needs the internet: a Python home with its own
    vcruntime140.dll and a msvcp140.dll older than the floor (one with no version) gets Microsoft's
    msvcp140.dll and msvcp140_1.dll, signed by Microsoft at the floor or newer, and nothing else."""
    own = MICROSOFT_DLL.read_bytes()
    home = python_home(pc, ("vcruntime140.dll", own), ("msvcp140.dll", b"an old runtime"))

    installed = pc.install("-From", str(pc.source))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert sorted(p.name for p in home.iterdir()) == sorted(
        ["python.exe", "vcruntime140.dll", *RUNTIME_FILES]
    )
    assert (home / "vcruntime140.dll").read_bytes() == own
    for name in RUNTIME_FILES:
        assert file_version(home / name) >= RUNTIME_FLOOR, name
        assert signer_root(home / name).startswith("CN=Microsoft Root Certificate Authority"), name
    assert [p.name for p in (pc.install_dir / "python").iterdir()] == [PYTHON_HOME]


def test_a_python_home_with_only_msvcp140_gets_msvcp140_1_from_microsoft(pc: Computer) -> None:
    """Microsoft's real download, so this test needs the internet."""
    assert file_version(SYSTEM32 / "msvcp140.dll") >= RUNTIME_FLOOR
    home = python_home(pc, ("msvcp140.dll", (SYSTEM32 / "msvcp140.dll").read_bytes()))

    installed = pc.install("-From", str(pc.source))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert sorted(p.name for p in home.iterdir()) == sorted(["python.exe", *RUNTIME_FILES])
    for name in RUNTIME_FILES:
        assert file_version(home / name) >= RUNTIME_FLOOR, name
        assert signer_root(home / name).startswith("CN=Microsoft Root Certificate Authority"), name
