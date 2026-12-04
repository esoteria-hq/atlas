// The rail (old Atlas apps/desktop/src/renderer/paper/shell/Shell.tsx `Rail`): the brand, Search,
// the pages (Home, Needs you, one Work row whose menu opens beside the rail with the five areas,
// then the records), the user's chats taking all the room left, and the foot: a new Atlas's card,
// Tell us, which opens a box for a few words to Esoteria (TellUs.tsx; not on a self-hosted Atlas,
// whose notes nobody at Esoteria reads), and the account row, whose
// menu opens upward with the account line, What Atlas did, Connectors, counting the apps that need
// the user (old Atlas paper/shell/connectors-need.ts), and Settings. The pages are few rows so the
// chats have the rail's room. RAIL_WIDTH wide or folded to icons, a menu over the page on a narrow
// window. On a Mac the brand sits on its own row under the window's traffic lights (A-R20), and
// their row drags the window. The Dock's badge counts what needs the user now (the set that rings,
// so it clears as they act: Apple HIG, a badge counts what's unread; ESO-101 C1).
import { useStore } from "@nanostores/react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { useCustomMcp } from "../../api/custom-mcp";
import { useLostConnectors } from "../../api/local-connectors";
import { useSelfHosted } from "../../api/self-hosted";
import { APP_LOCKUP, Knot, Lockup } from "../../components/brand";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { onPcKeyboard } from "../../lib/platform";
import { cn } from "../../lib/utils";
import { blockedConnections, needCounts, useNeeds } from "../../api/needs";
import { useNavigator } from "../../store/nav";
import { lostIds } from "../connectors/connector-words";
import { useReadPageAhead } from "../page-reads";
import { RailSessions } from "../session";
import { ACCOUNT_MENU, type Destination, DAY, RECORDS, WORK } from "./nav";
import { Keycap } from "../../components/ui/keycap";
import { bringClear, FadeScroll } from "../../components/fade-scroll";
import type { RailFold } from "../../store/rail-fold";
import { AccountMenu, WorkMenu } from "./RailMenus";
import { RailIcon } from "./RailIcon";
import { UpdateCard } from "./UpdateCard";
import { useUpdateFoot } from "./use-update";
import { type Badge, RailButton, railPlace } from "./RailRow";
import { TellUsDialog } from "./TellUs";

/** Under the same ceiling the open rail's gap-0 (SHORT_OPEN_ROWS) would close the short rows up:
 * they keep their 2 px. */
const SHORT_FOLDED_ROWS_GAP = "[@media(max-height:674px)]:gap-0.5!";

/** M11 (RULINGS-AREAS, fix round item 21): under 760 px of window height the open rail's rows
 * stand 30 px apart, row to row. The rows were already 30 px tall there; the 2 px between them
 * goes, which gives the chats back about 22 px, so two are whole at 1024x720. Folded, R211's rules
 * hold as before. */
export const SHORT_OPEN_ROWS = "[@media(max-height:760px)]:gap-0";

/** The lit page's row in a rail middle: a page or foot row, or the folded Chats mark on a chat. */
const LIT_ROW = '[aria-current="page"], [data-rail-here]';
export function Rail({
  fold,
  lights,
  menuOpen,
  onCloseMenu,
  onSearch,
}: {
  fold: RailFold;
  /** A Mac's traffic lights sit over the rail's top. */
  lights: boolean;
  menuOpen: boolean;
  onCloseMenu: () => void;
  /** Opens ⌘K. */
  onSearch: () => void;
}) {
  const navigator = useNavigator();
  const { lit, onAccount } = railPlace(useStore(navigator.$nav));
  const { items, loaded } = useNeeds();
  // Every lost connection as Connectors counts it, built-in and custom, by its connection id.
  const lost = lostIds(useLostConnectors(), useCustomMcp().data?.connections ?? []);
  const blocked = blockedConnections(items);
  const lostOnNeeds = lost.filter((id) => blocked.has(id)).length;
  // R117 (D2): no count before the read it counts has answered, so a number is never drawn and
  // then changed under the user.
  const { stops: now, all: waiting } = loaded ? needCounts(items) : { stops: 0, all: 0 };
  // The Dock says what needs the user now while the window is hidden; a rail that goes (a
  // takeover) clears it.
  useEffect(() => {
    window.atlas.dock.setBadge(now);
  }, [now]);
  // Cleared only when the rail goes, never between two counts (a 0 between them blinks the Dock).
  useEffect(() => () => window.atlas.dock.setBadge(0), []);
  const needs: Partial<Record<Destination["section"], number>> = {
    // What has stopped Atlas is the number that matters (REDESIGN-R5 15.10): shown on ink while
    // anything does, else the total on grey.
    approvals: now || waiting,
  };
  const badges: Partial<Record<Destination["section"], Badge>> = {
    approvals: now
      ? { tone: "ink", said: `${now} stopping Atlas, ${waiting} in all` }
      : { tone: "grey", said: `${waiting}` },
  };
  const readAhead = useReadPageAhead();
  // R214, 10.21 ruling 1: on an arrival and on a fold, the current page's row is brought clear in
  // the middle, folded and open: whole, in full ink, never the fading row.
  const middleRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const box = middleRef.current?.closest<HTMLElement>("[data-fade-scroll]");
    if (!box) return;
    const here = [...box.querySelectorAll<HTMLElement>(LIT_ROW)].find(
      (row) => row.parentElement?.closest("[data-fade-scroll]") === box,
    );
    if (here) bringClear(box, here);
  }, [lit, fold.folded]);
  // After a pointer press on the fold key, the box it had takes the pointer and does nothing until
  // the pointer is outside it, so a second press there presses nothing. A key, the window's blur
  // or a resize ends it too.
  const [shield, setShield] = useState<DOMRect | null>(null);
  const [tellingUs, setTellingUs] = useState(false);
  const selfHosted = useSelfHosted();
  // 10.21 G6: whenever the fold changes while the fold key holds focus, read before the change is
  // drawn, whatever caused it (the key, the menu's command, the window's width), the keyboard's
  // place goes with the key to its new place; nowhere, if the rail is a menu with no fold key. If
  // the key did not hold focus, focus stays where it is.
  const [foldSeen, setFoldSeen] = useState({ folded: fold.folded, held: false });
  if (foldSeen.folded !== fold.folded)
    setFoldSeen({
      folded: fold.folded,
      held: document.activeElement?.hasAttribute("data-rail-fold-key") === true,
    });
  const focusedFor = useRef<typeof foldSeen | null>(null);
  // The fold key: open, at the head's right; folded, first in the foot (10.21 ruling 2).
  const foldKey = (
    <Button
      ref={(key) => {
        if (!key || !foldSeen.held || focusedFor.current === foldSeen) return;
        focusedFor.current = foldSeen;
        key.focus({ preventScroll: true });
      }}
      data-rail-fold-key=""
      variant="ghost"
      size="icon-sm"
      className={cn(fold.folded ? "self-center" : "ml-auto")}
      aria-label={fold.folded ? "Expand sidebar" : "Collapse sidebar"}
      title={fold.folded ? "Expand sidebar" : "Collapse sidebar"}
      onClick={(event) => {
        if (event.detail > 0) setShield(event.currentTarget.getBoundingClientRect());
        fold.toggle();
      }}
    >
      <RailIcon name="panel" />
    </Button>
  );
  const page = (destination: Destination) => (
    <RailButton
      key={destination.section}
      label={destination.label}
      here={lit === destination.section}
      folded={fold.folded}
      needs={needs[destination.section]}
      badge={badges[destination.section]}
      onClick={() => navigator.go(destination.section)}
      onAhead={() => readAhead(destination.section)}
    >
      <RailIcon name={destination.icon} />
    </RailButton>
  );

  // The pages are one even column, the day, the Work row and the records, so the chats under them
  // have the rail's room. A screen reader still hears the day and the records as groups, and the
  // Work row says it opens a menu.
  const rows = cn("flex flex-col gap-0.5", SHORT_OPEN_ROWS, fold.folded && SHORT_FOLDED_ROWS_GAP);
  const pages = (
    <div data-rail-pages="" className={cn("flex-none", rows)}>
      <div role="group" aria-label="Today" className={rows}>
        {DAY.map(page)}
      </div>
      {WORK.length > 0 && (
        <WorkMenu here={WORK.some(({ section }) => section === lit)} folded={fold.folded} />
      )}
      <div role="group" aria-label="Records" className={rows}>
        {RECORDS.map(page)}
      </div>
    </div>
  );
  return (
    <nav
      aria-label="Atlas"
      // A closed menu is off screen and out of the Tab order.
      inert={fold.menu && !menuOpen}
      className={cn(
        // The rail never scrolls (R81): its head and foot keep their place at every window height;
        // open, only the chats between them scroll; folded, only the middle (R214).
        "relative flex min-w-0 flex-col gap-px overflow-hidden bg-paper px-2.5 pb-3",
        "max-[760px]:fixed max-[760px]:inset-y-0 max-[760px]:left-0 max-[760px]:z-60 max-[760px]:w-[280px] max-[760px]:shadow-pop max-[760px]:transition-transform",
        !menuOpen && "max-[760px]:-translate-x-full",
      )}
    >
      <RailHead fold={fold} lights={lights} onCloseMenu={onCloseMenu} foldKey={foldKey} />
      <RailButton
        label="Search or ask"
        here={false}
        folded={fold.folded}
        onClick={onSearch}
        end={<Keycap>{onPcKeyboard() ? "Ctrl K" : "⌘K"}</Keycap>}
      >
        <RailIcon name="search" />
      </RailButton>
      {/* The mockup's hairline between Search and the pages, on the open rail only: the folded
          middle's room is measured (R211). */}
      {!fold.folded && (
        <div
          aria-hidden="true"
          data-rail-search-rule=""
          className="mx-1.5 my-2.5 h-px flex-none bg-hair-2 [@media(max-height:760px)]:my-1"
        />
      )}
      {/* Folded, the head (the mark), Search and the foot (the fold key first) are pinned and
          always whole; the middle (the pages and the Chats mark) takes the room left and scrolls
          inside itself under the rail's fade when it does not fit. The middle has 4 px of room at
          its top and foot, a focus ring's reach, as at its sides, and 4 px of top scroll padding,
          so arriving at Home still lands on scroll 0. */}
      {fold.folded ? (
        <FadeScroll
          data-rail-middle=""
          keepClear={LIT_ROW}
          className="-mx-2.5 flex flex-1 scroll-pt-1 flex-col px-2.5"
        >
          <div ref={middleRef} className="flex flex-none flex-col py-1">
            {pages}
            <RailSessions folded />
          </div>
        </FadeScroll>
      ) : (
        // R214 on the open rail too (Fable, 2026-11-13): the head and the foot are pinned and
        // whole at every height; only this middle scrolls, and only once the work rows and the
        // chats' floor no longer fit. Where the rail fits, it fills the room and the chats scroll
        // inside themselves as before. 10.14: 4 px at the top, a focus ring's reach, so Home's ring
        // is whole; none at the foot, where the chats mark focus inside themselves.
        <FadeScroll
          data-rail-open-middle=""
          keepClear={LIT_ROW}
          className="-mx-2.5 flex flex-1 flex-col px-2.5"
        >
          <div ref={middleRef} className="flex flex-[1_0_auto] flex-col pt-1">
            {pages}
            {/* The chats take the room left, never less than their label row and one chat. */}
            <div data-rail-chats-room="" className="flex min-h-24 flex-[1_1_0px] flex-col">
              <RailSessions folded={false} />
            </div>
          </div>
        </FadeScroll>
      )}
      <div
        data-rail-foot=""
        className={cn(
          "mt-auto flex flex-none flex-col gap-0.5 pt-2.5",
          SHORT_OPEN_ROWS,
          fold.folded && cn("[@media(max-height:674px)]:pt-1.5", SHORT_FOLDED_ROWS_GAP),
        )}
      >
        {/* 10.21 ruling 2: folded, the fold key stands first in the foot, pinned with it. */}
        {fold.folded && !fold.menu && foldKey}
        <RailUpdate folded={fold.folded} offScreen={fold.menu && !menuOpen} />
        {!selfHosted && (
          <RailButton
            label="Tell us"
            here={false}
            folded={fold.folded}
            onClick={() => setTellingUs(true)}
          >
            <RailIcon name="pen" />
          </RailButton>
        )}
        {tellingUs && <TellUsDialog onClose={() => setTellingUs(false)} />}
        {/* A loss whose own card is on Needs you is said there once: Connectors draws no count for
            it, and its name still says it needs you (R70). */}
        <AccountMenu
          folded={fold.folded}
          here={onAccount || ACCOUNT_MENU.some(({ section }) => section === lit)}
          lost={lost.length}
          connectors={lost.length - lostOnNeeds}
        />
      </div>
      {shield && (
        <div
          data-rail-fold-shield=""
          aria-hidden="true"
          ref={() => {
            // A key, the window's blur or a resize ends the shield too.
            const drop = () => setShield(null);
            // A pointer that left before the shield was drawn is never told it left: a move
            // outside its box ends it.
            const away = ({ clientX: x, clientY: y }: PointerEvent) => {
              if (x < shield.left || x > shield.right || y < shield.top || y > shield.bottom)
                drop();
            };
            window.addEventListener("keydown", drop);
            window.addEventListener("blur", drop);
            window.addEventListener("resize", drop);
            window.addEventListener("pointermove", away);
            return () => {
              window.removeEventListener("pointermove", away);
              window.removeEventListener("keydown", drop);
              window.removeEventListener("blur", drop);
              window.removeEventListener("resize", drop);
            };
          }}
          className="no-drag fixed z-60"
          style={{ left: shield.left, top: shield.top, width: shield.width, height: shield.height }}
          onPointerLeave={() => setShield(null)}
          onPointerDown={(event) => event.preventDefault()}
        />
      )}
    </nav>
  );
}

/** A new Atlas, above the account row: its own component, so the minute it reads the
 * clock (a card put off until tomorrow) redraws it alone. Drawn only while the rail is on screen,
 * not in a narrow window's closed menu: a card drawn is a card seen ("You're on Atlas" shows once). */
function RailUpdate({ folded, offScreen }: { folded: boolean; offScreen: boolean }) {
  const { card } = useUpdateFoot(folded);
  return card && !offScreen && <UpdateCard card={card} />;
}

/** The open rail's lockup: `Lockup size={21}`, 40 px tall and about 167 px wide (A-R20). */
export const RAIL_LOCKUP = APP_LOCKUP;

/** The brand, the menu's close key and, open, the fold key, pinned while the rail scrolls under
 * them. Folded, the same box with the mark alone (10.21 ruling 2). */
function RailHead({
  fold,
  lights,
  onCloseMenu,
  foldKey,
}: {
  fold: RailFold;
  lights: boolean;
  onCloseMenu: () => void;
  /** The fold key, drawn here while the rail is open. */
  foldKey: ReactNode;
}) {
  const navigator = useNavigator();
  const { folded } = fold;
  return (
    <>
      {/* The traffic lights' row drags the window: open, the whole row, now that the brand has a
          row of its own under it (A-R20); folded, the lights' column as before. */}
      {lights && (
        <div
          aria-hidden="true"
          data-rail-lights=""
          className={cn("drag absolute top-0 left-0", folded ? "h-9 w-16" : "h-[49px] w-full")}
        />
      )}
      <div
        className={cn(
          "sticky top-0 z-1 flex flex-col gap-0.5 bg-paper",
          // V-R17: open, the lockup keeps the brand's clear space from the lights (16.4 pt for its
          // 32.8 px mark): the brand row starts at 49, the mark's top dots at 52.2, 17.2 under the
          // lights' lowest edge (35). The rows pay for it, 1 px each (RAIL_ROW), not the chats.
          // 10.21 ruling 2: folded, the same box, so nothing under it moves on the fold.
          lights ? "pt-[49px]" : "pt-3.5",
        )}
      >
        <div
          data-rail-brand=""
          className={cn(
            "mb-2.5 flex h-10 items-center gap-2.5 px-2",
            // Open, the 40 px lockup needs 167 px: the fold key takes the row's right edge and an
            // 8 px gap, leaving 168, so the drawing is never squeezed (it was 159 px wide).
            !folded && "gap-2 pr-0",
            lights && "h-11",
            folded && "justify-center px-0",
          )}
        >
          <button
            type="button"
            aria-label="Atlas home"
            // Folded, the key is the round mark alone, so its ring is round.
            className={cn("no-drag flex min-w-0 items-center", folded && "rounded-full")}
            onClick={() => navigator.go("home")}
          >
            {/* Folded, the mark alone; open, the lockup at 40 px tall on Mac and elsewhere, so its
                "by esoteria" reads at the app's own 12 px text (A-R20). Only sized, never redrawn. */}
            {folded ? <Knot size={20} /> : <Lockup size={RAIL_LOCKUP} />}
          </button>
          {fold.menu ? (
            <Button
              variant="ghost"
              size="icon-sm"
              className="ml-auto"
              aria-label="Close menu"
              title="Close menu"
              onClick={onCloseMenu}
            >
              <Icon name="x" size="s" />
            </Button>
          ) : (
            !folded && foldKey
          )}
        </div>
      </div>
    </>
  );
}
