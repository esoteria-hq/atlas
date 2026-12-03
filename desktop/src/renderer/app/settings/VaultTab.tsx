// Settings › Vault: the user's saved contact details (a label such as Me, Home or Mom, a name,
// addresses, phones and emails, and a "When to use" line), which Atlas looks in before asking and
// fills pages from, and their website logins (`VaultLogins.tsx`), which Atlas fills without seeing
// a password; memory never holds them (docs/specs/2026-10-29-cloud-computer.md, The Vault). Here the
// user adds, edits and removes entries; an edit replaces the whole entry, so a field emptied here
// is cleared, which Atlas itself can't do. A Vault the engine can't open says why; one entry it
// can't open (spoiled, or copied in from elsewhere) is listed as unreadable, to remove. Three
// groups, each with its Add by its heading and its saved items in its box: Logins, Addresses,
// phones and people, then the secrets for the cloud computer's commands (`SecretsSection.tsx`).
import { useQuery } from "@tanstack/react-query";
import { type ChangeEvent, type ReactNode, useState } from "react";
import type { ContactDetails, VaultEntry, VaultLogin } from "../../../contract/generated";
import { reason } from "../../../shared/engine-client";
import { useSources } from "../../api/sources";
import { DrawerField, DrawerFields, DrawerText } from "../../components/drawer";
import { Empty, Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { useOffline } from "../../store/reach";
import { SettingsFrame } from "./SettingsPage";
import { Confirm, Group, NOTE, ROWS } from "./settings-parts";
import { SecretsSection } from "./SecretsSection";
import { LoginDrawer, LoginRow, loginName } from "./VaultLogins";
import { vaultQuery } from "../../api/vault-reads";
import { VAULT_ROW, VaultDrawer, lines, useVaultWrite } from "./vault-parts";

/** What the drawer is doing: adding a contact entry or a login, or editing one. */
type Editing =
  | { kind: "new" }
  | { kind: "edit"; entry: VaultEntry; contact: ContactDetails }
  | { kind: "new-login" }
  | { kind: "edit-login"; id: string; login: VaultLogin };

/** What the user calls an entry. */
const entryName = (entry: VaultEntry) =>
  entry.unreadable
    ? `this unreadable ${entry.kind === "login" ? "login" : "entry"}`
    : entry.login
      ? loginName(entry.login)
      : (entry.contact?.label ?? "");

export function VaultTab() {
  const sources = useSources();
  const read = useQuery(vaultQuery(sources));
  const offline = useOffline();
  const [editing, setEditing] = useState<Editing | null>(null);
  const [removing, setRemoving] = useState<VaultEntry | null>(null);
  const entries = read.data ?? [];
  // Each entry under its kind's row, an unreadable one under the kind it was.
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
              <Button
                size="sm"
                data-ui-anchor="add-login"
                disabled={offline}
                onClick={() => setEditing({ kind: "new-login" })}
              >
                Add a login
              </Button>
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
      <SecretsSection />
      {(editing?.kind === "new" || editing?.kind === "edit") && (
        <EntryDrawer editing={editing} onClose={() => setEditing(null)} />
      )}
      {(editing?.kind === "new-login" || editing?.kind === "edit-login") && (
        <LoginDrawer
          saved={editing.kind === "edit-login" ? editing : null}
          onClose={() => setEditing(null)}
        />
      )}
      {removing && <RemoveEntry entry={removing} onClose={() => setRemoving(null)} />}
    </SettingsFrame>
  );
}

/** The saved items of one kind, in its group's box, each with its own Remove; "None yet" while it
 * has none. */
function Saved({ label, children }: { label: string; children: ReactNode[] }) {
  if (children.length === 0) return <p className={NOTE}>None yet</p>;
  return (
    <ul aria-label={label} className={ROWS}>
      {children}
    </ul>
  );
}

/** An entry the engine can't open with the Vault's key: nothing in it shows, and only Remove is
 * left. */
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

/** The entry drawer's boxes as typed; addresses, phones and emails hold one a line. */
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

/** The whole entry an edit saves: a box left empty clears that field. */
const detailsOf = (draft: ContactDraft): ContactDetails => ({
  label: draft.label.trim(),
  name: draft.name.trim(),
  nickname: draft.nickname.trim(),
  addresses: lines(draft.addresses),
  phones: lines(draft.phones),
  emails: lines(draft.emails),
  hint: draft.hint.trim(),
});

/** An entry needs a label and something to fill a page with: a name or one address, phone or
 * email. */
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
