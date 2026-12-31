// What every Settings tab is drawn with: the tabs, groups, rows, a kept switch, not-ready states
// and a confirm.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/SettingsFrame.tsx and
// SettingsTabs.tsx `Row`.
import "./settings.css";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, type ReactNode, useId, useRef, useState } from "react";
import { failureWords } from "../../../shared/engine-client";
import { Modal } from "../../components/modal";
import { Icon, type IconName } from "../../components/icon";
import { AtlasOut } from "../../components/atlas-out";
import { ReadFailed, Skeleton } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { type Attempt, attempt } from "../../lib/attempt";
import { useKeysWait, useOffline } from "../../store/reach";
import { FIELD_LOOK } from "../../components/ui/field";
import { REVEALED } from "../shell/reveal-row";

export { Segmented } from "../../components/ui/segmented";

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
  | "stop"
  | "safety"
  | "vault"
  | "privacy"
  | "permissions"
  | "where"
  | "updates"
  | "tellUs";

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
 * Settings' parts in order: what a link, ⌘K and Atlas's own answers name. Each is drawn in one of
 * the sections below, and a link to it opens that section at it.
 */
export const TABS: readonly (readonly [tab: SettingsTab, label: string, icon: IconName])[] = [
  ["account", "Account", "person"],
  ["billing", "Billing", "card"],
  ["invite", "Invite", "link"],
  ["stop", "Stop everything", "stop"],
  ["bringing", "What Atlas brings", "shield"],
  ["reach", "Auto-review", "shield"],
  ["keys", "Voice & keys", "mic"],
  ["model", "Models", "chip"],
  ["search", "Search", "search"],
  ["safety", "Spending limit", "gauge"],
  ["vault", "Vault", "lock"],
  ["privacy", "Privacy", "lock"],
  ["where", "Where Atlas runs", "server"],
  ["permissions", "This Mac", "computer"],
  ["coding", "Coding", "term"],
  ["updates", "Updates", "download"],
  ["tellUs", "Tell us", "chat"],
];

/** The section keys the settings list shows, each with the parts it holds. */
type SettingsSection = "you" | "rules" | "voice" | "models" | "spending" | "vault" | "computer";

const SECTIONS: readonly {
  id: SettingsSection;
  label: string;
  icon: IconName;
  parts: readonly SettingsTab[];
}[] = [
  { id: "you", label: "You", icon: "person", parts: ["account", "billing", "invite"] },
  { id: "rules", label: "Rules", icon: "shield", parts: ["stop", "bringing", "reach"] },
  { id: "voice", label: "Voice", icon: "mic", parts: ["keys"] },
  { id: "models", label: "Models", icon: "chip", parts: ["model", "search"] },
  { id: "spending", label: "Spending", icon: "gauge", parts: ["safety"] },
  { id: "vault", label: "Privacy and vault", icon: "lock", parts: ["vault", "privacy"] },
  {
    id: "computer",
    label: "Computer",
    icon: "server",
    parts: ["where", "permissions", "coding", "updates"],
  },
];

/** The sections this window shows, each with the parts it has here; one with none is left out. */
export function shownSections(selfHosted: boolean): typeof SECTIONS {
  const here = new Set(shownTabs(selfHosted).map(([tab]) => tab));
  return SECTIONS.map((section) => ({
    ...section,
    parts: section.parts.filter((part) => here.has(part)),
  })).filter((section) => section.parts.length > 0);
}

/** Parts their section's own title already names: drawn with no title of their own. */
export const TITLED_BY_SECTION: ReadonlySet<SettingsTab> = new Set([
  "account",
  "keys",
  "model",
  "safety",
  "tellUs",
]);

/** The part a link means: Stop everything was once a row beside the spending limit. */
export const partOfRow = (tab: SettingsTab, row: string | undefined): SettingsTab =>
  tab === "safety" && row === "safety-controls" ? "stop" : tab;

const SUBHEAD = "m-0 flex items-baseline gap-2 px-1 text-meta font-medium text-ink";

export const NOTE = "m-0 px-1 text-faint text-ink-3";

/** The field Settings' boxes use (Auto-review's rule box), sized to sit at a row's right end. */
export const FIELD = `${FIELD_LOOK} w-[260px] max-w-full px-3 py-2 text-meta`;

/** The items listed under a row of their kind (the people Atlas texts), set in a little and parted
 * by hairlines, inside the row's box. */
export const SAVED =
  "m-0 flex list-none flex-col p-0 pl-11 [&>li+li]:border-t [&>li+li]:border-hair-2";

export const VALUE = "text-meta whitespace-nowrap text-ink-3";

/** A leaf on the sheet: it lifts off the page by its shadow, with no line drawn round it. */
export const CARD = "rounded-paper-2 bg-paper-2 shadow-(--shadow-card)";

/** The one thing in force in a section, on a leaf of its own. */
export const LIT = `${CARD} relative overflow-hidden [&>*]:relative`;

export const BOX = `${CARD} flex flex-col [&>*+*]:border-t [&>*+*]:border-hair-2`;

export const ROWS = `${BOX} m-0 list-none p-0`;

/** With `BOX` or `ROWS`: short rows two abreast where the pane is wide (settings.css). */
export const TWO = "set-two";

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
    <section aria-labelledby={heading} data-ui-anchor={anchor} className="flex flex-col gap-2.5">
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
        <h4 id={heading} className={SUBHEAD}>
          {title}
        </h4>
        {sub && <span className="text-meta text-ink-3">{sub}</span>}
        {action && <span className="ml-auto flex items-center gap-2">{action}</span>}
      </div>
      {children}
    </section>
  );
}

export function Row({
  icon,
  lead,
  title,
  sub,
  anchor,
  label,
  children,
}: {
  /** What the row is about, engraved before its words. */
  icon?: IconName;
  /** A picture of its own in the icon's place: a provider's logo, a face. */
  lead?: ReactNode;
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
      className="group flex min-h-[60px] flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3"
    >
      {lead ?? (icon && <Icon name={icon} className="flex-none text-ink-2" />)}
      <span className="flex min-w-[160px] flex-1 flex-col gap-0.5">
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
    <li data-ui-anchor={anchor} className="flex min-h-[56px] items-center gap-4 px-4 py-2">
      <span className="w-[120px] flex-none text-body text-ink-2">{label}</span>
      {children}
    </li>
  );
}

export function NotReady({ failed, onRetry }: { failed: boolean; onRetry: () => void }) {
  const out = useKeysWait();
  if (out) return <AtlasOut />;
  return failed ? <ReadFailed what="your settings" onRetry={onRetry} /> : <Skeleton />;
}

/** Nothing of a kind saved yet, said once where the first would be. */
export function NoneYet({ icon, children }: { icon: IconName; children: string }) {
  return (
    <p className="m-0 flex items-center gap-3 px-1 py-2 text-body text-ink-3">
      <Icon name={icon} className="flex-none" />
      {children}
    </p>
  );
}

/** `REVEALED` doesn't bubble: the row it is sent to is heard on the way down, before it is scrolled
 * to, so a fold it stands in is open by then. */
function opensToRows(fold: HTMLDetailsElement | null) {
  if (!fold) return undefined;
  const open = () => {
    fold.open = true;
  };
  fold.addEventListener(REVEALED, open, { capture: true });
  return () => fold.removeEventListener(REVEALED, open, { capture: true });
}

/** What few need, one press away: its name and how it stands, opening in place. A link to a row
 * inside opens it first. */
export function Fold({
  title,
  state,
  children,
}: {
  title: string;
  /** How it stands, in a few words, before it is opened. */
  state?: string;
  children: ReactNode;
}) {
  return (
    <details ref={opensToRows} role="region" aria-label={title} className="group/fold">
      <summary className="-mx-2 flex min-h-11 cursor-pointer list-none items-center gap-2 rounded-paper px-3 text-body font-medium text-ink-2 transition-colors duration-150 hover:bg-paper hover:text-ink">
        <Icon
          name="chev"
          size="xs"
          className="flex-none transition-transform duration-150 group-open/fold:rotate-90 motion-reduce:transition-none"
        />
        {title}
        {state && (
          <span title={state} className="truncate text-meta font-normal text-ink-3">
            {state}
          </span>
        )}
      </summary>
      <div className="flex flex-col gap-7 pt-3 pb-1">{children}</div>
    </details>
  );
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
    <Modal
      size="sm"
      title={title}
      onClose={onKeep}
      initialFocusRef={keepRef}
      foot={
        <>
          <Button ref={keepRef} onClick={onKeep}>
            {keep}
          </Button>
          <Button variant="sever" disabled={busy || offline} onClick={onGo}>
            {busy ? going : go}
          </Button>
        </>
      }
    >
      {children}
    </Modal>
  );
}

export function BigKey({ children }: { children: string }) {
  return (
    <kbd className="kc h-[46px] min-w-[46px] rounded-[10px] px-3.5 text-[1rem] leading-[18px] kc-big">
      {children}
    </kbd>
  );
}

/** How a thing stands, in a word ("Connected", "Ready"), with a dot only while it is on. */
export function StatusDot({
  tone = "muted",
  children,
}: {
  tone?: "ok" | "warn" | "muted";
  children: ReactNode;
}) {
  const color = tone === "ok" ? "text-ink" : tone === "warn" ? "text-ink-2" : "text-ink-3";
  const dot = tone === "ok" ? "bg-ink" : "bg-ink-2";
  return (
    <span className={`inline-flex items-center gap-1.5 text-faint font-medium ${color}`}>
      {tone !== "muted" && <span aria-hidden="true" className={`size-[6px] rounded-full ${dot}`} />}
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
