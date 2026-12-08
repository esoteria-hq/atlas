// Settings › Vault: the user's saved contact details, logins and secrets
// (docs/specs/2026-10-29-cloud-computer.md, The Vault).
import { useStore } from "@nanostores/react";
import { useQuery } from "@tanstack/react-query";
import { type ChangeEvent, type ReactNode, useState } from "react";
import type { ContactDetails, VaultEntry, VaultLogin } from "../../../contract/generated";
import { reason } from "../../../shared/engine-client";
import { useSelfHosted } from "../../api/self-hosted";
import { useSources } from "../../api/sources";
import { DrawerField, DrawerFields, DrawerText } from "../../components/drawer";
import { Empty, Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { useOffline } from "../../store/reach";
import { useScreenStore } from "../../store/screen";
import { isCloudComputer } from "../screen/screen-words";
import { SettingsFrame } from "./SettingsPage";
import { Confirm, Group, NOTE, ROWS } from "./settings-parts";
import { SecretsSection } from "./SecretsSection";
import { ImportCsvDrawer } from "./VaultCsvImport";
import { VaultKeyCard } from "./VaultKeyCard";
import { LoginDrawer, LoginRow, loginName } from "./VaultLogins";
import { vaultQuery } from "../../api/vault-reads";
import { VAULT_ROW, VaultDrawer, lines, useVaultWrite } from "./vault-parts";

type Editing =
  | { kind: "new" }
  | { kind: "edit"; entry: VaultEntry; contact: ContactDetails }
  | { kind: "new-login" }
  | { kind: "edit-login"; id: string; login: VaultLogin };

const entryName = (entry: VaultEntry) =>
  entry.unreadable
    ? `this unreadable ${entry.kind === "login" ? "login" : "entry"}`
    : entry.login
      ? loginName(entry.login)
      : (entry.contact?.label ?? "");

export function VaultTab() {
  const sources = useSources();
  const selfHosted = useSelfHosted();
  const screenState = useStore(useScreenStore().$screen);
  const read = useQuery(vaultQuery(sources));
  const offline = useOffline();
  const [editing, setEditing] = useState<Editing | null>(null);
  const [importingCsv, setImportingCsv] = useState(false);
  const [removing, setRemoving] = useState<VaultEntry | null>(null);
  const entries = read.data ?? [];
  const logins = entries.filter((entry) => entry.kind === "login");
  const details = entries.filter((entry) => entry.kind !== "login");
  const row = (entry: VaultEntry) => {
    const { login, contact } = entry;
    if (entry.unreadable)
      return (
        <UnreadableRow
          key={entry.id}
          entry={entry}
          offline={offline}
          onRemove={() => setRemoving(entry)}
        />
      );
    if (login)
      return (
        <LoginRow
          key={entry.id}
          entryId={entry.id}
          login={login}
          offline={offline}
          onEdit={() => setEditing({ kind: "edit-login", id: entry.id, login })}
          onRemove={() => setRemoving(entry)}
        />
      );
    if (!contact) return null;
    return (
      <EntryRow
        key={entry.id}
        contact={contact}
        offline={offline}
        onEdit={() => setEditing({ kind: "edit", entry, contact })}
        onRemove={() => setRemoving(entry)}
      />
    );
  };
  return (
    <SettingsFrame tab="vault">
      {read.isPending ? (
        <Skeleton />
      ) : read.isError ? (
        <Empty inline title={reason(read.error)}>
          <Button
            variant="ghost"
            size="sm"
            disabled={read.isFetching}
            onClick={() => void read.refetch()}
          >
            Try again
          </Button>
        </Empty>
      ) : (
        <>
          <Group
            title="Logins"
            action={
              <span className="flex flex-wrap items-center gap-2">
                <Button
                  size="sm"
                  variant="quiet"
                  disabled={offline}
                  onClick={() => setImportingCsv(true)}
                >
                  Import CSV
                </Button>
                <Button
                  size="sm"
                  data-ui-anchor="add-login"
                  disabled={offline}
                  onClick={() => setEditing({ kind: "new-login" })}
                >
                  Add a login
                </Button>
              </span>
            }
          >
            <Saved label="Logins">{logins.map(row)}</Saved>
          </Group>
          <Group
            title="Addresses, phones and people"
            action={
              <Button
                size="sm"
                aria-label="Add an entry"
                data-ui-anchor="add-entry"
                disabled={offline}
                onClick={() => setEditing({ kind: "new" })}
              >
                Add
              </Button>
            }
          >
            <Saved label="Addresses, phones and people">{details.map(row)}</Saved>
          </Group>
        </>
      )}
      {(!selfHosted || isCloudComputer(screenState)) && <SecretsSection />}
      <VaultKeyCard />
      {(editing?.kind === "new" || editing?.kind === "edit") && (
        <EntryDrawer editing={editing} onClose={() => setEditing(null)} />
      )}
      {(editing?.kind === "new-login" || editing?.kind === "edit-login") && (
        <LoginDrawer
          saved={editing.kind === "edit-login" ? editing : null}
          onClose={() => setEditing(null)}
        />
      )}
      {importingCsv && (
        <ImportCsvDrawer existing={entries} onClose={() => setImportingCsv(false)} />
      )}
      {removing && <RemoveEntry entry={removing} onClose={() => setRemoving(null)} />}
    </SettingsFrame>
  );
}

function Saved({ label, children }: { label: string; children: ReactNode[] }) {
  if (children.length === 0) return <p className={NOTE}>None yet</p>;
  return (
    <ul aria-label={label} className={ROWS}>
      {children}
    </ul>
  );
}

function UnreadableRow({
  entry,
  offline,
  onRemove,
}: {
  entry: VaultEntry;
  offline: boolean;
  onRemove: () => void;
}) {
  const what = entry.kind === "login" ? "login" : "entry";
  return (
    <li aria-label={`Unreadable ${what}`} className={VAULT_ROW}>
      <span className="flex min-w-[180px] flex-1 flex-col gap-0.5">
        <b className="font-medium">A {what} Atlas can't open</b>
        <span className="text-faint text-ink-2">
          It doesn't open with this Vault's key, so Atlas can't use it. Remove it, then save it
          again.
        </span>
      </span>
      <span className="flex flex-wrap items-center gap-1">
        <Button size="sm" variant="ghost" disabled={offline} onClick={onRemove}>
          Remove
        </Button>
      </span>
    </li>
  );
}

function EntryRow({
  contact,
  offline,
  onEdit,
  onRemove,
}: {
  contact: ContactDetails;
  offline: boolean;
  onEdit: () => void;
  onRemove: () => void;
}) {
  const { label, nickname, name, addresses, phones, emails, hint } = contact;
  const details = [name, ...(addresses ?? []), ...(phones ?? []), ...(emails ?? [])].filter(
    Boolean,
  );
  return (
    <li aria-label={label} className={VAULT_ROW}>
      <span className="flex min-w-[180px] flex-1 flex-col gap-0.5">
        <b className="font-medium">
          {label}
          {nickname && <span className="font-normal text-ink-3"> · {nickname}</span>}
        </b>
        {details.map((detail) => (
          <span key={detail} className="text-faint break-words text-ink-2">
            {detail}
          </span>
        ))}
        {hint && <span className="text-faint text-ink-3">When to use: {hint}</span>}
      </span>
      <span className="flex flex-wrap items-center gap-1">
        <Button size="sm" variant="quiet" disabled={offline} onClick={onEdit}>
          Edit
        </Button>
        <Button size="sm" variant="ghost" disabled={offline} onClick={onRemove}>
          Remove
        </Button>
      </span>
    </li>
  );
}

type ContactDraft = Record<keyof ContactDetails, string>;

const draftOf = (saved: ContactDetails | null): ContactDraft => ({
  label: saved?.label ?? "",
  name: saved?.name ?? "",
  nickname: saved?.nickname ?? "",
  addresses: (saved?.addresses ?? []).join("\n"),
  phones: (saved?.phones ?? []).join("\n"),
  emails: (saved?.emails ?? []).join("\n"),
  hint: saved?.hint ?? "",
});

const detailsOf = (draft: ContactDraft): ContactDetails => ({
  label: draft.label.trim(),
  name: draft.name.trim(),
  nickname: draft.nickname.trim(),
  addresses: lines(draft.addresses),
  phones: lines(draft.phones),
  emails: lines(draft.emails),
  hint: draft.hint.trim(),
});

const savable = (details: ContactDetails) =>
  !!details.label &&
  (!!details.name ||
    [details.addresses, details.phones, details.emails].some((items = []) => items.length > 0));

function EntryDrawer({
  editing,
  onClose,
}: {
  editing: Extract<Editing, { kind: "new" | "edit" }>;
  onClose: () => void;
}) {
  const sources = useSources();
  const saved = editing.kind === "edit" ? editing.contact : null;
  const [draft, setDraft] = useState(() => draftOf(saved));
  const details = detailsOf(draft);
  return (
    <VaultDrawer
      title={saved ? `Edit ${saved.label}` : "New Vault entry"}
      ready={savable(details)}
      write={() =>
        editing.kind === "edit"
          ? sources.editVaultEntry({ id: editing.entry.id, details })
          : sources.saveVaultEntry(details)
      }
      done={`Saved ${details.label} in your Vault.`}
      onClose={onClose}
    >
      <ContactFields draft={draft} onChange={setDraft} />
    </VaultDrawer>
  );
}

function ContactFields({
  draft,
  onChange,
}: {
  draft: ContactDraft;
  onChange: (draft: ContactDraft) => void;
}) {
  const box = (field: keyof ContactDraft) => ({
    value: draft[field],
    onChange: (event: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
      onChange({ ...draft, [field]: event.target.value }),
  });
  return (
    <>
      <DrawerFields>
        <DrawerField label="Label" placeholder="Me, Home, Mom" {...box("label")} />
        <DrawerField label="Nickname" {...box("nickname")} />
        <DrawerField label="Name" wide {...box("name")} />
      </DrawerFields>
      <DrawerText label="Addresses" hint="One a line." {...box("addresses")} />
      <DrawerText label="Phones" hint="One a line." {...box("phones")} />
      <DrawerText label="Emails" hint="One a line." {...box("emails")} />
      <DrawerField label="When to use" alone placeholder="Gifts and flowers" {...box("hint")} />
    </>
  );
}

function RemoveEntry({ entry, onClose }: { entry: VaultEntry; onClose: () => void }) {
  const sources = useSources();
  const offline = useOffline();
  const { busy, run } = useVaultWrite(onClose);
  return (
    <Confirm
      title={`Remove ${entryName(entry)}?`}
      keep="Keep it"
      go="Remove"
      going="Removing"
      busy={busy}
      offline={offline}
      onKeep={onClose}
      onGo={() =>
        void run({
          write: () => sources.removeVaultEntry(entry.id),
          done: `Removed ${entryName(entry)} from your Vault.`,
          failed: "Atlas could not remove that. Nothing changed.",
        })
      }
    >
      <p className="m-0 text-ink-2">
        {entry.unreadable
          ? "Atlas couldn't use it anyway. Save it again afterwards if you still need it."
          : entry.login
            ? "Atlas forgets this login and its password. It asks you to sign in when a task needs it."
            : "Atlas forgets these details. It asks you for them again when a task needs them."}
      </p>
    </Confirm>
  );
}
