// Local CSV password import window for Settings › Vault.
import { useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import type { VaultEntry } from "../../../contract/generated";
import { reason } from "../../../shared/engine-client";
import { useVaultApi } from "../../api/engine-vault";
import { VAULT_KEY, VAULT_STATUS_KEY } from "../../api/vault-reads";
import { Modal } from "../../components/modal";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { type CsvImportPreview, MAX_CSV_BYTES, parsePasswordCsv } from "./vault-csv";

export function ImportCsvModal({
  existing,
  onClose,
}: {
  existing: readonly VaultEntry[];
  onClose: () => void;
}) {
  const vault = useVaultApi();
  const queries = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [fileName, setFileName] = useState<string | null>(null);
  const [preview, setPreview] = useState<CsvImportPreview | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [importing, setImporting] = useState(false);
  const [doneCount, setDoneCount] = useState(0);

  const choose = async (files: FileList | null) => {
    const picked = files?.[0];
    if (!picked) return;
    setProblem(null);
    if (picked.size > MAX_CSV_BYTES) {
      setProblem("CSV files must be 5 MB or smaller.");
      setPreview(null);
      return;
    }
    const text = await picked.text();
    const parsed = parsePasswordCsv(text, existing);
    setFileName(picked.name);
    setPreview(parsed);
    if (parsed.ready.length === 0 && parsed.duplicates === 0 && parsed.invalid > 0) {
      setProblem("No valid logins found. Export a CSV with URL, username, and password columns.");
    }
  };

  const runImport = async () => {
    if (!preview || preview.ready.length === 0 || importing) return;
    setImporting(true);
    setProblem(null);
    let saved = 0;
    let firstError: string | null = null;
    for (const item of preview.ready) {
      const wrote = await attempt(
        vault.saveVaultLogin({
          sites: [item.site],
          username: item.username,
          password: item.password,
          ...(item.totpSecret ? { totp_secret: item.totpSecret } : {}),
          nickname: item.nickname,
          hint: item.hint,
        }),
      );
      if (wrote.ok) {
        saved++;
        setDoneCount(saved);
      } else if (!firstError) {
        firstError = reason(wrote.error);
      }
    }
    await queries.invalidateQueries({ queryKey: VAULT_KEY });
    await queries.invalidateQueries({ queryKey: VAULT_STATUS_KEY });
    setImporting(false);
    if (firstError && saved === 0) {
      setProblem(firstError);
      return;
    }
    toast(
      firstError
        ? `Imported ${saved} of ${preview.ready.length} logins.`
        : `Imported ${saved} ${saved === 1 ? "login" : "logins"} into your Vault.`,
    );
    onClose();
  };

  const readyCount = preview?.ready.length ?? 0;
  return (
    <Modal
      title="Import logins from CSV"
      sub="Reads exports from 1Password, Chrome, Edge, Bitwarden, Safari, Firefox, or LastPass."
      onClose={onClose}
      foot={
        <>
          <Button type="button" disabled={importing} onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="button"
            variant="primary"
            disabled={importing || readyCount === 0}
            onClick={() => void runImport()}
          >
            {importing
              ? `Importing ${doneCount}/${readyCount}…`
              : readyCount > 0
                ? `Import ${readyCount} ${readyCount === 1 ? "login" : "logins"}`
                : "Import"}
          </Button>
        </>
      }
    >
      <p className="m-0 text-meta text-ink-2">
        The file is read locally on this computer and never uploaded. Delete the unencrypted CSV
        export once import finishes.
      </p>
      <div className="flex items-center gap-3">
        <input
          ref={input}
          type="file"
          accept=".csv,text/csv"
          aria-label="CSV file"
          className="sr-only"
          onChange={(event) => void choose(event.target.files)}
        />
        <Button
          type="button"
          variant="quiet"
          size="sm"
          disabled={importing}
          onClick={() => input.current?.click()}
        >
          Choose CSV file
        </Button>
        {fileName && <span className="min-w-0 truncate text-faint text-ink-3">{fileName}</span>}
      </div>
      {problem && (
        <p role="alert" className="m-0 text-meta text-ink-2">
          {problem}
        </p>
      )}
      {preview && (
        <div className="flex flex-col gap-2">
          <p className="m-0 text-faint text-ink-3">
            {preview.ready.length} ready · {preview.duplicates} already in Vault · {preview.invalid}{" "}
            skipped
          </p>
          {preview.ready.length > 0 && (
            <ul
              aria-label="Logins ready to import"
              className="m-0 max-h-60 list-none overflow-y-auto rounded-inset border border-hair-2 bg-paper p-0 [&>li+li]:border-t [&>li+li]:border-hair-2"
            >
              {preview.ready.map((item) => (
                <li
                  key={`${item.origin}-${item.username}`}
                  className="flex flex-col gap-0.5 px-3 py-2 text-faint"
                >
                  <span className="truncate font-medium text-ink">
                    {item.nickname || item.origin.replace(/^https?:\/\//, "")}
                  </span>
                  <span className="truncate text-ink-3">
                    {item.origin.replace(/^https?:\/\//, "")} · {item.username}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </Modal>
  );
}
