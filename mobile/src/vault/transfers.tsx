import { useState } from "react";
import { Platform, Switch } from "react-native";
import { getDocumentAsync } from "expo-document-picker";
import { randomUUID } from "expo-crypto";
import { Directory, File, Paths } from "expo-file-system";
import { shareAsync } from "expo-sharing";
import { FileUp } from "lucide-react-native";
import type { VaultEntry } from "../../../desktop/src/contract/generated";
import {
  parsePasswordCsv,
  MAX_CSV_BYTES,
  type CsvImportPreview,
} from "../../../desktop/src/renderer/app/settings/vault-csv";
import { Button, Card, Label, Row } from "../ui";
import { EditPage, Input, useCommand, type Controls } from "./controls";
import { isBackup, validBackup } from "./model";

async function choose(type: string, max: number) {
  const picked = await getDocumentAsync({
    type,
    base64: false,
    copyToCacheDirectory: false,
  });
  if (picked.canceled) return;
  const asset = picked.assets[0];
  try {
    const file = asset.file ?? new File(asset.uri);
    if ((asset.size ?? file.size) > max) throw new Error();
    return await file.text();
  } finally {
    if (Platform.OS === "web") URL.revokeObjectURL(asset.uri);
  }
}

async function shareBackup(text: string) {
  if (!isBackup(text)) throw new Error();
  const name = "atlas-vault-backup.json";
  const type = "application/json";
  if (Platform.OS === "web") {
    const link = document.createElement("a");
    link.download = name;
    link.href = URL.createObjectURL(new Blob([text], { type }));
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 60000);
    return;
  }
  const temp = new Directory(Paths.cache, randomUUID());
  temp.create();
  try {
    const file = new File(temp, name);
    file.create();
    file.write(text);
    await shareAsync(file.uri, { mimeType: type, UTI: "public.json" });
  } finally {
    temp.delete();
  }
}

export function Backup({
  restore,
  close,
  done,
}: Controls & { restore: boolean }) {
  const { engine, busy, problem, run } = useCommand();
  const [phrase, set] = useState("");
  const [confirmation, confirm] = useState("");
  const [bundle, select] = useState("");
  const title = restore ? "Restore backup" : "Export backup";
  const pick = () =>
    run(async () => {
      select("");
      const text = await choose("application/json", 10 * 1024 * 1024);
      if (text === undefined) return;
      if (!isBackup(text)) throw new Error();
      select(text);
    }, "Choose an encrypted Atlas backup of 10 MB or less.");
  const submit = () =>
    run(
      async () => {
        set("");
        confirm("");
        if (restore) {
          const result = await engine.once("vault.import_backup", {
            bundle,
            passphrase: phrase,
          });
          done(
            "imported" in result
              ? `Restored ${result.imported} · ${result.skipped} already in Vault.`
              : "Backup already restored.",
          );
        } else {
          const result = await engine.request("vault.export_backup", {
            passphrase: phrase,
          });
          await shareBackup(result.bundle);
          done(
            `Prepared an encrypted backup with ${result.entry_count} entries.`,
          );
        }
      },
      restore
        ? "Couldn’t confirm the restore. Check the file, passphrase and Vault."
        : "Couldn’t prepare this backup. Check your connection and try again.",
    );
  const ready =
    validBackup(phrase, restore ? phrase : confirmation) &&
    (!restore || !!bundle);
  return (
    <EditPage
      title={title}
      busy={busy}
      problem={problem}
      close={close}
      action={
        <Button
          title={title}
          primary
          busy={busy}
          disabled={!ready}
          onPress={submit}
        />
      }
    >
      <Label>
        {restore
          ? "Atlas skips entries you already have."
          : "Protect your saved logins and contacts with a passphrase."}
      </Label>
      {restore && (
        <Button
          title={bundle ? "Choose a different file" : "Choose backup file"}
          icon={FileUp}
          disabled={busy}
          onPress={pick}
        />
      )}
      {restore && !!bundle && (
        <Label size={15} tone="muted">
          Encrypted backup selected
        </Label>
      )}
      <Input
        label="Backup passphrase"
        placeholder="At least 12 characters"
        maxLength={512}
        secureTextEntry
        editable={!busy}
        value={phrase}
        onChangeText={set}
      />
      {!restore && (
        <>
          <Input
            label="Confirm passphrase"
            maxLength={512}
            secureTextEntry
            editable={!busy}
            value={confirmation}
            onChangeText={confirm}
          />
          {!!confirmation && phrase !== confirmation && (
            <Label size={14} tone="error">
              Passphrases must match.
            </Label>
          )}
          <Label tone="muted" size={15}>
            Keep the file and passphrase separate. Anyone with both can open
            your backup.
          </Label>
        </>
      )}
    </EditPage>
  );
}

export function ImportLogins({
  entries,
  close,
  done,
}: Controls & { entries: VaultEntry[] }) {
  const { engine, busy, problem, run } = useCommand();
  const [preview, set] = useState<CsvImportPreview>();
  const [skip, omit] = useState(new Set<number>());
  const [saved, count] = useState(0);
  const pick = () =>
    run(async () => {
      set(undefined);
      omit(new Set());
      count(0);
      const text = await choose("text/csv", MAX_CSV_BYTES);
      if (text !== undefined) set(parsePasswordCsv(text, entries));
    }, "Choose a password manager CSV file of 5 MB or less.");
  const selected = preview?.ready.filter((_, index) => !skip.has(index)) ?? [];
  const save = () =>
    run(async () => {
      let added = 0;
      for (const item of selected) {
        try {
          await engine.once("vault.save_login", {
            login: {
              sites: [item.site],
              username: item.username,
              password: item.password,
              nickname: item.nickname,
              hint: item.hint,
              ...(item.totpSecret ? { totp_secret: item.totpSecret } : {}),
            },
          });
          count(++added);
        } catch {
          done(
            `Confirmed ${added} of ${selected.length} logins. Review Vault before importing again.`,
          );
          return;
        }
      }
      done(`Imported ${added} ${added === 1 ? "login" : "logins"}.`);
    }, "Couldn’t finish importing. Review Vault before trying again.");
  return (
    <EditPage
      title={preview ? "Review import" : "Import from CSV"}
      close={close}
      busy={busy}
      problem={problem}
      action={
        <Button
          title={
            busy && preview
              ? `Importing ${saved}/${selected.length}`
              : `Import ${selected.length || ""}`.trim()
          }
          primary
          busy={busy}
          disabled={!selected.length}
          onPress={save}
        />
      }
    >
      <Label>
        Choose a CSV file from your password manager. Atlas reads it on this
        iPhone and sends only selected logins to your Vault.
      </Label>
      <Button
        title="Choose CSV file"
        icon={FileUp}
        onPress={pick}
        disabled={busy}
      />
      <Label tone="muted" size={15}>
        Up to 5 MB. Delete the original file after import. It contains readable
        passwords.
      </Label>
      {preview && (
        <>
          <Label size={15}>
            {preview.ready.length} ready · {preview.duplicates} already in Vault
            · {preview.invalid} invalid
          </Label>
          {!!preview.ready.length && (
            <Card style={{ gap: 0 }}>
              {preview.ready.map((item, index) => (
                <Row
                  key={index}
                  title={item.origin.replace(/^https?:\/\//, "")}
                  detail={item.username.slice(0, 1) + "•••"}
                  end={
                    <Switch
                      accessibilityLabel={"Import " + item.origin}
                      value={!skip.has(index)}
                      disabled={busy}
                      onValueChange={(include) =>
                        omit((prev) => {
                          const next = new Set(prev);
                          if (include) next.delete(index);
                          else next.add(index);
                          return next;
                        })
                      }
                    />
                  }
                />
              ))}
            </Card>
          )}
        </>
      )}
    </EditPage>
  );
}
