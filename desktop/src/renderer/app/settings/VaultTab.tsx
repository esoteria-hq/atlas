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
import { ModalField, ModalFields, ModalText } from "../../components/modal";
import { Icon, type IconName } from "../../components/icon";
import { Face } from "../../components/face";
import { Empty, Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { useOffline } from "../../store/reach";
import { ConnectorMark } from "../connectors";
import { SettingsFrame } from "./SettingsFrame";
import { CARD, Confirm, NoneYet, ROWS, Segmented } from "./settings-parts";
import { SecretsSection } from "./SecretsSection";
import { PaymentCardModal, PaymentCardRow, paymentCardName } from "./VaultCards";
import { ImportCsvModal } from "./VaultCsvImport";
import {
  DISCONNECTED_ONEPASSWORD_STATUS,
  useLocalOnePasswordDetection,
  useOnePasswordStatus,
} from "../../api/onepassword";
import { useNavigator } from "../../store/nav";
import { VaultKeyCard } from "./VaultKeyCard";
import { LoginModal, LoginRow, loginName } from "./VaultLogins";
import { vaultQuery } from "../../api/vault-reads";
import { VAULT_ROW, VaultModal, lines, useVaultWrite } from "./vault-parts";
import { FIELD_LOOK } from "../../components/ui/field";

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
  const subOptions: readonly { value: VaultSub; label: string; count?: number }[] = selfHosted
    ? [
        { value: "logins", label: "Logins", count: logins.length },
        { value: "details", label: "Details", count: details.length },
        { value: "cards", label: "Cards", count: cards.length },
      ]
    : [
        { value: "logins", label: "Logins", count: logins.length },
        { value: "details", label: "Details", count: details.length },
        { value: "cards", label: "Cards", count: cards.length },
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
              variant="quiet"
              data-ui-anchor={addAnchor}
              disabled={offline}
              onClick={() =>
                setEditing({
                  kind: sub === "logins" ? "new-login" : sub === "cards" ? "new-card" : "new",
                })
              }
            >
              {sub === "logins"
                ? "Add a login"
                : sub === "cards"
                  ? "Add a payment card"
                  : "Add an entry"}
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
          onChange={(next) => {
            setSub(next);
            setQuery("");
          }}
        />
        {sub !== "secrets" && (
          <label className="relative">
            <Icon
              name="search"
              size="s"
              className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-ink-3"
            />
            <input
              aria-label="Search vault"
              type="search"
              value={query}
              placeholder="Find"
              onChange={(event) => setQuery(event.target.value)}
              className={`${FIELD_LOOK} h-9 w-[200px] max-w-full pr-3 pl-9 text-meta`}
            />
          </label>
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
        <Saved label="Logins" icon="lock" none={q ? "No login matches" : "No logins yet"}>
          {filteredLogins.map(row)}
        </Saved>
      ) : sub === "cards" ? (
        <Saved label="Payment cards" icon="card" none={q ? "No card matches" : "No cards yet"}>
          {filteredCards.map(row)}
        </Saved>
      ) : (
        <Saved
          label="Addresses, phones and people"
          icon="people"
          none={q ? "No one matches" : "No addresses, phones or people yet"}
        >
          {filteredDetails.map(row)}
        </Saved>
      )}
      <VaultKeyCard />
      <OnePasswordVaultStrip />
      {(editing?.kind === "new" || editing?.kind === "edit") && (
        <EntryModal editing={editing} onClose={() => setEditing(null)} />
      )}
      {(editing?.kind === "new-login" || editing?.kind === "edit-login") && (
        <LoginModal
          saved={editing.kind === "edit-login" ? editing : null}
          onClose={() => setEditing(null)}
        />
      )}
      {(editing?.kind === "new-card" || editing?.kind === "edit-card") && (
        <PaymentCardModal
          saved={editing.kind === "edit-card" ? editing : null}
          onClose={() => setEditing(null)}
        />
      )}
      {importingCsv && <ImportCsvModal existing={entries} onClose={() => setImportingCsv(false)} />}
      {removing && <RemoveEntry entry={removing} onClose={() => setRemoving(null)} />}
    </SettingsFrame>
  );
}

function Saved({
  label,
  icon,
  none,
  children,
}: {
  label: string;
  icon: IconName;
  /** What is said while there is none. */
  none: string;
  children: ReactNode[];
}) {
  if (children.length === 0) return <NoneYet icon={icon}>{none}</NoneYet>;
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
      <Icon name="alert" className="flex-none text-ink-2" />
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
      <Face name={name || label} initials={(name || label).slice(0, 1).toUpperCase()} />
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

function EntryModal({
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
    <VaultModal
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
    </VaultModal>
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
      <ModalFields>
        <ModalField label="Label" placeholder="Me, Home, Mom" {...box("label")} />
        <ModalField label="Nickname" {...box("nickname")} />
        <ModalField label="Name" wide {...box("name")} />
      </ModalFields>
      <ModalText label="Addresses" hint="One a line." {...box("addresses")} />
      <ModalText label="Phones" hint="One a line." {...box("phones")} />
      <ModalText label="Emails" hint="One a line." {...box("emails")} />
      <ModalField label="When to use" placeholder="Gifts and flowers" {...box("hint")} />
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
      className={`${CARD} group flex flex-wrap items-center gap-4 p-4`}
    >
      <ConnectorMark c={{ id: "onepassword", monogram: "1" }} size="s" />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="m-0 text-body font-medium text-ink">1Password</h3>
          <span className="text-faint text-ink-3">{stateLabel}</span>
        </div>
        <p className="m-0 text-faint text-ink-3">
          Fills logins into the browser without saving passwords in Atlas.
        </p>
      </div>
      <Button variant="quiet" size="sm" onClick={() => navigator.go("connectors")}>
        Open Connectors
      </Button>
    </section>
  );
}
