"""The cloud computer's setup unpacks a Chrome extension only when its package is signed by the
publisher whose key names it, and keeps that key, so Chrome loads it under its store ID."""

import base64
import hashlib
import importlib.util
import io
import json
import struct
import zipfile
from pathlib import Path
from types import ModuleType

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

SETUP = Path(__file__).parents[2] / "infra/cloud-computer/extensions.py"


@pytest.fixture(scope="module")
def extensions() -> ModuleType:
    specification = importlib.util.spec_from_file_location("cloud_computer_extensions", SETUP)
    assert specification and specification.loader
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


def _field(number: int, payload: bytes) -> bytes:
    """One length-delimited protocol-buffer field, as a CRX3 header is written."""
    tag, length = _varint(number << 3 | 2), _varint(len(payload))
    return tag + length + payload


def _varint(value: int) -> bytes:
    out = bytearray()
    while True:
        byte, value = value & 0x7F, value >> 7
        out.append(byte | (0x80 if value else 0))
        if not value:
            return bytes(out)


def _id_of(public_key: bytes) -> str:
    return "".join(chr(ord("a") + int(c, 16)) for c in hashlib.sha256(public_key).hexdigest()[:32])


def _package(*, tamper: bool = False) -> tuple[bytes, str, bytes]:
    """A CRX3 package signed as the Chrome Web Store's are, its ID and its publisher's key."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as zipped:
        zipped.writestr("manifest.json", json.dumps({"manifest_version": 3, "version": "1.2"}))
    zip_bytes = archive.getvalue()
    signed_data = _field(1, hashlib.sha256(public).digest()[:16])
    signed = b"CRX3 SignedData\x00" + struct.pack("<I", len(signed_data)) + signed_data + zip_bytes
    signature = key.sign(signed, padding.PKCS1v15(), hashes.SHA256())
    header = _field(2, _field(1, public) + _field(2, signature)) + _field(10000, signed_data)
    if tamper:
        zip_bytes = zip_bytes.replace(b"1.2", b"6.6")
    crx = b"Cr24" + struct.pack("<II", 3, len(header)) + header + zip_bytes
    return crx, _id_of(public), public


def test_a_package_signed_by_its_publisher_is_unpacked_with_its_key(
    extensions: ModuleType, tmp_path: Path
) -> None:
    crx, ext_id, public = _package()

    extensions.unpacked(crx, tmp_path, ext_id)

    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["version"] == "1.2"
    # Chrome names an unpacked extension by this key, so it keeps its store ID and its storage.
    assert base64.b64decode(manifest["key"]) == public


def test_a_package_changed_after_signing_is_refused(extensions: ModuleType, tmp_path: Path) -> None:
    crx, ext_id, _ = _package(tamper=True)

    with pytest.raises(ValueError, match="signature"):
        extensions.unpacked(crx, tmp_path, ext_id)
    assert not (tmp_path / "manifest.json").exists()


def test_a_package_of_another_extension_is_refused(extensions: ModuleType, tmp_path: Path) -> None:
    crx, _, _ = _package()

    with pytest.raises(ValueError, match="not the extension"):
        extensions.unpacked(crx, tmp_path, "aeblfdkhhhdcdjpifhhbdiojplfjncoa")


def test_the_password_managers_are_fetched_by_their_store_ids(extensions: ModuleType) -> None:
    assert extensions.EXTENSIONS["1password"] == "aeblfdkhhhdcdjpifhhbdiojplfjncoa"
    assert extensions.EXTENSIONS["bitwarden"] == "nngceckbapebfimnlniiiahkandclblb"
