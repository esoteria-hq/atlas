// Vault key health, non-secret fingerprint, and backup instructions in Settings › Vault.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { VaultKeySource } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { vaultStatusQuery } from "../../api/vault-reads";
import { Button } from "../../components/ui/button";
import { StatusDot } from "./settings-parts";
import { ExportBackupDrawer, RestoreBackupDrawer } from "./VaultBackupDrawers";

const SOURCE_LABELS: Record<VaultKeySource, string> = {
  keychain: "macOS Keychain",
  secret_service: "Secret Service",
  credential_manager: "Credential Manager",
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
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-sheet bg-paper px-4 py-3 shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
      <div className="flex flex-wrap items-center gap-2.5">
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
      {backupMode === "export" && <ExportBackupDrawer onClose={() => setBackupMode(null)} />}
      {backupMode === "restore" && <RestoreBackupDrawer onClose={() => setBackupMode(null)} />}
    </div>
  );
}
