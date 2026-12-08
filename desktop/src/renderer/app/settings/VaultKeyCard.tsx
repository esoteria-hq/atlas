// Vault key health, non-secret fingerprint, and backup instructions in Settings › Vault.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { VaultKeySource } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { vaultStatusQuery } from "../../api/vault-reads";
import { Button } from "../../components/ui/button";
import { Group, Row, ROWS, VALUE } from "./settings-parts";
import { ExportBackupDrawer, RestoreBackupDrawer } from "./VaultBackupDrawers";

const SOURCE_LABELS: Record<VaultKeySource, string> = {
  keychain: "macOS login Keychain",
  secret_service: "Linux Secret Service",
  credential_manager: "Windows Credential Manager",
  key_file: "keys.env",
  environment: "Engine environment",
  missing: "Not configured",
};

export function VaultKeyCard() {
  const engine = useEngine();
  const read = useQuery(vaultStatusQuery(engine));
  const [copied, setCopied] = useState(false);
  const [backupMode, setBackupMode] = useState<"export" | "restore" | null>(null);
  const status = read.data;
  if (!status) return null;

  const healthy = status.available && status.unreadable_entries === 0;
  const copyCommand = () => {
    const cmd = status.backup_command;
    if (!cmd) return;
    const clip = window.atlas?.clipboard;
    if (clip) clip.writeText(cmd);
    else if (navigator.clipboard) void navigator.clipboard.writeText(cmd).catch(() => undefined);
    setCopied(true);
  };

  return (
    <Group
      title="Vault key"
      sub="Saved logins, details, and sign-in tokens only open with this key. Keep a backup copy."
    >
      <ul className={ROWS}>
        <Row
          title="Status"
          sub={
            healthy
              ? `${status.sealed_entries} Vault items and ${status.sealed_files} sealed credential files.`
              : !status.available
                ? "Atlas cannot open your Vault with the current key. Restore your original key."
                : `${status.unreadable_entries} Vault items could not open with this key.`
          }
        >
          <span className={VALUE}>{healthy ? "Unlocked" : "Needs attention"}</span>
        </Row>
        <Row
          title="Key source"
          sub={
            status.key_fingerprint
              ? `Key fingerprint: ${status.key_fingerprint}`
              : "No valid 32-byte key loaded."
          }
        >
          <span className={VALUE}>{SOURCE_LABELS[status.source]}</span>
        </Row>
        {status.backup_command && (
          <Row
            title="Backup command"
            sub="Run this command in a terminal on your computer to view and back up your key."
          >
            <Button
              type="button"
              variant="quiet"
              size="sm"
              onMouseLeave={() => setCopied(false)}
              onClick={copyCommand}
            >
              {copied ? "Copied" : "Copy command"}
            </Button>
          </Row>
        )}
        {status.available && (
          <Row
            title="Encrypted backup"
            sub="Export a passphrase-protected backup file or restore entries on another computer."
          >
            <span className="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                variant="quiet"
                size="sm"
                onClick={() => setBackupMode("export")}
              >
                Export backup
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setBackupMode("restore")}
              >
                Restore backup
              </Button>
            </span>
          </Row>
        )}
      </ul>
      {backupMode === "export" && <ExportBackupDrawer onClose={() => setBackupMode(null)} />}
      {backupMode === "restore" && <RestoreBackupDrawer onClose={() => setBackupMode(null)} />}
    </Group>
  );
}
