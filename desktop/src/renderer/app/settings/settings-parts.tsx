// What every Settings tab is drawn with (old Atlas apps/desktop/src/renderer/views/atlas/
// SettingsFrame.tsx `TABS`, SettingsTabs.tsx `Row`, `NotReady`, `offNote`, the confirm drawers of
// SettingsTabs.tsx and SettingsAccount.tsx): the tabs, a group (its short heading over a light box
// of rows), a row of one setting with its control, a row showing a value beside its label, a
// switch this computer keeps, the settings read's two not-ready states, the line while Atlas
// hasn't answered, and a confirm that keeps things first.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useId, useState } from "react";
import { failureWords } from "../../../shared/engine-client";
import { Drawer } from "../../components/drawer";
import { Icon, type IconName } from "../../components/icon";
import { ReadFailed, Skeleton } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";

export type SettingsTab =
  | "account"
  | "reach"
  | "bringing"
  | "keys"
  | "billing"
  | "invite"
  | "model"
  | "vault"
  | "privacy"
  | "permissions"
  | "where"
  | "updates";

/** The tabs this window shows: the website has no keys of its own, is never out of date and runs
 * only on Esoteria's server, only a Mac has This Mac, and a self-hosted Atlas has no Billing or
 * Invite, which only Esoteria's gateway backs. */
export const shownTabs = (selfHosted: boolean): typeof TABS => {
  const hosted = selfHosted ? TABS.filter(([tab]) => tab !== "billing" && tab !== "invite") : TABS;
  if (window.atlas.platform === "web")
    return hosted.filter(
      ([tab]) => tab !== "keys" && tab !== "updates" && tab !== "permissions" && tab !== "where",
    );
  return window.atlas.platform === "darwin"
    ? hosted
    : hosted.filter(([tab]) => tab !== "permissions");
};

/** Settings' sections in the order the list shows them, Updates last behind a line. Auto-review
 * keeps the key `reach` it had as Atlas's reach, Voice and keys `keys` and This Mac
 * `permissions`, so links written before still open them. */
export const TABS: readonly (readonly [tab: SettingsTab, label: string, icon: IconName])[] = [
  ["account", "Account", "people"],
  ["reach", "Auto-review", "shield"],
  ["bringing", "What Atlas brings you", "target"],
  ["keys", "Voice and keys", "mic"],
  ["billing", "Billing", "card"],
  ["invite", "Invite", "link"],
  ["model", "Model", "bolt"],
  ["vault", "Vault", "lock"],
  ["privacy", "Privacy", "eye"],
  ["permissions", "This Mac", "computer"],
  ["where", "Where Atlas runs", "plug"],
  // A still mark: spark means busy.
  ["updates", "Updates", "download"],
];

/** A group's heading: "Devices", "Keys" (14 px, bold, ink), set in a little from its box. */
const SUBHEAD = "m-0 flex items-baseline gap-2 px-1 text-body font-bold text-ink";

/** A short note under a box of rows. */
export const NOTE = "m-0 px-1 text-faint text-ink-3";

/** The field Settings' boxes use (Auto-review's rule box), sized to sit at a row's right end. */
export const FIELD =
  "w-[260px] max-w-full rounded-[10px] bg-paper-3 px-3 py-2 text-meta text-ink outline-none placeholder:text-ink-3 focus-visible:outline-2 focus-visible:outline-ink disabled:opacity-60";

/** The items listed under a row of their kind (the people Atlas texts), set in a little and parted
 * by hairlines, inside the row's box. */
export const SAVED =
  "m-0 flex list-none flex-col p-0 pl-4 [&>li+li]:border-t [&>li+li]:border-hair-2";

/** What a row shows of itself on its right: "None yet". */
export const VALUE = "text-meta whitespace-nowrap text-ink-3";

/** The light box a group stands on: a hair edge and 14 px corners. */
export const CARD = "rounded-sheet bg-paper-2 shadow-[inset_0_0_0_1px_var(--color-hair)]";

/** A box of rows, parted by the lighter hairline: the voice keys, the devices. */
export const BOX = `${CARD} flex flex-col [&>*+*]:border-t [&>*+*]:border-hair-2`;

/** A list of setting rows: the group's box, a hairline between rows. */
export const ROWS = `${BOX} m-0 list-none p-0`;

/** The start of every sentence about a key that waits for Atlas. */
export const NOT_ANSWERED = "Atlas hasn't answered yet.";

/** What a failed settings save says. */
export const NOT_SAVED = "Atlas could not save that. Nothing changed.";

/** What a settings save that threw says: when Atlas did it before or can't say whether it went
 * through, the Client's words, since something changed or may have; the engine's refusal in its
 * words when `refusals`; else `otherwise` (`NOT_SAVED`). */
export function notSaved(
  error: unknown,
  { otherwise = NOT_SAVED, refusals = false }: { otherwise?: string; refusals?: boolean } = {},
): string {
  return failureWords(error, otherwise, { refusals });
}

/** A switch this computer keeps, as main reads and sets it: what it is now, or null where this
 * Atlas can't keep it. */
export interface KeptSwitch {
  read(): Promise<boolean | null>;
  /** Switches it; resolves with what it is now. */
  set(on: boolean): Promise<boolean | null>;
}

/** A switch kept on this computer (Sounds, the capsule in recordings, Open Atlas at login,
 * Glances), read under `key`: null where there is none or before it is read, never drawn at a
 * guessed default. A flip shows once main says what it is now, and one that didn't take says
 * Nothing changed. */
export function useKeptSwitch(
  key: string,
  kept: KeptSwitch | undefined,
): { on: boolean; saving: boolean; flip: () => void } | null {
  const queries = useQueryClient();
  const on = useQuery({
    queryKey: [key],
    queryFn: () => kept?.read() ?? null,
    enabled: !!kept,
  }).data;
  const [saving, setSaving] = useState(false);
  if (!kept || on == null) return null;
  const flip = async () => {
    setSaving(true);
    const now = await attempt(kept.set(!on));
    if (now.ok && now.value !== null) queries.setQueryData([key], now.value);
    if (!now.ok || now.value === on) toast(NOT_SAVED);
    setSaving(false);
  };
  return { on, saving, flip: () => void flip() };
}

/** One group of a tab: its short heading and, when it needs one, a grey line beside it and a key
 * at its right end (the Vault's Add), over its box (`ROWS`, or one the group draws). `anchor` is
 * its place in the app map (`atlas/ui_map.json`). */
export function Group({
  title,
  sub,
  action,
  anchor,
  children,
}: {
  title: string;
  sub?: ReactNode;
  action?: ReactNode;
  anchor?: string;
  children: ReactNode;
}) {
  const heading = useId();
  return (
    <section aria-labelledby={heading} data-ui-anchor={anchor} className="flex flex-col gap-2">
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
        <h3 id={heading} className={SUBHEAD}>
          {title}
        </h3>
        {sub && <span className="text-meta text-ink-3">{sub}</span>}
        {action && <span className="ml-auto flex items-center gap-2">{action}</span>}
      </div>
      {children}
    </section>
  );
}

/** One setting: its name, a grey line under it when it needs one, and its control on the right (a
 * switch, a key). `anchor` is its row in the app map (`atlas/ui_map.json`), which a link in
 * Atlas's answer opens at. */
export function Row({
  title,
  sub,
  anchor,
  label,
  children,
}: {
  title: ReactNode;
  sub?: ReactNode;
  anchor?: string;
  /** The row's name for a screen reader, when its title alone doesn't say it. */
  label?: string;
  children?: ReactNode;
}) {
  return (
    <li
      data-ui-anchor={anchor}
      aria-label={label}
      className="flex min-h-[52px] flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3"
    >
      <span className="flex min-w-[180px] flex-1 flex-col gap-0.5">
        <b className="text-body font-medium text-ink">{title}</b>
        {sub && <span className="text-faint text-ink-3">{sub}</span>}
      </span>
      {children && <span className="flex flex-wrap items-center gap-2">{children}</span>}
    </li>
  );
}

/** A row that shows a value: its label in the one column every such row shares, the value right
 * beside it (Account's Name and Email). */
export function ValueRow({
  label,
  anchor,
  children,
}: {
  label: string;
  anchor?: string;
  children: ReactNode;
}) {
  return (
    <li data-ui-anchor={anchor} className="flex min-h-[52px] items-center gap-4 px-5 py-2">
      <span className="w-[120px] flex-none text-body text-ink-2">{label}</span>
      {children}
    </li>
  );
}

/** The settings read while it reads, or the way back when it couldn't: never a control drawn at a
 * guessed default. */
export function NotReady({ failed, onRetry }: { failed: boolean; onRetry: () => void }) {
  return failed ? <ReadFailed what="your settings" onRetry={onRetry} /> : <Skeleton />;
}

/** What waits while Atlas hasn't answered: "Renaming and signing out wait until it's back." */
export function OffNote({ waits }: { waits: string }) {
  return (
    <p className="m-0 flex items-center gap-1.5 text-faint text-ink-3">
      <Icon name="globe" size="xs" /> Atlas hasn't answered yet. {waits} until it's back.
    </p>
  );
}

/** A confirm: what happens, the key that keeps things first, then the one that goes ahead. */
export function Confirm({
  title,
  keep,
  go,
  going,
  busy,
  offline,
  onKeep,
  onGo,
  children,
}: {
  title: string;
  /** "Keep everything". */
  keep: string;
  /** "Forget everything", and what it says while it works: "Forgetting". */
  go: string;
  going: string;
  busy: boolean;
  offline: boolean;
  onKeep: () => void;
  onGo: () => void;
  children: ReactNode;
}) {
  return (
    <Drawer
      title={title}
      onClose={onKeep}
      foot={
        <>
          <Button onClick={onKeep}>{keep}</Button>
          <Button variant="deny" disabled={busy || offline} onClick={onGo}>
            {busy ? going : go}
          </Button>
        </>
      }
    >
      {children}
    </Drawer>
  );
}

/** A key as a big cap: "fn". */
export function BigKey({ children }: { children: string }) {
  return (
    <kbd className="kc h-[46px] min-w-[46px] rounded-[10px] px-3.5 text-[1rem] leading-[18px] kc-big">
      {children}
    </kbd>
  );
}
