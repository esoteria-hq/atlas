"""A passkey as the user's computer holds one, for tests: a P-256 key (as a Mac's Secure Enclave
makes) or an RSA key (as Windows Hello does) that signs whatever challenge it is handed, as the
desktop's helper does once the user touches Touch ID. `public_key` is the DER
SubjectPublicKeyInfo the desktop registers, base64 as on the wire."""

import base64
from dataclasses import dataclass, field

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.types import PrivateKeyTypes

TEST_DEVICE = "device-test-mac"


def _p256() -> PrivateKeyTypes:
    return ec.generate_private_key(ec.SECP256R1())


@dataclass
class FakePasskey:
    device_id: str = TEST_DEVICE
    algorithm: str = "es256"
    _key: PrivateKeyTypes = field(default_factory=_p256)

    @classmethod
    def windows_hello(cls, device_id: str = "device-test-windows") -> "FakePasskey":
        return cls(
            device_id, "rs256", rsa.generate_private_key(public_exponent=65537, key_size=2048)
        )

    @property
    def public_key(self) -> str:
        der = self._key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        return base64.b64encode(der).decode()

    def sign(self, challenge: str) -> str:
        """The signature over the challenge's bytes (base64 in, base64 out)."""
        message = base64.b64decode(challenge)
        key = self._key
        if isinstance(key, ec.EllipticCurvePrivateKey):
            signature = key.sign(message, ec.ECDSA(hashes.SHA256()))
        elif isinstance(key, rsa.RSAPrivateKey):
            signature = key.sign(message, padding.PKCS1v15(), hashes.SHA256())
        else:
            raise TypeError(key)
        return base64.b64encode(signature).decode()
