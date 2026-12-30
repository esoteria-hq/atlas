// Vault key health, non-secret fingerprint, and backup instructions in Settings › Vault.
import { Icon } from "../../components/icon";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { VaultKeySource } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { vaultStatusQuery } from "../../api/vault-reads";
import { Button } from "../../components/ui/button";
import { CARD, StatusDot } from "./settings-parts";
import { ExportBackupModal, RestoreBackupModal } from "./VaultBackupModals";

const SOURCE_LABELS: Record<VaultKeySource, string> = {
  keychain: "macOS Keychain",
  secret_service: "This computer's keyring",
  credential_manager: "Windows Credential Manager",
  key_file: "Key kept with Atlas",
  environment: "Key set where Atlas runs",
  missing: "No key yet",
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
    <div className={`${CARD} group flex flex-wrap items-center justify-between gap-3 p-4`}>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Icon name="key" className="flex-none text-ink-2" />
        <StatusDot tone={healthy ? "ok" : "warn"}>
          {healthy ? "Unlocked" : "Needs attention"}
        </StatusDot>
        <span className="text-faint text-ink-3">{SOURCE_LABELS[status.source]}</span>
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        {status.backup_command && (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onMouseLeave={() => setCopied(false)}
            onClick={copyCommand}
          >
            {copied ? "Copied" : "Copy command"}
          </Button>
        )}
        {status.available && (
          <>
            <Button type="button" variant="quiet" size="sm" onClick={() => setBackupMode("export")}>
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
          </>
        )}
      </div>
      {backupMode === "export" && <ExportBackupModal onClose={() => setBackupMode(null)} />}
      {backupMode === "restore" && <RestoreBackupModal onClose={() => setBackupMode(null)} />}
    </div>
  );
}
