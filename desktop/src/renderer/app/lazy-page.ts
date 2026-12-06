// A page the main window loads only when first wanted, so launch reads only the first frame's.
import { type ComponentType, createElement, type FunctionComponent, use } from "react";
import { type Cancel, nextFrame, whenIdle } from "../lib/timers";

const loaders: (() => Promise<unknown>)[] = [];
const loadOf = new WeakMap<object, () => Promise<unknown>>();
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
        loading = null;
        throw error;
      },
    ));
  loaders.push(get);
  const LazyPage = function LazyPage(props: P) {
    return createElement(page ?? use(get()), props);
  };
  loadOf.set(LazyPage, get);
  return LazyPage;
}

// A page not loaded yet holds React's Suspense fallback at least 300 ms, so it loads ahead.
/** Loads a lazy page's code now; nothing for a page in the first chunk. */
export async function loadPageAhead(view: object): Promise<void> {
  await loadOf
    .get(view)?.()
    .catch(() => undefined);
}

export const loadPages = (): Promise<unknown> => Promise.all(loaders.map((load) => load()));

/** Loads `soon` after the first frame, then the other pages while idle; returns the stop. */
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

/** Runs `queue` one at a time while idle (none where idle can't be told); returns the stop. */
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
