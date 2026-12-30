// Where the main window is: the navigation stack as a store, one per window.
import { atom, type ReadableAtom } from "nanostores";
import { createContext, use } from "react";
import { RETURNABLE_SECTIONS, type Section } from "../lib/nav-places";
import {
  back,
  canGoBack,
  navigate,
  navInit,
  type NavEntry,
  type NavOpts,
  type NavState,
  remember,
  replace,
  settle,
  swipeBack,
  swipeForward,
} from "../lib/nav-stack";

export interface Navigator {
  $nav: ReadableAtom<NavState>;
  go(section: Section, opts?: NavOpts): void;
  /** Go somewhere in place of the screen the user is on: Back skips it. */
  replace(section: Section, opts?: NavOpts): void;
  /** Back: where the user came from, else `fallback`. */
  back(fallback: Section): void;
  /** Whether Back has somewhere the user has been to return to. */
  canGoBack(): boolean;
  swipeBack(): void;
  swipeForward(): void;
  remember(view: Readonly<Record<string, string>>): void;
  /** The screen the user is on, opened on nothing in particular, is now on `id`. */
  settle(id: string): void;
}

// In sessionStorage, which a reload keeps and a new window starts without.
const PLACE = "atlas.nav.place";

const RETURNS_TO: ReadonlySet<string> = new Set<Section>(RETURNABLE_SECTIONS);

const textOrNull = (value: unknown): value is string | null =>
  value === null || typeof value === "string";

interface KeptPlace {
  at: NavEntry;
  from: NavEntry | null;
}

function isEntry(kept: unknown): kept is NavEntry {
  if (typeof kept !== "object" || kept === null) return false;
  const field = (name: string): unknown => Reflect.get(kept, name);
  const section = field("section");
  const view = field("view");
  return (
    typeof section === "string" &&
    RETURNS_TO.has(section) &&
    textOrNull(field("id")) &&
    textOrNull(field("tab")) &&
    (field("message") === undefined || textOrNull(field("message"))) &&
    (view === null || typeof view === "object")
  );
}

function placeBeforeReload(): KeptPlace | null {
  try {
    const kept: unknown = JSON.parse(sessionStorage.getItem(PLACE) ?? "null");
    if (!isEntry(kept)) return null;
    const from: unknown = Reflect.get(kept, "from");
    const { section, id, tab, view } = kept;
    const message = kept.message ?? null;
    return {
      at: { section, id, tab, message, view },
      from: isEntry(from) ? { ...from, message: from.message ?? null } : null,
    };
  } catch {
    return null;
  }
}

function keepPlace({ section, id, tab, message, view, history }: NavState): void {
  if (!RETURNS_TO.has(section)) return;
  const cameFrom = history.at(-1);
  try {
    sessionStorage.setItem(
      PLACE,
      JSON.stringify({
        section,
        id,
        tab,
        message,
        view,
        from: cameFrom && RETURNS_TO.has(cameFrom.section) ? cameFrom : null,
      }),
    );
  } catch {
    // Storage refused (a private window): a reload lands on Home, as it did before.
  }
}

function placeFromUrl(): NavEntry | null {
  try {
    const params = new URLSearchParams(window.location.search);
    const section = params.get("section");
    const id = params.get("id");
    if (section === "session" && id && id.trim()) {
      return { section: "session", id: id.trim(), tab: null, message: null, view: null };
    }
    return null;
  } catch {
    return null;
  }
}

/** The window's navigator, opening where the window was before a reload, else a deep-linked
 * pop-out session from the URL, else on `start`. */
export function createNavigator(start: Section = "home"): Navigator {
  const kept = placeBeforeReload();
  const fromUrl = kept ? null : placeFromUrl();
  const $nav = atom<NavState>(
    kept
      ? { ...navInit(start), ...kept.at, history: kept.from ? [kept.from] : [] }
      : fromUrl
        ? { ...navInit(start), ...fromUrl, history: [] }
        : navInit(start),
  );
  $nav.listen(keepPlace);
  return {
    $nav,
    go: (section, opts) => $nav.set(navigate($nav.get(), section, opts)),
    replace: (section, opts) => $nav.set(replace($nav.get(), section, opts)),
    back: (fallback) => $nav.set(back($nav.get(), fallback)),
    canGoBack: () => canGoBack($nav.get()),
    swipeBack: () => $nav.set(swipeBack($nav.get())),
    swipeForward: () => $nav.set(swipeForward($nav.get())),
    remember: (view) => $nav.set(remember($nav.get(), view)),
    settle: (id) => $nav.set(settle($nav.get(), id)),
  };
}

/** The same navigator, whose place moves on only once the page there can be drawn: until then the
 * page the user is on stays, never an empty sheet. `loading` is a page's wait, or null for none. */
export function holdNavigator(
  navigator: Navigator,
  loading: (section: Section) => Promise<unknown> | null,
): Navigator {
  const $shown = atom<NavState>(navigator.$nav.get());
  navigator.$nav.listen((next) => {
    const wait = loading(next.section);
    if (!wait) return $shown.set(next);
    void wait.then(() => {
      if (navigator.$nav.get() === next) $shown.set(next);
    });
  });
  return { ...navigator, $nav: $shown };
}

export const NavigatorContext = createContext<Navigator | null>(null);

export function useNavigator(): Navigator {
  const navigator = use(NavigatorContext);
  if (!navigator) throw new Error("useNavigator needs the main window's NavigatorContext");
  return navigator;
}
