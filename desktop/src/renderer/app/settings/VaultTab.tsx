// Settings › Vault: the user's saved contact details, logins and secrets
// (docs/specs/2026-10-29-cloud-computer.md, The Vault).
import { useQuery } from "@tanstack/react-query";
import { type ChangeEvent, type ReactNode, useState } from "react";
import type {
  ContactDetails,
  VaultEntry,
  VaultLogin,
  VaultPaymentCard,
} from "../../../contract/generated";
import { reason } from "../../../shared/engine-client";
import { useVaultApi } from "../../api/engine-vault";
import { useSelfHosted } from "../../api/self-hosted";
import { DrawerField, DrawerFields, DrawerText } from "../../components/drawer";
import { Empty, Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { useOffline } from "../../store/reach";
import { SettingsFrame } from "./SettingsFrame";
import { Confirm, NOTE, ROWS, Segmented } from "./settings-parts";
import { SecretsSection } from "./SecretsSection";
import { PaymentCardDrawer, PaymentCardRow, paymentCardName } from "./VaultCards";
import { ImportCsvDrawer } from "./VaultCsvImport";
import {
  DISCONNECTED_ONEPASSWORD_STATUS,
  useLocalOnePasswordDetection,
  useOnePasswordStatus,
} from "../../api/onepassword";
import { useNavigator } from "../../store/nav";
import { VaultKeyCard } from "./VaultKeyCard";
import { LoginDrawer, LoginRow, loginName } from "./VaultLogins";
import { vaultQuery } from "../../api/vault-reads";
import { VAULT_ROW, VaultDrawer, lines, useVaultWrite } from "./vault-parts";

type VaultSub = "logins" | "details" | "cards" | "secrets";

type Editing =
  | { kind: "new" }
  | { kind: "edit"; entry: VaultEntry; contact: ContactDetails }
  | { kind: "new-login" }
  | { kind: "edit-login"; id: string; login: VaultLogin }
  | { kind: "new-card" }
  | { kind: "edit-card"; id: string; card: VaultPaymentCard };

const unreadableKindLabel = (kind: VaultEntry["kind"]) =>
  kind === "login" ? "login" : kind === "payment_card" ? "payment card" : "entry";

const entryName = (entry: VaultEntry) =>
  entry.unreadable
    ? `this unreadable ${unreadableKindLabel(entry.kind)}`
    : entry.login
      ? loginName(entry.login)
      : entry.payment_card
        ? paymentCardName(entry.payment_card)
        : (entry.contact?.label ?? "");

export function VaultTab() {
  const vault = useVaultApi();
  const selfHosted = useSelfHosted();
  const read = useQuery(vaultQuery(vault));
  const offline = useOffline();
  const [sub, setSub] = useState<VaultSub>("logins");
  const [query, setQuery] = useState("");
  const [editing, setEditing] = useState<Editing | null>(null);
  const [importingCsv, setImportingCsv] = useState(false);
  const [removing, setRemoving] = useState<VaultEntry | null>(null);
  const entries = read.data ?? [];
  const logins = entries.filter((entry) => entry.kind === "login");
  const details = entries.filter((entry) => entry.kind === "contact");
  const cards = entries.filter((entry) => entry.kind === "payment_card");
  const q = query.trim().toLowerCase();
  const filteredLogins = logins.filter((entry) => {
    if (!q) return true;
    const text = [entry.login?.nickname, ...(entry.login?.sites ?? []), entry.login?.username]
      .filter(Boolean)
      .join(" ")
      .toLowerCase();
    return text.includes(q);
  });
  const filteredDetails = details.filter((entry) => {
    if (!q) return true;
    const c = entry.contact;
    const text = [
      c?.label,
      c?.nickname,
      c?.name,
      ...(c?.addresses ?? []),
      ...(c?.phones ?? []),
      ...(c?.emails ?? []),
    ]
      .filter(Boolean)
      .join(" ")
      .toLowerCase();
    return text.includes(q);
  });
  const filteredCards = cards.filter((entry) => {
    if (!q) return true;
    const pc = entry.payment_card;
    const text = [
      pc?.nickname,
      pc?.brand,
      pc?.last4,
      pc?.cardholder_name,
      pc?.wallet_kind === "shop_pay" ? "shop pay" : "saved card",
      pc?.hint,
    ]
      .filter(Boolean)
      .join(" ")
      .toLowerCase();
    return text.includes(q);
  });
  const subOptions: readonly { value: VaultSub; label: string }[] = selfHosted
    ? [
        { value: "logins", label: `Logins (${logins.length})` },
        { value: "details", label: `Details (${details.length})` },
        { value: "cards", label: `Cards (${cards.length})` },
      ]
    : [
        { value: "logins", label: `Logins (${logins.length})` },
        { value: "details", label: `Details (${details.length})` },
        { value: "cards", label: `Cards (${cards.length})` },
        { value: "secrets", label: "Secrets" },
      ];
  const row = (entry: VaultEntry) => {
    const { login, contact, payment_card: paymentCard } = entry;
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
    if (paymentCard)
      return (
        <PaymentCardRow
          key={entry.id}
          card={paymentCard}
          offline={offline}
          onEdit={() => setEditing({ kind: "edit-card", id: entry.id, card: paymentCard })}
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
  const addAnchor = sub === "logins" ? "add-login" : sub === "cards" ? "add-card" : "add-entry";
  return (
    <SettingsFrame
      tab="vault"
      action={
        sub !== "secrets" && !read.isError && !read.isPending ? (
          <>
            {sub === "logins" && (
              <Button
                size="sm"
                variant="quiet"
                disabled={offline}
                onClick={() => setImportingCsv(true)}
              >
                Import CSV
              </Button>
            )}
            <Button
              size="sm"
              variant="primary"
              data-ui-anchor={addAnchor}
              aria-label={
                sub === "logins"
                  ? "Add a login"
                  : sub === "cards"
                    ? "Add a payment card"
                    : "Add an entry"
              }
              disabled={offline}
              onClick={() =>
                setEditing({
                  kind: sub === "logins" ? "new-login" : sub === "cards" ? "new-card" : "new",
                })
              }
            >
              Add
            </Button>
          </>
        ) : undefined
      }
    >
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <Segmented
          label="Vault sections"
          value={sub}
          options={subOptions}
          size="sm"
          onChange={(next) => {
            setSub(next);
            setQuery("");
          }}
        />
        {sub !== "secrets" && (
          <input
            aria-label="Search vault"
            type="search"
            value={query}
            placeholder="Search…"
            onChange={(event) => setQuery(event.target.value)}
            className="h-8 w-[190px] max-w-full rounded-paper bg-paper px-3 text-meta text-ink shadow-[inset_0_0_0_1px_var(--color-hair)] outline-none placeholder:text-ink-3 focus-visible:outline-2 focus-visible:outline-ink"
          />
        )}
      </div>
      {sub === "secrets" ? (
        <SecretsSection />
      ) : read.isPending ? (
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
      ) : sub === "logins" ? (
        <Saved label="Logins">{filteredLogins.map(row)}</Saved>
      ) : sub === "cards" ? (
        <Saved label="Payment cards">{filteredCards.map(row)}</Saved>
      ) : (
        <Saved label="Addresses, phones and people">{filteredDetails.map(row)}</Saved>
      )}
      <VaultKeyCard />
      <OnePasswordVaultStrip />
      {(editing?.kind === "new" || editing?.kind === "edit") && (
        <EntryDrawer editing={editing} onClose={() => setEditing(null)} />
      )}
      {(editing?.kind === "new-login" || editing?.kind === "edit-login") && (
        <LoginDrawer
          saved={editing.kind === "edit-login" ? editing : null}
          onClose={() => setEditing(null)}
        />
      )}
      {(editing?.kind === "new-card" || editing?.kind === "edit-card") && (
        <PaymentCardDrawer
          saved={editing.kind === "edit-card" ? editing : null}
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
  const what = unreadableKindLabel(entry.kind);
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
  const vault = useVaultApi();
  const saved = editing.kind === "edit" ? editing.contact : null;
  const [draft, setDraft] = useState(() => draftOf(saved));
  const details = detailsOf(draft);
  return (
    <VaultDrawer
      title={saved ? `Edit ${saved.label}` : "New Vault entry"}
      ready={savable(details)}
      write={() =>
        editing.kind === "edit"
          ? vault.editVaultEntry({ id: editing.entry.id, details })
          : vault.saveVaultEntry(details)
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
  const vault = useVaultApi();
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
          write: () => vault.removeVaultEntry(entry.id),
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
            : entry.payment_card
              ? "Atlas forgets this payment card and its number. You can save it again anytime."
              : "Atlas forgets these details. It asks you for them again when a task needs them."}
      </p>
    </Confirm>
  );
}

function OnePasswordVaultStrip() {
  const navigator = useNavigator();
  const statusQuery = useOnePasswordStatus();
  const deviceQuery = useLocalOnePasswordDetection();
  const status = statusQuery.data ?? DISCONNECTED_ONEPASSWORD_STATUS;
  const detected = status.detected_on_device || deviceQuery.data?.detected === true;
  const stateLabel = status.connected
    ? status.pairing_error
      ? "Needs reconnection"
      : "Connected without a shared vault"
    : detected
      ? "1Password detected on this computer"
      : "No shared vault needed";

  return (
    <section
      aria-label="1Password"
      className="flex flex-wrap items-center justify-between gap-3 rounded-[10px] border border-edge bg-paper p-3.5"
    >
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="m-0 text-row font-medium text-ink">1Password</h3>
          <span className="text-faint text-ink-3">{stateLabel}</span>
        </div>
        <p className="m-0 mt-0.5 text-meta text-ink-2">
          Connect 1Password to fill logins directly into the browser without saving passwords in
          Atlas.
        </p>
      </div>
      <Button variant="quiet" size="sm" onClick={() => navigator.go("connectors")}>
        Open Connectors
      </Button>
    </section>
  );
}
