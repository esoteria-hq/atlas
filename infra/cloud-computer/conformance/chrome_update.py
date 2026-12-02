"""Exercise Chrome replacement through the public updater on a disposable, stopped guest."""

import argparse
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path


def run(*command: str) -> str:
    return subprocess.check_output(command, text=True, stderr=subprocess.STDOUT).strip()


def obsolete_package(folder: Path) -> None:
    """Install our own obsolete test package, never an untrusted vendor binary."""
    package = folder / "package"
    (package / "DEBIAN").mkdir(parents=True)
    (package / "DEBIAN/control").write_text(
        "Package: google-chrome-stable\nVersion: 1.0\nArchitecture: amd64\n"
        "Maintainer: Atlas conformance <test@example.invalid>\n"
        "Description: Disposable Chrome upgrade precondition\n"
    )
    icon = Path("/usr/share/icons/hicolor/48x48/apps/google-chrome.png")
    retained_icon = package / icon.relative_to("/")
    retained_icon.parent.mkdir(parents=True)
    retained_icon.write_bytes(icon.read_bytes())
    binary = package / "usr/bin/google-chrome-stable"
    binary.parent.mkdir(parents=True)
    binary.write_text("#!/bin/sh\nprintf 'Atlas obsolete Chrome test package 1.0\\n'\n")
    binary.chmod(0o755)
    archive = folder / "obsolete.deb"
    run("dpkg-deb", "--build", "--root-owner-group", str(package), str(archive))
    run("dpkg", "--force-downgrade", "--install", str(archive))


def verify(provision: Path, source: Path) -> dict[str, object]:
    """Real dpkg, apt, official repository and public command; no mocked package manager."""
    if os.geteuid() != 0 or not Path("/etc/cloud-computer/conformance").is_file():
        raise RuntimeError("Requires a root-owned disposable conformance guest")
    if run("uname", "-m") != "x86_64":
        raise RuntimeError("Google Chrome replacement requires an x86_64 guest")
    for unit in ("cloud-computer", "cloud-computer-terminal"):
        if subprocess.run(["systemctl", "is-active", "--quiet", unit]).returncode == 0:
            raise RuntimeError("Stop the service and runner before replacing a package")
    profile = Path("/data/browser-profile/chrome-update-conformance")
    if profile.exists():
        raise RuntimeError("Synthetic profile sentinel already exists")
    sentinel = os.urandom(32)
    profile.write_bytes(sentinel)
    started = time.monotonic()
    try:
        with tempfile.TemporaryDirectory() as folder:
            obsolete_package(Path(folder))
            versions: list[str] = []
            for _ in range(2):
                run("bash", str(provision.resolve()), "update", str(source.resolve()))
                installed = run(
                    "dpkg-query", "--show", "--showformat=${Version}", "google-chrome-stable"
                )
                assert installed != "1.0", "Public updater retained the obsolete Chrome package"
                policy = run("apt-cache", "policy", "google-chrome-stable")
                assert f"Candidate: {installed}" in policy, policy
                assert "https://dl.google.com/linux/" in policy, policy
                assert run("google-chrome-stable", "--version").startswith("Google Chrome ")
                assert profile.read_bytes() == sentinel, "Updater changed browser-profile data"
                versions.append(installed)
            return {
                "installed": versions,
                "profile_retained": True,
                "seconds": round(time.monotonic() - started, 3),
            }
    finally:
        profile.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provision", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    arguments = parser.parse_args()
    print(json.dumps(verify(arguments.provision, arguments.source)))


if __name__ == "__main__":
    main()
