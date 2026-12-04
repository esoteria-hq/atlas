// The frame every page sits in (old Atlas apps/desktop/src/renderer/paper/shell/Shell.tsx): the
// rail, the banners and the top bar, one scrolling view, the toast host and ⌘K. A takeover draws
// none of it, only a newer Atlas's note in the rail card's place. Escape leaves a field, then follows the page's crumb (Rule B); two fingers swipe back and forward; ⌘K
// opens search; a page's name or a door said over the window opens it; the menu's Back, Forward,
// Search, rail fold and Undo land here (`use-menu-commands.ts`).
import { useStore } from "@nanostores/react";
import { useModelOff } from "../../api/health";
import {
  type CSSProperties,
  type ReactNode,
  type RefObject,
  useEffect,
  useRef,
  useState,
} from "react";
import { Banners, useReachChanges } from "./Banners";
import { Palette } from "./Palette";
import { CrashBoundary } from "../../components/crash";
import { ToastHost } from "../../components/toast";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { KEEPS_ITS_PLACE, TAKEOVERS } from "./nav";
import { RAIL_FOLDED_WIDTH, RAIL_WIDTH, useRailFold } from "../../store/rail-fold";
import { Rail } from "./Rail";
import { createSwipeTracker } from "./swipe";
import { TopBar } from "./TopBar";
import { UpdateNote } from "./Updates";
import { $heardNotice, useHeard } from "./use-heard";
import { useMainAnnouncements } from "../../lib/use-main-announcements";
import { useLitInView } from "./lit-in-view";
import { useMenuCommands } from "./use-menu-commands";
import { useShellPhrases } from "./shell-phrases";
import { useTrafficLights } from "./traffic-lights";
import { type Crumb, useShellMeta } from "./screen-meta";
import { inField } from "../../components/open-layer";
import {
  comeBackByKey,
  comingBack,
  useKeepPlace,
  usePageAct,
  useReadingArrows,
} from "./keep-place";
import { useKeepOpenedInView } from "./open-in-view";
import { useStartingScroll } from "../../lib/starting-scroll";

/** The rail's width, for the grid to read as a CSS variable. */
const railStyle = (px: number): CSSProperties & { "--rail-width": string } => ({
  "--rail-width": `${px}px`,
});

export function Shell({ children }: { children: ReactNode }) {
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const takeover = TAKEOVERS.includes(nav.section);
  const fold = useRailFold();
  const railWidth = fold.folded ? RAIL_FOLDED_WIDTH : RAIL_WIDTH;
  const lights = useTrafficLights();
  // The narrow window's menu stays open only on the visit it was opened on: leaving closes it.
  const [menuVisit, setMenuVisit] = useState<number | null>(null);
  const menuOpen = menuVisit === nav.visit;
  const closeMenu = () => setMenuVisit(null);
  const [searching, setSearching] = useState(false);
  const meta = useShellMeta();
  useBackGestures(!takeover, meta?.crumbs);
  // Rule C: a page arrives with focus on main; coming back, on the row that was left; with no row,
  // ArrowDown finds the page's one act.
  const mainRef = useRef<HTMLElement | null>(null);
  useKeepPlace(mainRef, navigator.$nav);
  usePageAct(mainRef);
  useReadingArrows(mainRef);
  useKeepOpenedInView();
  useSearchKey(!takeover, setSearching);
  useTrailKey(!takeover);
  useReachChanges();
  useHeard(takeover);
  useLitInView();
  useShellPhrases(takeover);
  useMenuCommands({
    navigator,
    search: () => setSearching((was) => !was),
    fold: fold.toggle,
    enabled: !takeover,
  });

  // R31: the window says the model is off on its root, dismissed line or not; the capture reads it.
  const modelOff = useModelOff() || undefined;
  const page = (
    <CrashBoundary
      key={KEEPS_ITS_PLACE.includes(nav.section) ? nav.section : nav.visit}
      label={nav.section}
    >
      {children}
    </CrashBoundary>
  );
  if (takeover) {
    return (
      <div data-model-off={modelOff} className="h-dvh overflow-auto">
        {/* No rail, so no update card: a newer Atlas is this note instead. */}
        <div className="fixed top-12 right-6 z-10">
          <UpdateNote />
        </div>
        {page}
        <ToastHost />
        <HeardStatus />
      </div>
    );
  }
  return (
    <div
      data-model-off={modelOff}
      style={railStyle(railWidth)}
      className={cn(
        "grid h-dvh max-[760px]:grid-cols-1",
        "grid-cols-[var(--rail-width)_minmax(0,1fr)]",
      )}
    >
      <Rail
        fold={fold}
        lights={lights}
        menuOpen={menuOpen}
        onCloseMenu={closeMenu}
        onSearch={() => setSearching(true)}
      />
      <Palette
        open={searching}
        onClose={() => setSearching(false)}
        railWidth={fold.menu ? 0 : railWidth}
      />
      {menuOpen && (
        <div
          aria-hidden="true"
          className="fixed inset-0 z-50 bg-ink/20 min-[761px]:hidden"
          onClick={closeMenu}
        />
      )}
      {/* The page is a white sheet raised off the window's chalk (brand v5): the rail is the
          window, the sheet is the work. On a narrow window it runs edge to edge. */}
      <div className="m-2 ml-0 flex min-h-0 min-w-0 flex-col overflow-hidden rounded-sheet bg-paper-2 shadow-sheet max-[760px]:m-0 max-[760px]:rounded-none">
        <Banners />
        <TopBar
          folded={fold.folded}
          lights={lights}
          onMenu={() => setMenuVisit(menuOpen ? null : nav.visit)}
        />
        {/* Relative, so nothing placed absolutely in a page (screen readers' words) is placed by
            the window around it and hangs below the page as empty scroll (live 2026-10-20). */}
        <main
          ref={mainRef}
          // Focus rests here as a page arrives, with no ring (Rule C.1).
          tabIndex={-1}
          className="relative min-h-0 min-w-0 flex-1 overflow-auto outline-none [scrollbar-gutter:stable] focus-visible:outline-none"
        >
          {/* First in main, so the arriving page's starting scroll is set before its own. */}
          <StartingScroll main={mainRef} visit={nav.visit} />
          {page}
        </main>
        <ToastHost />
        <HeardStatus />
      </div>
    </div>
  );
}

/** Puts main at the arriving page's starting scroll (`lib/starting-scroll.ts`). Drawn first in
 * main, so it runs before the page's own scroll calls (R3). */
function StartingScroll({ main, visit }: { main: RefObject<HTMLElement | null>; visit: number }) {
  useStartingScroll(main, visit);
  return null;
}

/** The window's one status region for what words said over it did (R28), and its assertive region
 * for what main announces (Windows: "Listening", a capsule notice): visually hidden, each read
 * once. The second takes no alert role, which a page's own error holds. */
function HeardStatus() {
  const heard = useStore($heardNotice);
  const announced = useMainAnnouncements();
  return (
    <>
      <div role="status" aria-live="polite" data-heard-status="" className="sr-only">
        {heard && <span key={heard.at}>{heard.notice}</span>}
      </div>
      <div aria-live="assertive" data-announced="" className="sr-only">
        {announced && <span key={announced.at}>{announced.words}</span>}
      </div>
    </>
  );
}

/** The window's own Escape (RULINGS-R5-VERDICT Rule B), after a menu, dialog, the palette or an
 * open thing on the page took theirs (`components/open-layer.tsx`): a field being edited gives up
 * focus; else, where the top bar shows a crumb, the crumb's own place opens (the same move as
 * pressing it, which ⌘[ undoes); on a page with no crumb, nothing. Escape never walks history:
 * Back and Forward are ⌘[ and ⌘] and two fingers swiping, which this also handles. */
function useBackGestures(enabled: boolean, crumbs: readonly Crumb[] | undefined) {
  const navigator = useNavigator();
  const up = useRef(crumbs);
  useEffect(() => {
    up.current = crumbs;
  });
  useEffect(() => {
    if (!enabled) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented || event.repeat || event.isComposing)
        return;
      const target = event.target;
      // R142 (G6): Escape never leaves focus on nothing. A field being edited gives its focus to
      // the page's scrolling region (main), so the next Tab goes on into the page, not the rail.
      if (inField(target)) {
        if (target instanceof HTMLElement) toPage(target);
        return;
      }
      const path = up.current ?? [];
      const crumb = path.length > 1 ? path.at(-2)?.[1] : undefined;
      if (!crumb) {
        // Nothing to close and nowhere up to go: focus that was on nothing rests on the page.
        if (!document.activeElement || document.activeElement === document.body) toPage(null);
        return;
      }
      event.preventDefault();
      // Up a crumb by Escape is a come-back made with a key: the row left is shown (10.8).
      comeBackByKey(() => {
        comingBack({ section: crumb[0], id: crumb[1]?.id ?? null }, () =>
          navigator.go(crumb[0], crumb[1]),
        );
      });
    };
    const onWheel = createSwipeTracker({
      back: navigator.swipeBack,
      forward: navigator.swipeForward,
    });
    window.addEventListener("keydown", onKey);
    window.addEventListener("wheel", onWheel, { passive: true });
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("wheel", onWheel);
    };
  }, [enabled, navigator]);
}

/** Gives focus to the page's scrolling region (main) from `from` (a field), or from nothing: the
 * window's page, never the body (R142). */
function toPage(from: HTMLElement | null): void {
  const main = document.querySelector<HTMLElement>("main");
  if (main) main.focus({ preventScroll: true });
  else from?.blur();
}

/** ⌥⌘I (Ctrl+Alt+I on Windows), the macOS inspector key, opens What Atlas did from any page. */
function useTrailKey(enabled: boolean) {
  const navigator = useNavigator();
  useEffect(() => {
    if (!enabled) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.isComposing || !(event.metaKey || event.ctrlKey) || !event.altKey) return;
      if (event.code !== "KeyI") return;
      event.preventDefault();
      navigator.go("trail");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [enabled, navigator]);
}

/** ⌘K (Ctrl+K on Windows) opens and closes search from any page. */
function useSearchKey(enabled: boolean, setOpen: (open: (was: boolean) => boolean) => void) {
  useEffect(() => {
    if (!enabled) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.isComposing || !(event.metaKey || event.ctrlKey) || event.key.toLowerCase() !== "k")
        return;
      event.preventDefault();
      setOpen((was) => !was);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [enabled, setOpen]);
}
