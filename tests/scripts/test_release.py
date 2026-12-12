import subprocess
import tarfile
from pathlib import Path

import pytest
from release import build, canvas_compiler

TREE = {
    "atlas/__init__.py": "",
    "config/models.yaml": "llm: {}\n",
    "infra/server/provision-ec2.sh": "#!/bin/sh\n",
    "infra/cloud-computer/provision.sh": "#!/bin/sh\n",
    "cloud_computer/pyproject.toml": "[project]\n",
    "cloud_computer/cloud_computer/app.py": "\n",
    "cloud_computer/tests/test_app.py": "\n",
    "skills/README.md": "# Skills\n",
    ".python-version": "3.12\n",
    "pyproject.toml": "[project]\n",
    "uv.lock": "version = 1\n",
    "desktop/src/main/index.ts": "export {}\n",
    "docs/adr/2026-10-09-x.md": "# X\n",
    "tests/test_x.py": "\n",
    ".gitignore": "/dist/\ndesktop/web/dist/\n",
}


def committed_repo(root: Path) -> str:
    for rel, text in TREE.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    git = ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@localhost"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-qm", "release me"], check=True)
    return subprocess.run(
        [*git, "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()


def test_a_release_holds_what_the_server_runs_stamped_with_its_commit(tmp_path: Path) -> None:
    commit = committed_repo(tmp_path)

    with tarfile.open(build(tmp_path)) as release:
        names = set(release.getnames())
        stamp = release.extractfile(f"atlas-{commit[:12]}/RELEASE")
        assert stamp is not None
        stamped = stamp.read().decode()

    shipped = {
        "atlas/__init__.py",
        "config/models.yaml",
        "infra/server/provision-ec2.sh",
        "infra/cloud-computer/provision.sh",
        "cloud_computer/pyproject.toml",
        "cloud_computer/cloud_computer/app.py",
        "skills/README.md",
        ".python-version",
        "pyproject.toml",
        "uv.lock",
    }
    assert stamped == commit + "\n"
    assert {f"atlas-{commit[:12]}/{rel}" for rel in shipped} <= names
    top_level = {name.partition("/")[2].split("/")[0] for name in names}
    assert not top_level & {"desktop", "docs", "tests"}
    assert f"atlas-{commit[:12]}/cloud_computer/tests/test_app.py" not in names


def test_uncommitted_changes_are_refused(tmp_path: Path) -> None:
    committed_repo(tmp_path)
    (tmp_path / "atlas" / "__init__.py").write_text("x = 1\n")

    with pytest.raises(SystemExit):
        build(tmp_path)

    assert not (tmp_path / "dist").exists()


def test_changes_outside_what_ships_dont_block_a_release(tmp_path: Path) -> None:
    commit = committed_repo(tmp_path)
    (tmp_path / "desktop" / "src" / "main" / "index.ts").write_text("export const x = 1\n")

    with tarfile.open(build(tmp_path)) as release:
        names = release.getnames()

    assert f"atlas-{commit[:12]}/RELEASE" in names


def test_a_release_carries_the_websites_build_under_web(tmp_path: Path) -> None:
    commit = committed_repo(tmp_path)
    built = tmp_path / "desktop" / "web" / "dist"
    (built / "web").mkdir(parents=True)
    (built / "web" / "index.html").write_text("<!doctype html>")
    (built / "assets").mkdir()
    (built / "assets" / "index-abc.js").write_text("x")

    with tarfile.open(build(tmp_path, website=built)) as release:
        names = set(release.getnames())
        page = release.extractfile(f"atlas-{commit[:12]}/web/web/index.html")
        assert page is not None and page.read() == b"<!doctype html>"

    assert f"atlas-{commit[:12]}/web/assets/index-abc.js" in names


def test_a_release_with_the_website_needs_the_desktop_committed(tmp_path: Path) -> None:
    committed_repo(tmp_path)
    (tmp_path / "desktop" / "src" / "main" / "index.ts").write_text("export const x = 1\n")
    built = tmp_path / "built"
    built.mkdir()

    with pytest.raises(SystemExit):
        build(tmp_path, website=built)


def test_a_release_carries_the_canvas_compiler_its_kit_and_the_typescript_it_runs(
    tmp_path: Path,
) -> None:
    (tmp_path / "desktop" / "canvas").mkdir(parents=True)
    (tmp_path / "desktop" / "canvas" / "compile.mjs").write_text("x")
    (tmp_path / "desktop" / "src" / "canvas" / "kit").mkdir(parents=True)
    (tmp_path / "desktop" / "src" / "canvas" / "kit" / "index.ts").write_text("x")
    committed_repo(tmp_path)
    (tmp_path / ".git" / "info" / "exclude").write_text("node_modules/\ndesktop/out/\n")
    modules = tmp_path / "desktop" / "node_modules"
    for rel in (
        "typescript/package.json",
        "typescript/lib/typescript.js",
        "typescript/lib/lib.es2022.d.ts",
        "typescript/lib/tsserver.js",
        "typescript/lib/ja/diagnosticMessages.generated.json",
        "@types/react/index.d.ts",
        "csstype/index.d.ts",
        "../out/canvas/runtime.js",
    ):
        (modules / rel).parent.mkdir(parents=True, exist_ok=True)
        (modules / rel).write_text("x")

    with tarfile.open(build(tmp_path, canvas=canvas_compiler(tmp_path))) as release:
        names = {name.split("/", 1)[1] for name in release.getnames() if "/canvas/" in name}

    assert names == {
        "canvas/compile.mjs",
        "canvas/runtime.js",
        "canvas/kit/index.ts",
        "canvas/node_modules/typescript/package.json",
        "canvas/node_modules/typescript/lib/typescript.js",
        "canvas/node_modules/typescript/lib/lib.es2022.d.ts",
        "canvas/node_modules/@types/react/index.d.ts",
        "canvas/node_modules/csstype/index.d.ts",
    }
