// What a page tells the shell about itself: its crumbs, title, and optional top-bar end controls.
// Ported from old Atlas apps/desktop/src/renderer/paper/screen.tsx.
import { createContext, type ReactNode, use, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { Section } from "./nav";
import type { NavOpts } from "../../lib/nav-stack";

/** One crumb: its words and where it goes (the last is "here" and goes nowhere). */
export type Crumb = readonly [label: string, go?: readonly [Section, NavOpts?]];

export interface ScreenMeta {
  crumbs: readonly Crumb[];
  title?: string;
  back?: () => void;
  /** Hide the shell TopBar on desktop when a page draws its own full-bleed header bar. */
  hideBar?: boolean;
}

const PublishMeta = createContext<(meta: ScreenMeta | null) => void>(() => undefined);
const PageMeta = createContext<ScreenMeta | null>(null);
const TopBarEndSlot = createContext<HTMLElement | null>(null);
const SetTopBarEndSlot = createContext<(node: HTMLElement | null) => void>(() => undefined);

/**
 * The page's name as the user sees it, the window title less "Atlas"; empty when the page says
 * nothing.
 */
export function pageName(meta: ScreenMeta | null): string {
  const crumbs = (meta?.crumbs ?? []).map(([label]) => label).reverse();
  return [...(meta?.title ? [meta.title] : []), ...crumbs].join(" · ");
}

export function ScreenMetaHost({ children }: { children: ReactNode }) {
  const [meta, setMeta] = useState<ScreenMeta | null>(null);
  const [endSlot, setEndSlot] = useState<HTMLElement | null>(null);
  const name = pageName(meta);
  const title = name ? `${name} · Atlas` : "Atlas";
  useEffect(() => {
    document.title = title;
  }, [title]);
  return (
    <PublishMeta value={setMeta}>
      <PageMeta value={meta}>
        <SetTopBarEndSlot value={setEndSlot}>
          <TopBarEndSlot value={endSlot}>{children}</TopBarEndSlot>
        </SetTopBarEndSlot>
      </PageMeta>
    </PublishMeta>
  );
}

export function useShellMeta(): ScreenMeta | null {
  return use(PageMeta);
}

export function useSetTopBarEndSlot(): (node: HTMLElement | null) => void {
  return use(SetTopBarEndSlot);
}

/** Portals page-owned action icons into the top-right end of the shell TopBar. */
export function TopBarEnd({ children }: { children: ReactNode }) {
  const slot = use(TopBarEndSlot);
  if (!slot) return null;
  return createPortal(children, slot);
}

/** A page's side: call on every render with what is true now; it publishes when it changes. */
export function useScreenMeta(meta: ScreenMeta): void {
  const publish = use(PublishMeta);
  const signature = JSON.stringify({ ...meta, back: !!meta.back });
  const latest = useRef(meta);
  useEffect(() => {
    latest.current = meta;
  });
  useEffect(() => {
    const { back, ...said } = latest.current;
    publish(back ? { ...said, back: () => latest.current.back?.() } : said);
  }, [signature, publish]);
  useEffect(() => () => publish(null), [publish]);
}
