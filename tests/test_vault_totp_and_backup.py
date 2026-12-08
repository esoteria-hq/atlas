"""RFC-6238 TOTP code generation and passphrase-encrypted Vault backup tests."""

import base64

import pytest
from pydantic import SecretStr

from atlas.vault_backup import BackupError, open_backup, seal_backup
from atlas.vault_entries import ContactDetails, LoginDetails, fill_reference, read_fill_reference
from atlas.vault_totp import normalize_totp_secret, totp_code


def test_rfc6238_sha1_test_vector() -> None:
    # Official RFC 6238 Appendix B test vector for ASCII "12345678901234567890" at T=59 -> 94287082.
    secret_b32 = base64.b32encode(b"12345678901234567890").decode("ascii")
    uri = f"otpauth://totp/Test:user?secret={secret_b32}&digits=8&period=30&algorithm=SHA1"
    code, remaining, period = totp_code(uri, now=59)
    assert code == "94287082"
    assert remaining == 1
    assert period == 30


def test_totp_normalization_and_fill_reference() -> None:
    normalized = normalize_totp_secret("jbsw y3dp-ehpk 3pxp")
    assert normalized == "JBSWY3DPEHPK3PXP"
    ref = fill_reference("0123456789abcdef", "totp")
    assert read_fill_reference(ref) == ("0123456789abcdef", "totp")

    login = LoginDetails(
        sites=["https://acme.com"],
        username="dana@acme.com",
        password=SecretStr("secret-password-9"),
        totp_secret=SecretStr(normalized),
    )
    code = login.value_of("totp", now=1_700_000_000)
    assert len(code) == 6 and code.isdigit()


def test_backup_rejects_short_passphrase_and_tampering() -> None:
    contact = ContactDetails(label="Home", name="Priya")
    with pytest.raises(BackupError):
        seal_backup([("contact", contact)], "too-short")

    bundle = seal_backup([("contact", contact)], "long-enough-passphrase")
    restored = open_backup(bundle, "long-enough-passphrase")
    assert restored == [("contact", contact)]

    with pytest.raises(BackupError):
        open_backup(bundle.replace("atlas-vault-backup", "other"), "long-enough-passphrase")
