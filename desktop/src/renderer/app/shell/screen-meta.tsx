// What a page tells the shell about itself (old Atlas apps/desktop/src/renderer/paper/screen.tsx):
// its crumbs, the path from a rail page down to here. More than one crumb shows Back. The window
// title follows them: "Dana Whitfield · Rolodex · Atlas", led by what the page shows when it says
// ("October 2026 · Calendar · Atlas"); less "Atlas", it is the page's name words said over the
// window carry.
import { createContext, type ReactNode, use, useEffect, useRef, useState } from "react";
import type { Section } from "./nav";
import type { NavOpts } from "./nav-stack";

/** One crumb: its words and where it goes (the last is "here" and goes nowhere). */
export type Crumb = readonly [label: string, go?: readonly [Section, NavOpts?]];

export interface ScreenMeta {
  crumbs: readonly Crumb[];
  /** What the page shows, ahead of its crumbs in the window title. */
  title?: string;
  /** The page's own Back, for a view it opens in its own place that is no step of the history
   * (Make's open piece): the top bar's Back, shown as ever only with two crumbs or more, closes it,
   * where walking the history would leave the page. */
  back?: () => void;
}

const PublishMeta = createContext<(meta: ScreenMeta | null) => void>(() => undefined);
const PageMeta = createContext<ScreenMeta | null>(null);

/** The page's name as the rep sees it, the window title less "Atlas": what it shows when it says,
 * then its crumbs from here up ("Dana Whitfield · Rolodex"); empty when the page says nothing. */
export function pageName(meta: ScreenMeta | null): string {
  const crumbs = (meta?.crumbs ?? []).map(([label]) => label).reverse();
  return [...(meta?.title ? [meta.title] : []), ...crumbs].join(" · ");
}

export function ScreenMetaHost({ children }: { children: ReactNode }) {
  const [meta, setMeta] = useState<ScreenMeta | null>(null);
  const name = pageName(meta);
  const title = name ? `${name} · Atlas` : "Atlas";
  useEffect(() => {
    document.title = title;
  }, [title]);
  return (
    <PublishMeta value={setMeta}>
      <PageMeta value={meta}>{children}</PageMeta>
    </PublishMeta>
  );
}

/** The shell's side: what the page on screen says about itself. */
export function useShellMeta(): ScreenMeta | null {
  return use(PageMeta);
}

/** A page's side: call on every render with what is true now; it publishes when it changes. */
export function useScreenMeta(meta: ScreenMeta): void {
  const publish = use(PublishMeta);
  const signature = JSON.stringify({ ...meta, back: !!meta.back });
  const latest = useRef(meta);
  useEffect(() => {
    latest.current = meta;
  });
  // Published only when what it says changes, not each time a render builds it anew. Its Back
  // runs the page's latest, so one published renders ago never acts on what the page showed then.
  useEffect(() => {
    const { back, ...said } = latest.current;
    publish(back ? { ...said, back: () => latest.current.back?.() } : said);
  }, [signature, publish]);
  useEffect(() => () => publish(null), [publish]);
}
