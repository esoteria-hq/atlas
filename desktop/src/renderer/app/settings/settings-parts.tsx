// What every Settings tab is drawn with: the tabs, groups, rows, a kept switch, not-ready states
// and a confirm.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/SettingsFrame.tsx and
// SettingsTabs.tsx `Row`.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, type ReactNode, useId, useRef, useState } from "react";
import { failureWords } from "../../../shared/engine-client";
import { Drawer } from "../../components/drawer";
import { Icon, type IconName } from "../../components/icon";
import { ReadFailed, Skeleton } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { type Attempt, attempt } from "../../lib/attempt";
import { useOffline } from "../../store/reach";

export type SettingsTab =
  | "account"
  | "reach"
  | "bringing"
  | "keys"
  | "billing"
  | "invite"
  | "model"
  | "speech"
  | "audio"
  | "search"
  | "image"
  | "video"
  | "decision"
  | "embeddings"
  | "coding"
  | "safety"
  | "vault"
  | "privacy"
  | "permissions"
  | "where"
  | "updates"
  | "tellUs";

type SettingsGroup = "General" | "AI & Tools" | "Security" | "System";

export const TAB_GROUP: Readonly<Partial<Record<SettingsTab, SettingsGroup>>> = {
  account: "General",
  reach: "General",
  bringing: "General",
  keys: "General",
  billing: "General",
  invite: "General",
  model: "AI & Tools",
  search: "AI & Tools",
  coding: "AI & Tools",
  safety: "Security",
  vault: "Security",
  privacy: "Security",
  permissions: "System",
  where: "System",
};

export const shownTabs = (selfHosted: boolean): typeof TABS => {
  // A hosted Atlas searches on its server's keys; Search is a self-hosted Atlas's own choice.
  const hosted = selfHosted
    ? TABS.filter(([tab]) => tab !== "billing" && tab !== "invite" && tab !== "tellUs")
    : TABS.filter(([tab]) => tab !== "search");
  if (window.atlas.platform === "web")
    return hosted.filter(
      ([tab]) => tab !== "keys" && tab !== "updates" && tab !== "permissions" && tab !== "where",
    );
  return window.atlas.platform === "darwin"
    ? hosted
    : hosted.filter(([tab]) => tab !== "permissions");
};

/**
 * Settings' sections in order; section keys `reach`, `keys`, `permissions`, `speech` and `image`
 * map to their matching screens so deep links open the right place.
 */
export const TABS: readonly (readonly [tab: SettingsTab, label: string, icon: IconName])[] = [
  ["account", "Account", "people"],
  ["reach", "Auto-review", "shield"],
  ["bringing", "What Atlas brings", "bell"],
  ["keys", "Voice & keys", "mic"],
  ["billing", "Billing", "card"],
  ["invite", "Invite", "link"],
  ["model", "Models", "bolt"],
  ["search", "Search", "search"],
  ["coding", "Coding", "term"],
  ["safety", "Safety & spend", "stop"],
  ["vault", "Vault", "lock"],
  ["privacy", "Privacy", "eye"],
  ["permissions", "This Mac", "computer"],
  ["where", "Where Atlas runs", "plug"],
  ["updates", "Updates", "download"],
  ["tellUs", "Tell us", "pen"],
];

const SUBHEAD = "m-0 flex items-baseline gap-2 px-1 text-body font-bold text-ink";

export const NOTE = "m-0 px-1 text-faint text-ink-3";

/** The field Settings' boxes use (Auto-review's rule box), sized to sit at a row's right end. */
export const FIELD =
  "w-[260px] max-w-full rounded-[10px] bg-paper-3 px-3 py-2 text-meta text-ink outline-none placeholder:text-ink-3 focus-visible:outline-2 focus-visible:outline-ink disabled:opacity-60";

/** The items listed under a row of their kind (the people Atlas texts), set in a little and parted
 * by hairlines, inside the row's box. */
export const SAVED =
  "m-0 flex list-none flex-col p-0 pl-4 [&>li+li]:border-t [&>li+li]:border-hair-2";

export const VALUE = "text-meta whitespace-nowrap text-ink-3";

export const CARD = "rounded-sheet bg-paper-2 shadow-[inset_0_0_0_1px_var(--color-hair)]";

export const BOX = `${CARD} flex flex-col [&>*+*]:border-t [&>*+*]:border-hair-2`;

export const ROWS = `${BOX} m-0 list-none p-0`;

export const NOT_ANSWERED = "Atlas hasn't answered yet.";

export const NOT_SAVED = "Atlas could not save that. Nothing changed.";

export function notSaved(
  error: unknown,
  { otherwise = NOT_SAVED, refusals = false }: { otherwise?: string; refusals?: boolean } = {},
): string {
  return failureWords(error, otherwise, { refusals });
}

/**
 * One change at a time across a part of Settings: `locked` from a press until its change lands, and
 * while Atlas can't be reached, so a second press can't land on top of the first and flicker it.
 */
export function useOneChange() {
  const offline = useOffline();
  const [busy, setBusy] = useState(false);
  async function one<T>(change: Promise<T>): Promise<Attempt<T>> {
    setBusy(true);
    const done = await attempt(change);
    setBusy(false);
    return done;
  }
  return { one, locked: busy || offline };
}

export interface KeptSwitch {
  read(): Promise<boolean | null>;
  set(on: boolean): Promise<boolean | null>;
}

/**
 * A switch kept on this computer, read under `key`: null where there is none or before it is read.
 */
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

export function NotReady({ failed, onRetry }: { failed: boolean; onRetry: () => void }) {
  return failed ? <ReadFailed what="your settings" onRetry={onRetry} /> : <Skeleton />;
}

export function OffNote({ waits }: { waits: string }) {
  return (
    <p className="m-0 flex items-center gap-1.5 text-faint text-ink-3">
      <Icon name="globe" size="xs" /> Atlas hasn't answered yet. {waits} until it's back.
    </p>
  );
}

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
  keep: string;
  go: string;
  going: string;
  busy: boolean;
  offline: boolean;
  onKeep: () => void;
  onGo: () => void;
  children: ReactNode;
}) {
  const keepRef = useRef<HTMLButtonElement>(null);
  return (
    <Drawer
      title={title}
      onClose={onKeep}
      initialFocusRef={keepRef}
      foot={
        <>
          <Button ref={keepRef} onClick={onKeep}>
            {keep}
          </Button>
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

export function BigKey({ children }: { children: string }) {
  return (
    <kbd className="kc h-[46px] min-w-[46px] rounded-[10px] px-3.5 text-[1rem] leading-[18px] kc-big">
      {children}
    </kbd>
  );
}

/** Compact segmented control shared across Settings tabs. */
export function Segmented<T extends string>({
  label,
  value,
  options,
  size = "md",
  disabled = false,
  onChange,
}: {
  label: string;
  value: T;
  options: readonly { value: T; label: ReactNode }[];
  size?: "sm" | "md";
  disabled?: boolean;
  onChange: (next: T) => void;
}) {
  return (
    <div
      role="radiogroup"
      aria-label={label}
      className="inline-flex items-center gap-0.5 rounded-[10px] bg-paper p-0.5 shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
    >
      {options.map((opt) => {
        const active = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
            role="radio"
            aria-checked={active}
            disabled={disabled}
            onClick={() => !active && onChange(opt.value)}
            className={
              active
                ? `rounded-[6px] bg-paper-2 font-medium text-ink shadow-(--shadow-sheet) transition-colors ${size === "sm" ? "px-2.5 py-1 text-faint" : "px-3 py-1 text-meta"}`
                : `rounded-[6px] font-medium text-ink-3 transition-colors hover:text-ink ${size === "sm" ? "px-2.5 py-1 text-faint" : "px-3 py-1 text-meta"}`
            }
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}

/** Minimal status indicator dot + word ("Connected", "Ready", or muted). */
export function StatusDot({
  tone = "muted",
  children,
}: {
  tone?: "ok" | "warn" | "muted";
  children: ReactNode;
}) {
  const color = tone === "ok" ? "text-ink" : tone === "warn" ? "text-ink-2" : "text-ink-3";
  const dot = tone === "ok" ? "bg-ink" : tone === "warn" ? "bg-ink-2" : "bg-ink-4";
  return (
    <span className={`inline-flex items-center gap-1.5 text-faint font-medium ${color}`}>
      <span aria-hidden="true" className={`size-[6px] rounded-full ${dot}`} />
      {children}
    </span>
  );
}

/** The engine's words with each `command` in backticks set as code. */
export function Commands({ words }: { words: string }) {
  return words
    .split("`")
    .map((part, index) => (
      <Fragment key={`${index}:${part}`}>
        {index % 2 === 1 ? <code className="font-mono">{part}</code> : part}
      </Fragment>
    ));
}
