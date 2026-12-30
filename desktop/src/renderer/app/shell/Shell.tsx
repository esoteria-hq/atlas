// The frame every page sits in: the rail, the banners, the top bar, one scrolling view, the toasts
// and ⌘K.
// Ported from old Atlas apps/desktop/src/renderer/paper/shell/Shell.tsx.
import "./shell.css";
import { useStore } from "@nanostores/react";
import { useModelOff } from "../../api/health";
import { useRepZone } from "../../api/settings";
import { useZoneHour } from "../../store/hour-off";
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
import { ShortcutsModal } from "./ShortcutsModal";
import { SendFeedbackDialog } from "../settings/SendFeedbackDialog";
import { NewTeammateDialog } from "../teammates/NewTeammateDialog";
import { CrashBoundary } from "../../components/crash";
import { SunWay } from "../../components/orb/SunWay";
import { $openSky } from "../../store/open-sky";
import { ToastHost } from "../../components/toast";
import { VoiceCallFloatingPill } from "../voice/VoiceCallDock";
import { useHandLight } from "../../lib/hand-light";
import { useSecondPress } from "../../lib/second-press";
import { cn } from "../../lib/utils";
import { type Navigator, NavigatorContext, useNavigator } from "../../store/nav";
import { KEEPS_ITS_PLACE, TAKEOVERS } from "./nav";
import { RAIL_FOLDED_WIDTH, useRailFold } from "../../store/rail-fold";
import { useSearching } from "../../store/searching";
import { Rail, type RailMode } from "./Rail";
import { RailDivider } from "./RailDivider";
import { createSwipeTracker } from "./swipe";
import { UnderSky } from "../../components/ask-float";
import { AtlasSun } from "./AtlasSun";
import { OpenSearch, PageOrb } from "./PageOrb";
import { TopBar } from "./TopBar";
import { UpdateNote } from "./Updates";
import { $heardNotice, useHeard } from "./use-heard";
import { useMainAnnouncements } from "../../lib/use-main-announcements";
import { useLitInView } from "./lit-in-view";
import { useMenuCommands } from "./use-menu-commands";
import { useReachForAtlas } from "../../components/orb/use-reach";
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
import { useHoverPeek } from "../../lib/use-hover-peek";

const railStyle = (px: number): CSSProperties & { "--rail-width": string } => ({
  "--rail-width": `${px}px`,
});

export function Shell({ shown, children }: { shown?: Navigator; children: ReactNode }) {
  const navigator = useNavigator();
  // The page on the sheet: the place the user is at, once it can be drawn. The rail goes at once.
  const there = shown ?? navigator;
  const nav = useStore(there.$nav);
  const takeover = TAKEOVERS.includes(nav.section);
  const fold = useRailFold();
  const railWidth = fold.folded ? RAIL_FOLDED_WIDTH : fold.expandedWidth;
  const lights = useTrafficLights();
  const [menuVisit, setMenuVisit] = useState<number | null>(null);
  const menuOpen = menuVisit === nav.visit;
  const closeMenu = () => setMenuVisit(null);
  const railRef = useRef<HTMLElement>(null);
  const peek = useHoverPeek(railRef, !takeover && fold.folded && !fold.menu);
  const [searching, setSearching] = useSearching();
  const [about, setAbout] = useState<string | null>(null);
  const search = (thing?: string) => {
    setAbout(thing ?? null);
    setSearching(true);
  };
  const toggleSearch = (next: (was: boolean) => boolean) => {
    setAbout(null);
    setSearching(next);
  };
  const [railMode, setRailMode] = useState<RailMode>("chat");
  const [newTeammateOpen, setNewTeammateOpen] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const meta = useShellMeta();
  useBackGestures(!takeover, meta?.crumbs);
  const mainRef = useRef<HTMLElement | null>(null);
  useKeepPlace(mainRef, there.$nav);
  usePageAct(mainRef);
  useReadingArrows(mainRef);
  useKeepOpenedInView();
  useShellKeys(!takeover, toggleSearch, setShortcutsOpen);
  useTrailKey(!takeover);
  useReachChanges();
  useHeard(takeover);
  useHandLight(nav.visit);
  useSecondPress();
  useZoneHour(useRepZone());
  useLitInView();
  useReachForAtlas(search, nav.visit);
  useShellPhrases(takeover);
  useMenuCommands({
    navigator,
    search: () => toggleSearch((was) => !was),
    fold: fold.toggle,
    feedback: () => setFeedbackOpen(true),
    enabled: !takeover,
  });

  const modelOff = useModelOff() || undefined;
  const openSky = useStore($openSky);
  const page = (
    <CrashBoundary
      key={KEEPS_ITS_PLACE.includes(nav.section) ? nav.section : nav.visit}
      label={nav.section}
    >
      <UnderSky value>
        <NavigatorContext value={there}>{children}</NavigatorContext>
      </UnderSky>
    </CrashBoundary>
  );
  if (takeover) {
    return (
      <div data-model-off={modelOff} className="h-dvh overflow-auto">
        <div className="fixed top-12 right-6 z-10">
          <UpdateNote />
        </div>
        {page}
        <ToastHost />
        <VoiceCallFloatingPill />
        <HeardStatus />
      </div>
    );
  }
  return (
    <OpenSearch value={search}>
      <div
        data-model-off={modelOff}
        style={railStyle(railWidth)}
        className={cn(
          "grid h-dvh max-[760px]:grid-cols-1",
          "grid-cols-[var(--rail-width)_minmax(0,1fr)]",
        )}
      >
        <div className="relative min-h-0 min-w-0 max-[760px]:contents">
          <Rail
            navRef={railRef}
            peek={peek}
            fold={fold}
            lights={lights}
            menuOpen={menuOpen}
            mode={railMode}
            onModeChange={setRailMode}
            onCloseMenu={closeMenu}
            onSearch={() => search()}
            onFeedback={() => setFeedbackOpen(true)}
          />
          {!fold.folded && !fold.menu && (
            <RailDivider
              width={fold.expandedWidth}
              maxWidth={fold.maxWidth}
              onResize={fold.setWidth}
              onReset={fold.resetWidth}
            />
          )}
        </div>
        <Palette
          open={searching}
          about={about}
          onClose={() => setSearching(false)}
          onNewTeammate={() => setNewTeammateOpen(true)}
          onOpenCode={() => {
            setRailMode("code");
            if (fold.folded) fold.toggle();
          }}
        />
        <NewTeammateDialog open={newTeammateOpen} onOpenChange={setNewTeammateOpen} />
        <ShortcutsModal open={shortcutsOpen} onClose={() => setShortcutsOpen(false)} />
        <SendFeedbackDialog open={feedbackOpen} onOpenChange={setFeedbackOpen} />
        {menuOpen && (
          <div
            aria-hidden="true"
            className="fixed inset-0 z-50 bg-ink/20 min-[761px]:hidden"
            onClick={closeMenu}
          />
        )}
        <div
          data-sheet=""
          className="main-sheet relative isolate m-2 ml-0 flex min-h-0 min-w-0 flex-col overflow-hidden rounded-sheet bg-paper-2 max-[760px]:m-0 max-[760px]:rounded-none"
        >
          <SunWay
            stand={
              (nav.section === "session" && openSky) || (nav.section === "home" ? "home" : "page")
            }
            scroller={mainRef}
          />
          <Banners />
          {/* TopBar sits later in DOM order than Rail, so its drag region overrides Rail's no-drag overlays in Chromium. */}
          <TopBar
            folded={fold.folded}
            lights={lights}
            draggable={!peek.peeking && !menuOpen}
            onMenu={() => setMenuVisit(menuOpen ? null : nav.visit)}
          />
          {/* Relative, so a page's absolutely placed screen-reader words can't hang below it as empty scroll. */}
          <main
            ref={mainRef}
            tabIndex={-1}
            className="relative z-1 min-h-0 min-w-0 flex-1 overflow-auto outline-none focus-visible:outline-none"
          >
            <StartingScroll main={mainRef} visit={nav.visit} />
            {page}
          </main>
          <AtlasSun onReach={() => search()} />
          <PageOrb />
          <ToastHost />
          <VoiceCallFloatingPill />
          <HeardStatus />
        </div>
      </div>
    </OpenSearch>
  );
}

function StartingScroll({ main, visit }: { main: RefObject<HTMLElement | null>; visit: number }) {
  useStartingScroll(main, visit);
  return null;
}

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
      if (inField(target)) {
        if (target instanceof HTMLElement) toPage(target);
        return;
      }
      const path = up.current ?? [];
      const crumb = path.length > 1 ? path.at(-2)?.[1] : undefined;
      if (!crumb) {
        if (!document.activeElement || document.activeElement === document.body) toPage(null);
        return;
      }
      event.preventDefault();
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

function toPage(from: HTMLElement | null): void {
  const main = document.querySelector<HTMLElement>("main");
  if (main) main.focus({ preventScroll: true });
  else from?.blur();
}

function inBrowserPage(event: KeyboardEvent): boolean {
  if (event.defaultPrevented) return true;
  const el = event.target instanceof Element ? event.target : null;
  return Boolean(el?.closest("[data-holder='user']"));
}

function useTrailKey(enabled: boolean) {
  const navigator = useNavigator();
  useEffect(() => {
    if (!enabled) return;
    const onKey = (event: KeyboardEvent) => {
      if (inBrowserPage(event)) return;
      if (event.isComposing || !(event.metaKey || event.ctrlKey) || !event.altKey) return;
      if (event.code !== "KeyI") return;
      event.preventDefault();
      navigator.go("trail");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [enabled, navigator]);
}

function useShellKeys(
  enabled: boolean,
  setSearchOpen: (open: (was: boolean) => boolean) => void,
  setShortcutsOpen: (open: (was: boolean) => boolean) => void,
) {
  useEffect(() => {
    if (!enabled) return;
    const onKey = (event: KeyboardEvent) => {
      if (inBrowserPage(event)) return;
      if (event.isComposing || !(event.metaKey || event.ctrlKey) || event.altKey) return;
      if (event.key.toLowerCase() === "k") {
        event.preventDefault();
        setSearchOpen((was) => !was);
      } else if (event.key === "/" || event.code === "Slash") {
        event.preventDefault();
        setShortcutsOpen((was) => !was);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [enabled, setSearchOpen, setShortcutsOpen]);
}
