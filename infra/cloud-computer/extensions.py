"""Fetch the Chrome extensions the cloud computer's Chrome runs: two that browser-use runs by
default (its BrowserProfile's enable_default_extensions), uBlock Origin Lite, so ad frames and
trackers don't slow pages or stand in the way, and I still don't care about cookies, so consent
banners don't cover them; and the password managers 1Password and Bitwarden, which the user signs
in to once. Each is unpacked into <folder>/<name> from Google's own update service, as
browser-use fetches them; one already there is kept. A failed fetch leaves Chrome without that
one, never broken.

A package is unpacked only when its publisher's signature over it checks out and that publisher's
key is the one its store ID names, and the key is written into its manifest: Chrome names an
unpacked extension by that key, so it keeps its store ID (and with it its storage, and what its own
website knows it by) wherever its folder is.

usage: extensions.py <folder>
"""

import base64
import hashlib
import io
import json
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

EXTENSIONS = {
    "ublock-origin-lite": "ddkjiahejlhfcafbddmgiahcphecmpfh",
    "i-still-dont-care-about-cookies": "edibdbjcniadpccecjdfdjjppcpchdlm",
    "1password": "aeblfdkhhhdcdjpifhhbdiojplfjncoa",
    "bitwarden": "nngceckbapebfimnlniiiahkandclblb",
}
_URL = (
    "https://clients2.google.com/service/update2/crx?response=redirect&prodversion={chrome}"
    "&acceptformat=crx3&x=id%3D{id}%26uc"
)
# The update service answers nothing for an extension newer than the Chrome asking (1Password
# needs Chrome 140), so it is asked as the installed Chrome; as this one where none answers.
_CHROME = "156"
# What a CRX3 publisher signs: these words, the signed header's length and bytes, then the zip.
_SIGNED = b"CRX3 SignedData\x00"
# DER's DigestInfo prefix for SHA-256, which an RSA PKCS #1 v1.5 signature wraps the digest in.
_SHA256_INFO = bytes.fromhex("3031300d060960864801650304020105000420")


def unpacked(crx: bytes, into: Path, ext_id: str) -> None:
    """A CRX3 file's zip, unpacked into `into`, its publisher's key in its manifest. ValueError,
    nothing unpacked, unless the package is extension `ext_id`'s, signed by that publisher."""
    if crx[:4] != b"Cr24" or struct.unpack("<I", crx[4:8])[0] != 3:
        raise ValueError("not a CRX3 extension")
    size = struct.unpack("<I", crx[8:12])[0]
    header, archive = _fields(crx[12 : 12 + size]), crx[12 + size :]
    signed_data = next((value for number, value in header if number == 10000), b"")
    named = next((value for number, value in _fields(signed_data) if number == 1), b"")
    if _id(named) != ext_id:
        raise ValueError(f"the package is not the extension {ext_id}")
    signed = _SIGNED + struct.pack("<I", len(signed_data)) + signed_data + archive
    for number, proof in header:
        parts = dict(_fields(proof)) if number == 2 else {}
        key = parts.get(1, b"")
        if hashlib.sha256(key).digest()[:16] == named and _verified(key, parts.get(2, b""), signed):
            break
    else:
        raise ValueError("the publisher's signature over the package doesn't check out")
    with zipfile.ZipFile(io.BytesIO(archive)) as zipped:
        zipped.extractall(into)
    manifest = json.loads((into / "manifest.json").read_text())
    if manifest.get("manifest_version") != 3:
        raise ValueError("Chrome runs only Manifest V3 extensions")
    manifest["key"] = base64.b64encode(key).decode()
    (into / "manifest.json").write_text(json.dumps(manifest))


def fetch(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    chrome = _chrome_version()
    for name, ext_id in EXTENSIONS.items():
        target = folder / name
        if (target / "manifest.json").exists():
            continue
        try:
            with urllib.request.urlopen(
                _URL.format(id=ext_id, chrome=chrome), timeout=120
            ) as response:
                crx = response.read()
            staging = Path(tempfile.mkdtemp(dir=folder, prefix=f".{name}-"))
            unpacked(crx, staging, ext_id)
            staging.rename(target)
            print(
                f"extension {name}: {json.loads((target / 'manifest.json').read_text())['version']}"
            )
        except (OSError, ValueError, zipfile.BadZipFile) as error:
            print(f"extension {name} not fetched: {error}", file=sys.stderr)
            for leftover in folder.glob(f".{name}-*"):
                shutil.rmtree(leftover, ignore_errors=True)


def _chrome_version() -> str:
    for chrome in ("google-chrome-stable", "chromium"):
        try:
            said = subprocess.run(
                [chrome, "--version"], capture_output=True, text=True, timeout=30, check=False
            ).stdout
        except OSError:
            continue
        if found := re.search(r"(\d+)\.\d+\.\d+", said):
            return found.group(1)
    return _CHROME


def _id(named: bytes) -> str:
    """An extension's ID as Chrome writes it: 16 bytes of its key's hash, a letter a-p a digit."""
    return "".join(chr(ord("a") + int(digit, 16)) for digit in named.hex())


def _fields(message: bytes) -> list[tuple[int, bytes]]:
    """A protocol-buffer message's length-delimited fields, in order (all a CRX3 header holds)."""
    found: list[tuple[int, bytes]] = []
    at = 0
    while at < len(message):
        tag, at = _varint(message, at)
        if tag & 7 != 2:
            raise ValueError("not a CRX3 header")
        size, at = _varint(message, at)
        found.append((tag >> 3, message[at : at + size]))
        at += size
    return found


def _varint(data: bytes, at: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        if at >= len(data):
            raise ValueError("not a CRX3 header")
        byte = data[at]
        at += 1
        value |= (byte & 0x7F) << shift
        shift += 7
        if not byte & 0x80:
            return value, at


def _verified(public_key: bytes, signature: bytes, signed: bytes) -> bool:
    """Whether `signature` is RSA PKCS #1 v1.5 with SHA-256 over `signed` by `public_key` (DER
    SubjectPublicKeyInfo), checked with the standard library alone: the machine's own Python."""
    try:
        modulus, exponent = _rsa_numbers(public_key)
    except (ValueError, IndexError):
        return False
    size = (modulus.bit_length() + 7) // 8
    if len(signature) != size:
        return False
    opened = pow(int.from_bytes(signature, "big"), exponent, modulus).to_bytes(size, "big")
    digest = _SHA256_INFO + hashlib.sha256(signed).digest()
    return opened == b"\x00\x01" + b"\xff" * (size - len(digest) - 3) + b"\x00" + digest


def _rsa_numbers(spki: bytes) -> tuple[int, int]:
    """The modulus and exponent of an RSA SubjectPublicKeyInfo."""
    outer, _ = _der(spki, 0, 0x30)
    _, at = _der(outer, 0, 0x30)  # the algorithm
    bits, _ = _der(outer, at, 0x03)
    key, _ = _der(bits[1:], 0, 0x30)
    modulus, at = _der(key, 0, 0x02)
    exponent, _ = _der(key, at, 0x02)
    return int.from_bytes(modulus, "big"), int.from_bytes(exponent, "big")


def _der(data: bytes, at: int, tag: int) -> tuple[bytes, int]:
    """The DER element at `at`, which must have `tag`: its contents and where the next begins."""
    if data[at] != tag:
        raise ValueError("unexpected DER element")
    size, at = data[at + 1], at + 2
    if size & 0x80:
        count = size & 0x7F
        size, at = int.from_bytes(data[at : at + count], "big"), at + count
    return data[at : at + size], at + size


if __name__ == "__main__":
    fetch(Path(sys.argv[1]))
