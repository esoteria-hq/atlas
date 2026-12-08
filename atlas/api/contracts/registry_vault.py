"""Settings › Vault: the RPC descriptors that list, add, edit and remove Vault entries; none shows
a login's password."""

from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.vault import (
    VaultDeleteParams,
    VaultDeleteResult,
    VaultEntry,
    VaultExportBackupParams,
    VaultExportBackupResult,
    VaultImportBackupParams,
    VaultImportBackupResult,
    VaultListParams,
    VaultListResult,
    VaultSaveLoginParams,
    VaultSaveParams,
    VaultStatusParams,
    VaultStatusResult,
    VaultTotpCodeParams,
    VaultTotpCodeResult,
    VaultUpdateLoginParams,
    VaultUpdateParams,
)

VAULT_LIST = MethodContract(
    "vault.list",
    VaultListParams,
    VaultListResult,
    "Every entry in the user's Vault, oldest first.",
)
VAULT_SAVE = MethodContract(
    "vault.save",
    VaultSaveParams,
    VaultEntry,
    "Add a contact entry to the Vault.",
)
VAULT_UPDATE = MethodContract(
    "vault.update",
    VaultUpdateParams,
    VaultEntry,
    "Replace a contact entry with the user's edit of it.",
)
VAULT_SAVE_LOGIN = MethodContract(
    "vault.save_login",
    VaultSaveLoginParams,
    VaultEntry,
    "Add a login the user typed to the Vault.",
)
VAULT_UPDATE_LOGIN = MethodContract(
    "vault.update_login",
    VaultUpdateLoginParams,
    VaultEntry,
    "Replace a login with the user's edit of it; no password keeps the saved one.",
)
VAULT_DELETE = MethodContract(
    "vault.delete",
    VaultDeleteParams,
    VaultDeleteResult,
    "Remove an entry from the Vault.",
)
VAULT_STATUS = MethodContract(
    "vault.status",
    VaultStatusParams,
    VaultStatusResult,
    "Health, source, and non-secret fingerprint of this profile's Vault key.",
)
VAULT_TOTP_CODE = MethodContract(
    "vault.totp_code",
    VaultTotpCodeParams,
    VaultTotpCodeResult,
    "Current one-time 2FA code for a saved login; never reveals the TOTP secret.",
)
VAULT_EXPORT_BACKUP = MethodContract(
    "vault.export_backup",
    VaultExportBackupParams,
    VaultExportBackupResult,
    "Create a passphrase-encrypted portable backup of readable Vault entries.",
)
VAULT_IMPORT_BACKUP = MethodContract(
    "vault.import_backup",
    VaultImportBackupParams,
    VaultImportBackupResult,
    "Restore Vault entries from a passphrase-encrypted portable backup.",
)

VAULT_METHODS = (
    VAULT_LIST,
    VAULT_SAVE,
    VAULT_UPDATE,
    VAULT_SAVE_LOGIN,
    VAULT_UPDATE_LOGIN,
    VAULT_DELETE,
    VAULT_STATUS,
    VAULT_TOTP_CODE,
    VAULT_EXPORT_BACKUP,
    VAULT_IMPORT_BACKUP,
)
