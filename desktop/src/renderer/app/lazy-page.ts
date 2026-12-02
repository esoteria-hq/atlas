// A page the main window loads only when it is first wanted, so launch reads only what the first
// frame draws. `prefetchPages` loads the rail's right after the first paint and the rest once the
// window is idle; a page loaded that way draws at once, with no Suspense fallback, because it is
// held here once loaded.
import { type ComponentType, createElement, type FunctionComponent, use } from "react";
import { type Cancel, nextFrame, whenIdle } from "../lib/timers";

const loaders: (() => Promise<unknown>)[] = [];
/** Each lazy page's own load, by the view that draws it. */
const loadOf = new WeakMap<object, () => Promise<unknown>>();
/** However busy the window stays, the next load starts after this long. */
const IDLE_AT_MOST_MS = 2_000;

export function lazyPage<P extends object>(
  load: () => Promise<ComponentType<P>>,
): FunctionComponent<P> {
  let page: ComponentType<P> | null = null;
  let loading: Promise<ComponentType<P>> | null = null;
  const get = () =>
    (loading ??= load().then(
      (loaded) => (page = loaded),
      (error: unknown) => {
        // A failed load is tried again the next time the page is wanted.
        loading = null;
        throw error;
      },
    ));
  loaders.push(get);
  // Until it is loaded the page suspends on its load; the window's Suspense draws nothing meanwhile.
  const LazyPage = function LazyPage(props: P) {
    return createElement(page ?? use(get()), props);
  };
  loadOf.set(LazyPage, get);
  return LazyPage;
}

/** Loads a lazy page's code now, as the pointer comes over its way in (app/page-reads.ts), so it
 * draws at once when opened: one not loaded yet holds React's Suspense fallback at least 300 ms.
 * Nothing for a page in the first chunk; a failed load is tried again when the page is wanted. */
export async function loadPageAhead(view: object): Promise<void> {
  await loadOf
    .get(view)?.()
    .catch(() => undefined);
}

/** Every lazy page loaded now; tests wait on it so a page opens as it did when it was eager. */
export const loadPages = (): Promise<unknown> => Promise.all(loaders.map((load) => load()));

/** Loads the pages in `soon` (the rail's) right after the first frame is on screen, idle or not,
 * then every other lazy page (and anything else in `extra`) one at a time while the window is
 * idle. A page clicked before its code loaded drew nothing for 300 ms (ESO-484: Routines, 22 ms
 * after the window drew), and the window is seldom idle in its first second. Returns a stop for the
 * effect that started it. */
export function prefetchPages(
  extra: (() => Promise<unknown>)[] = [],
  soon: readonly object[] = [],
): () => void {
  const frame = nextFrame(() => {
    for (const view of soon) void loadPageAhead(view);
  });
  const idle = oneAtATimeWhenIdle([...loaders, ...extra]);
  return () => {
    frame();
    idle();
  };
}

/** Runs each of `queue` in turn, the next only once the last has settled and the window is idle
 * again, starting after the next frame; none where the window can't tell when it is idle. Returns
 * the stop. */
export function oneAtATimeWhenIdle(queue: (() => Promise<unknown>)[]): () => void {
  const left = [...queue];
  let idle: Cancel | null = null;
  const next = () => {
    idle = null;
    const run = left.shift();
    if (!run) return;
    void run()
      .catch(() => undefined)
      .then(() => {
        if (left.length) idle = whenIdle(IDLE_AT_MOST_MS, next);
      });
  };
  const frame = nextFrame(() => {
    idle = whenIdle(IDLE_AT_MOST_MS, next);
  });
  return () => {
    left.length = 0;
    frame();
    idle?.();
  };
}
