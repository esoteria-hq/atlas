"""scripts/install.ps1 puts Microsoft's Visual C++ runtime files beside the install's Python from
Microsoft's own download, checked as Microsoft's own x64 files by their signature, name, version
and processor, and fails with exit 7 and its reason when it can't; on a test PC of stand-ins
(install_ps1_harness.py). Windows only (the windows-engine workflow)."""

import functools
import os
import platform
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


def install_steps(
    folder: Path,
    *,
    url: str | None = None,
    any_signature: bool = False,
    catalog: str | None = None,
) -> Path:
    """This checkout's steps, with the Visual C++ runtime's download at `url` instead of
    Microsoft's; with `any_signature`, every file passes the signature check, for a bundle
    Microsoft would never sign; with `catalog`, see `catalog_vouches_for`."""
    shutil.copytree(PARTS, folder)
    code = folder / "code.ps1"
    steps = code.read_text()
    if url is not None:
        steps = re.sub(r'(?m)^\$RuntimeUrl = ".*"$', f'$RuntimeUrl = "{url}"', steps)
    if any_signature:
        steps += "\nfunction Test-Microsoft { return $true }\n"
    if catalog is not None:
        steps += f"\n{catalog_vouches_for(catalog)}\n"
    code.write_text(steps)
    return folder


def catalog_vouches_for(pattern: str) -> str:
    """PowerShell under which each file named like `pattern` with a valid signature reports it as
    a Windows catalog's, as Windows does for a file whose hash a catalog on the PC lists, whatever
    the file carries itself."""
    return (
        "function Get-AuthenticodeSignature([string]$LiteralPath) {"
        " $s = Microsoft.PowerShell.Security\\Get-AuthenticodeSignature -LiteralPath $LiteralPath;"
        f" if ($s.Status -ne 'Valid' -or (Split-Path -Leaf $LiteralPath) -notlike '{pattern}')"
        " { return $s };"
        " [pscustomobject]@{ Status = $s.Status; SignatureType = 'Catalog';"
        " SignerCertificate = $s.SignerCertificate } }"
    )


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
# Where 64-bit Windows keeps its 32-bit system files, x86's build of the runtime among them.
SYSWOW64 = SYSTEM32.parent / "SysWOW64"
X86, X64 = 0x014C, 0x8664
# Microsoft's runtime files, as Windows reports them when a catalog on the PC lists their hashes.
CATALOGED_RUNTIME = "msvcp140*.dll"


def machine(path: Path) -> int:
    """The processor `path` is built for: its PE header's Machine field."""
    data = path.read_bytes()
    (header,) = struct.unpack_from("<I", data, 0x3C)
    (kind,) = struct.unpack_from("<H", data, header + 4)
    return kind


def catalog_signed_third_party_driver() -> tuple[Path, str, str]:
    """A driver Windows ships for another maker and vouches for through its catalog, which chains
    to Microsoft's root, with its maker and its own name: Windows ships some on every PC."""
    said = call(
        "common",
        '$d = Get-ChildItem "$env:SystemRoot\\System32\\DriverStore\\FileRepository\\*\\*.sys" |'
        " Sort-Object FullName |"
        " Where-Object { $_.VersionInfo.OriginalFilename -and $_.VersionInfo.CompanyName -and"
        " $_.VersionInfo.CompanyName -ne 'Microsoft Corporation' } |"
        " Where-Object { $s = Get-AuthenticodeSignature -LiteralPath $_.FullName;"
        " $s.Status -eq 'Valid' -and $s.SignatureType -eq 'Catalog' } |"
        " Select-Object -First 1;"
        " $d.FullName; $d.VersionInfo.CompanyName; $d.VersionInfo.OriginalFilename",
    )
    path, company, name = said.splitlines()
    return Path(path), company, name


def test_a_runtime_download_microsoft_didnt_sign_is_refused_and_nothing_kept(
    pc: Computer, tmp_path: Path
) -> None:
    served = tmp_path / "vc_redist.x64.exe"
    served.write_bytes(b"MZ another program")
    home = python_home(pc)
    steps = install_steps(tmp_path / "steps", url=served.as_uri())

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
        steps = install_steps(tmp_path / "steps", url=url)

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
    steps = install_steps(tmp_path / "steps", url=bundle.as_uri(), any_signature=True)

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


@pytest.mark.skipif(
    platform.machine() == "ARM64",
    reason="an ARM PC's System32 runtime files are ARM's, which x64 Python can't load",
)
@pytest.mark.parametrize(
    "catalog", [None, CATALOGED_RUNTIME], ids=["signed in itself", "vouched for by a catalog"]
)
def test_a_python_home_with_microsofts_runtime_at_the_floor_fetches_nothing(
    pc: Computer, tmp_path: Path, catalog: str | None
) -> None:
    current = {name: (SYSTEM32 / name).read_bytes() for name in RUNTIME_FILES}
    for name in RUNTIME_FILES:
        assert file_version(SYSTEM32 / name) >= RUNTIME_FLOOR, name
    home = python_home(pc, *current.items())
    served = tmp_path / "vc_redist.x64.exe"
    served.write_bytes(b"MZ another program")
    steps = install_steps(tmp_path / "steps", url=served.as_uri(), catalog=catalog)

    installed = pc.install("-From", str(pc.source), ATLAS_INSTALL_PARTS=str(steps))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert {name: (home / name).read_bytes() for name in RUNTIME_FILES} == current
    assert sorted(p.name for p in home.iterdir()) == sorted(["python.exe", *RUNTIME_FILES])


def test_a_catalog_signed_third_party_driver_copied_over_msvcp140_is_refused(
    tmp_path: Path,
) -> None:
    driver, company, name = catalog_signed_third_party_driver()
    copied = tmp_path / "msvcp140.dll"
    shutil.copy(driver, copied)

    said = call("code", f"Get-RuntimeFileProblem '{copied}' ([version]'0.0')")

    assert said == f"the msvcp140.dll in Microsoft's redistributable is {company}'s {name}"


def test_a_download_vouched_for_only_by_a_catalog_is_refused_and_nothing_kept(
    pc: Computer, tmp_path: Path
) -> None:
    """The download names no file inside it, so only a signature of its own makes it
    Microsoft's."""
    served = tmp_path / "vc_redist.x64.exe"
    shutil.copy(SYSTEM32 / "msvcp140.dll", served)
    home = python_home(pc)
    steps = install_steps(tmp_path / "steps", url=served.as_uri(), catalog=served.name)

    refused = pc.install("-From", str(pc.source), "-Machine", ATLAS_INSTALL_PARTS=str(steps))

    assert refused.returncode == 7, refused.stdout + refused.stderr
    assert lines(refused.stdout)[-1] == [
        "failed",
        "7",
        f"couldn't get the Visual C++ runtime from Microsoft: what {served.as_uri()} served doesn't"
        " carry Microsoft's signature, so none of it was kept.",
    ]
    assert [p.name for p in home.iterdir()] == ["python.exe"]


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


@pytest.mark.parametrize(
    "catalog", [None, CATALOGED_RUNTIME], ids=["signed in itself", "vouched for by a catalog"]
)
def test_the_runtime_comes_from_microsoft_and_only_the_files_python_lacks_go_beside_it(
    pc: Computer, tmp_path: Path, catalog: str | None
) -> None:
    """Microsoft's real download, so this test needs the internet: a Python home with its own
    vcruntime140.dll and a msvcp140.dll older than the floor (one with no version) gets Microsoft's
    msvcp140.dll and msvcp140_1.dll, signed by Microsoft at the floor or newer, and nothing else."""
    own = MICROSOFT_DLL.read_bytes()
    home = python_home(pc, ("vcruntime140.dll", own), ("msvcp140.dll", b"an old runtime"))
    steps = install_steps(tmp_path / "steps", catalog=catalog)

    installed = pc.install("-From", str(pc.source), ATLAS_INSTALL_PARTS=str(steps))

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


def test_microsofts_runtime_built_for_x86_is_replaced_with_x64s_from_microsoft(
    pc: Computer,
) -> None:
    """Microsoft's real download, so this test needs the internet. Windows's own x86
    msvcp140.dll is Microsoft's, by its name and at the floor, but x64 Python can't load it."""
    x86 = SYSWOW64 / "msvcp140.dll"
    assert machine(x86) == X86
    assert file_version(x86) >= RUNTIME_FLOOR
    home = python_home(
        pc,
        ("msvcp140.dll", x86.read_bytes()),
        ("msvcp140_1.dll", (SYSTEM32 / "msvcp140_1.dll").read_bytes()),
    )

    installed = pc.install("-From", str(pc.source))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    for name in RUNTIME_FILES:
        assert machine(home / name) == X64, name
        assert file_version(home / name) >= RUNTIME_FLOOR, name
        assert signer_root(home / name).startswith("CN=Microsoft Root Certificate Authority"), name
