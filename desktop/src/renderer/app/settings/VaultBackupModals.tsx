// Passphrase-encrypted Vault backup export and restore windows for Settings › Vault.
import { useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import { VAULT_KEY, VAULT_STATUS_KEY } from "../../api/vault-reads";
import { Modal, ModalField } from "../../components/modal";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";

const MIN_PASSPHRASE = 12;
const MAX_BACKUP_BYTES = 10 * 1024 * 1024;

function downloadBundle(content: string) {
  if (typeof URL.createObjectURL !== "function") return;
  const blob = new Blob([content], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "atlas-vault-backup.json";
  link.click();
  URL.revokeObjectURL(url);
}

export function ExportBackupModal({ onClose }: { onClose: () => void }) {
  const engine = useEngine();
  const [passphrase, setPassphrase] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const ready = passphrase.length >= MIN_PASSPHRASE && passphrase === confirm;
  const runExport = async () => {
    if (!ready || busy) return;
    setBusy(true);
    setProblem(null);
    const out = await attempt(engine.request("vault.export_backup", { passphrase }));
    setBusy(false);
    if (!out.ok) {
      setProblem(reason(out.error));
      return;
    }
    downloadBundle(out.value.bundle);
    toast(
      `Exported encrypted backup with ${out.value.entry_count} ${out.value.entry_count === 1 ? "item" : "items"}.`,
    );
    onClose();
  };

  return (
    <Modal
      title="Export encrypted Vault backup"
      sub="Protects your saved logins and contacts with a passphrase you choose."
      onClose={onClose}
      foot={
        <>
          <Button type="button" disabled={busy} onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="button"
            variant="primary"
            disabled={!ready || busy}
            onClick={() => void runExport()}
          >
            {busy ? "Encrypting…" : "Download backup"}
          </Button>
        </>
      }
    >
      <p className="m-0 text-meta text-ink-2">
        Store this backup file and passphrase separately. Anyone with both can open your Vault
        entries.
      </p>
      <ModalField
        label="Backup passphrase"
        type="password"
        autoComplete="new-password"
        placeholder="At least 12 characters"
        value={passphrase}
        onChange={(event) => setPassphrase(event.target.value)}
      />
      <ModalField
        label="Confirm passphrase"
        type="password"
        autoComplete="new-password"
        value={confirm}
        onChange={(event) => setConfirm(event.target.value)}
      />
      {confirm.length > 0 && passphrase !== confirm && (
        <p role="alert" className="m-0 text-faint text-ink-2">
          Passphrases do not match.
        </p>
      )}
      {problem && (
        <p role="alert" className="m-0 text-meta text-ink-2">
          {problem}
        </p>
      )}
    </Modal>
  );
}

export function RestoreBackupModal({ onClose }: { onClose: () => void }) {
  const engine = useEngine();
  const queries = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [fileName, setFileName] = useState<string | null>(null);
  const [bundle, setBundle] = useState<string | null>(null);
  const [passphrase, setPassphrase] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const pickFile = async (files: FileList | null) => {
    const picked = files?.[0];
    if (!picked) return;
    setProblem(null);
    if (picked.size > MAX_BACKUP_BYTES) {
      setProblem("Backup files must be 10 MB or smaller.");
      setBundle(null);
      return;
    }
    setFileName(picked.name);
    setBundle(await picked.text());
  };

  const ready = !!bundle && passphrase.length >= MIN_PASSPHRASE;
  const runRestore = async () => {
    if (!bundle || !ready || busy) return;
    setBusy(true);
    setProblem(null);
    const out = await attempt(engine.once("vault.import_backup", { bundle, passphrase }));
    setBusy(false);
    if (!out.ok) {
      setProblem(reason(out.error));
      return;
    }
    await queries.invalidateQueries({ queryKey: VAULT_KEY });
    await queries.invalidateQueries({ queryKey: VAULT_STATUS_KEY });
    if (!("imported" in out.value)) {
      toast("Backup already restored.");
    } else {
      const { imported, skipped } = out.value;
      toast(
        skipped > 0
          ? `Restored ${imported} ${imported === 1 ? "item" : "items"} (${skipped} already in Vault).`
          : `Restored ${imported} ${imported === 1 ? "item" : "items"} into your Vault.`,
      );
    }
    onClose();
  };

  return (
    <Modal
      title="Restore encrypted Vault backup"
      sub="Imports entries from an Atlas encrypted backup file without duplicating existing items."
      onClose={onClose}
      foot={
        <>
          <Button type="button" disabled={busy} onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="button"
            variant="primary"
            disabled={!ready || busy}
            onClick={() => void runRestore()}
          >
            {busy ? "Restoring…" : "Restore backup"}
          </Button>
        </>
      }
    >
      <div className="flex items-center gap-3">
        <input
          ref={input}
          type="file"
          accept=".json,application/json"
          aria-label="Backup file"
          className="sr-only"
          onChange={(event) => void pickFile(event.target.files)}
        />
        <Button
          type="button"
          variant="quiet"
          size="sm"
          disabled={busy}
          onClick={() => input.current?.click()}
        >
          Choose backup file
        </Button>
        {fileName && <span className="min-w-0 truncate text-faint text-ink-3">{fileName}</span>}
      </div>
      <ModalField
        label="Backup passphrase"
        type="password"
        autoComplete="current-password"
        placeholder="Passphrase used when exporting"
        value={passphrase}
        onChange={(event) => setPassphrase(event.target.value)}
      />
      {problem && (
        <p role="alert" className="m-0 text-meta text-ink-2">
          {problem}
        </p>
      )}
    </Modal>
  );
}
