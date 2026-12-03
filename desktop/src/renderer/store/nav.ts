// Where the main window is: the navigation stack as a store, one per window, so the rail, the top
// bar and the page all follow it.
import { atom, type ReadableAtom } from "nanostores";
import { createContext, use } from "react";
import { EVERY_PAGE, type Section } from "../app/shell/nav";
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
} from "../app/shell/nav-stack";

export interface Navigator {
  $nav: ReadableAtom<NavState>;
  go(section: Section, opts?: NavOpts): void;
  /** Go somewhere in place of the screen the rep is on: Back skips it. */
  replace(section: Section, opts?: NavOpts): void;
  /** Back: where the rep came from, else `fallback`. */
  back(fallback: Section): void;
  /** Whether Back has somewhere the rep has been to return to. */
  canGoBack(): boolean;
  swipeBack(): void;
  swipeForward(): void;
  remember(view: Readonly<Record<string, string>>): void;
  /** The screen the rep is on, opened on nothing in particular, is now on `id`. */
  settle(id: string): void;
}

/** Where a reload finds the window (⌘R, or a page process that died and was reloaded): the screen
 * the rep was on, never Home (live 2026-11-03 a reload mid-task landed on Home). Kept in the
 * window's sessionStorage, which a reload keeps and a new window starts without. */
const PLACE = "atlas.nav.place";

/** The screens a reload may come back to: every page and the records opened from them; never a
 * takeover, which is shown for what is true when the window opens. */
const RETURNS_TO: ReadonlySet<string> = new Set<Section>([
  ...EVERY_PAGE.map((page) => page.section),
  "session",
  "meeting",
  "person",
  "company",
  "deal",
  "topic",
]);

const textOrNull = (value: unknown): value is string | null =>
  value === null || typeof value === "string";

/** Where the window was, and the screen it was opened from: a reload keeps both, so the crumb and
 * Back still name where the user came from (a brief opened from Home says Home, never Documents). */
interface KeptPlace {
  at: NavEntry;
  from: NavEntry | null;
}

/** A kept entry, as long as it still names a screen a reload may come back to. */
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
    (view === null || typeof view === "object")
  );
}

function placeBeforeReload(): KeptPlace | null {
  try {
    const kept: unknown = JSON.parse(sessionStorage.getItem(PLACE) ?? "null");
    if (!isEntry(kept)) return null;
    const from: unknown = Reflect.get(kept, "from");
    const { section, id, tab, view } = kept;
    return { at: { section, id, tab, view }, from: isEntry(from) ? from : null };
  } catch {
    return null;
  }
}

function keepPlace({ section, id, tab, view, history }: NavState): void {
  if (!RETURNS_TO.has(section)) return;
  const cameFrom = history.at(-1);
  try {
    sessionStorage.setItem(
      PLACE,
      JSON.stringify({
        section,
        id,
        tab,
        view,
        from: cameFrom && RETURNS_TO.has(cameFrom.section) ? cameFrom : null,
      }),
    );
  } catch {
    // Storage refused (a private window): a reload lands on Home, as it did before.
  }
}

/** The window's navigator, opening where the window was before a reload, else on `start`. */
export function createNavigator(start: Section = "home"): Navigator {
  const kept = placeBeforeReload();
  const $nav = atom<NavState>(
    kept
      ? { ...navInit(start), ...kept.at, history: kept.from ? [kept.from] : [] }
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

export const NavigatorContext = createContext<Navigator | null>(null);

export function useNavigator(): Navigator {
  const navigator = use(NavigatorContext);
  if (!navigator) throw new Error("useNavigator needs the main window's NavigatorContext");
  return navigator;
}
