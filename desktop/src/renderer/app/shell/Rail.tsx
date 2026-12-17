// The rail (old Atlas apps/desktop/src/renderer/paper/shell/Shell.tsx `Rail`): the brand, Search,
// the pages (Home, Needs you, the Work row with its flyout menu beside the rail,
// then the records), the user's chats taking all the room left, and the foot: a new Atlas's card
// and the account row, whose
// menu opens upward with the account line, What Atlas did, Connectors, counting the apps that need
// the user (old Atlas paper/shell/connectors-need.ts), and Settings. The pages are few rows so the
// chats have the rail's room. RAIL_WIDTH wide or folded to icons, a menu over the page on a narrow
// window. On a Mac the brand sits on its own row under the window's traffic lights, and
// their row drags the window. The Dock's badge counts what needs the user now (the set that rings,
// so it clears as they act: Apple HIG, a badge counts what's unread). Beside the brand, the
// workspace switch (Atlas | Code, as Claude Desktop's): in Code the pages and chats give way to the
// Code rail (app/code/CodeRail.tsx), and Search and the foot stay.
import { useStore } from "@nanostores/react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { useCustomMcp } from "../../api/custom-mcp";
import { useLostConnectors } from "../../api/local-connectors";
import { APP_LOCKUP, AtlasMark, Lockup } from "../../components/brand";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { onPcKeyboard } from "../../lib/platform";
import { useHoverPeek } from "../../lib/use-hover-peek";
import { cn } from "../../lib/utils";
import { blockedConnections, needCounts, useNeeds } from "../../api/needs";
import { type AppMode, setAppMode, useAppModeOf } from "../../store/app-mode";
import { useNavigator } from "../../store/nav";
import { CodeRail } from "../code";
import { lostIds } from "../connectors/connector-words";
import { useReadPageAhead } from "../page-reads";
import { RailSessions } from "../session";
import { ACCOUNT_MENU, type Destination, DAY, RECORDS, WORK, WORK_PAGE } from "./nav";
import { Keycap } from "../../components/ui/keycap";
import { RAIL_WIDTH, type RailFold } from "../../store/rail-fold";
import { AccountMenu } from "./RailMenus";
import { RailWork } from "./RailWork";
import { RailIcon } from "./RailIcon";
import { UpdateCard } from "./UpdateCard";
import { useUpdateFoot } from "./use-update";
import { type Badge, RailButton, railPlace } from "./RailRow";

const SHORT_FOLDED_ROWS_GAP = "[@media(max-height:674px)]:gap-0.5!";

export const SHORT_OPEN_ROWS = "[@media(max-height:760px)]:gap-0";

const LIT_ROW = '[aria-current="page"], [data-rail-here]';

export function Rail({
  fold,
  lights,
  menuOpen,
  onCloseMenu,
  onSearch,
}: {
  fold: RailFold;
  lights: boolean;
  menuOpen: boolean;
  onCloseMenu: () => void;
  onSearch: () => void;
}) {
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const { lit, onAccount } = railPlace(nav);
  const mode = useAppModeOf(nav.section);
  const { items, bothListsRead } = useNeeds();
  const lost = lostIds(useLostConnectors(), useCustomMcp().data?.connections ?? []);
  const blocked = blockedConnections(items);
  const lostOnNeeds = lost.filter((id) => blocked.has(id)).length;
  const { stops: now, all: waiting } = bothListsRead ? needCounts(items) : { stops: 0, all: 0 };
  useEffect(() => {
    window.atlas.dock.setBadge(now);
  }, [now]);
  // Cleared only on unmount: a 0 between two counts blinks the Dock.
  useEffect(() => () => window.atlas.dock.setBadge(0), []);
  const needs: Partial<Record<Destination["section"], number>> = {
    approvals: now || waiting,
  };
  const badges: Partial<Record<Destination["section"], Badge>> = {
    approvals: now
      ? { tone: "ink", said: `${now} stopping Atlas, ${waiting} in all` }
      : { tone: "grey", said: `${waiting}` },
  };
  const readAhead = useReadPageAhead();
  const navRef = useRef<HTMLElement>(null);
  const { peeking, closePeek, onPointerEnter, onPointerLeave, onPointerDown } = useHoverPeek(
    navRef,
    fold.folded && !fold.menu,
  );
  const shownFolded = fold.folded && !peeking;
  const middleRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const here = middleRef.current?.querySelector<HTMLElement>(LIT_ROW);
    here?.scrollIntoView?.({ block: "nearest" });
  }, [lit, shownFolded]);
  const [foldPressShield, setFoldPressShield] = useState<DOMRect | null>(null);
  const [foldSeen, setFoldSeen] = useState({ folded: fold.folded, held: false });
  if (foldSeen.folded !== fold.folded)
    setFoldSeen({
      folded: fold.folded,
      held: document.activeElement?.hasAttribute("data-rail-fold-key") === true,
    });
  const focusedFor = useRef<typeof foldSeen | null>(null);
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
      className={cn(shownFolded ? "self-center" : "ml-auto")}
      aria-label={fold.folded ? "Expand sidebar" : "Collapse sidebar"}
      title={fold.folded ? "Expand sidebar" : "Collapse sidebar"}
      onClick={(event) => {
        if (event.detail > 0) setFoldPressShield(event.currentTarget.getBoundingClientRect());
        closePeek();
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
      folded={shownFolded}
      needs={needs[destination.section]}
      badge={badges[destination.section]}
      onClick={() => navigator.go(destination.section)}
      onAhead={() => readAhead(destination.section)}
    >
      <RailIcon name={destination.icon} />
    </RailButton>
  );

  // The pages are one even column, the day, the Work row and its areas, and the records. A screen
  // reader still hears the day, the work areas and the records as groups.
  const rows = cn("flex flex-col gap-0.5", SHORT_OPEN_ROWS, shownFolded && SHORT_FOLDED_ROWS_GAP);
  const pages = (
    <div data-rail-pages="" className={cn("flex-none", rows)}>
      <div role="group" aria-label="Today" className={rows}>
        {DAY.map(page)}
      </div>
      <RailWork
        here={lit === WORK_PAGE.section || WORK.some(({ section }) => section === lit)}
        folded={shownFolded}
      />
      <div role="group" aria-label="Records" className={rows}>
        {RECORDS.map(page)}
      </div>
    </div>
  );
  return (
    <nav
      ref={navRef}
      aria-label="Atlas"
      data-rail-peeking={peeking ? "" : undefined}
      inert={fold.menu && !menuOpen}
      style={peeking ? { width: RAIL_WIDTH } : undefined}
      onPointerEnter={onPointerEnter}
      onPointerLeave={onPointerLeave}
      onPointerDown={onPointerDown}
      className={cn(
        "relative flex h-full min-w-0 flex-col gap-px overflow-hidden bg-paper px-2.5 pb-3",
        peeking && "absolute inset-y-0 left-0 z-40 border-r border-hair-2 shadow-pop",
        "max-[760px]:fixed max-[760px]:inset-y-0 max-[760px]:left-0 max-[760px]:z-60 max-[760px]:w-[280px] max-[760px]:shadow-pop max-[760px]:transition-transform",
        !menuOpen && "max-[760px]:-translate-x-full",
      )}
    >
      <RailHead
        folded={shownFolded}
        menu={fold.menu}
        lights={lights}
        onCloseMenu={onCloseMenu}
        foldKey={foldKey}
        mode={mode}
      />
      <RailButton
        label="Search or ask"
        here={false}
        folded={shownFolded}
        onClick={() => {
          closePeek();
          onSearch();
        }}
        end={<Keycap>{onPcKeyboard() ? "Ctrl K" : "⌘K"}</Keycap>}
      >
        <RailIcon name="search" />
      </RailButton>
      {!shownFolded && (
        <div
          aria-hidden="true"
          data-rail-search-rule=""
          className="mx-1.5 my-2.5 h-px flex-none bg-hair-2 [@media(max-height:760px)]:my-1"
        />
      )}
      {shownFolded ? (
        <div
          data-rail-middle=""
          className="-mx-2.5 flex min-h-0 flex-1 scroll-pt-1 flex-col overflow-y-auto px-2.5 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
        >
          <div ref={middleRef} className="flex flex-none flex-col py-1">
            {mode === "code" ? (
              <CodeRail folded />
            ) : (
              <>
                {pages}
                <RailSessions folded />
              </>
            )}
          </div>
        </div>
      ) : (
        <div
          data-rail-open-middle=""
          className="-mx-2.5 flex min-h-0 flex-1 flex-col overflow-y-auto px-2.5 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
        >
          <div ref={middleRef} className="flex flex-[1_0_auto] flex-col pt-1">
            {mode === "code" ? (
              <CodeRail folded={false} />
            ) : (
              <>
                {pages}
                <div data-rail-chats-room="" className="flex min-h-24 flex-[1_1_0px] flex-col">
                  <RailSessions folded={false} />
                </div>
              </>
            )}
          </div>
        </div>
      )}
      <div
        data-rail-foot=""
        className={cn(
          "mt-auto flex flex-none flex-col gap-0.5 pt-2.5",
          SHORT_OPEN_ROWS,
          shownFolded && cn("[@media(max-height:674px)]:pt-1.5", SHORT_FOLDED_ROWS_GAP),
        )}
      >
        {shownFolded && !fold.menu && foldKey}
        <RailUpdate folded={shownFolded} offScreen={fold.menu && !menuOpen} />
        <AccountMenu
          folded={shownFolded}
          here={onAccount || ACCOUNT_MENU.some(({ section }) => section === lit)}
          lost={lost.length}
          connectors={lost.length - lostOnNeeds}
        />
      </div>
      {foldPressShield && (
        <div
          data-rail-fold-shield=""
          aria-hidden="true"
          ref={() => {
            const drop = () => setFoldPressShield(null);
            // A pointer that left before the shield was drawn gets no leave event: a move outside
            // ends it.
            const away = ({ clientX: x, clientY: y }: PointerEvent) => {
              if (
                x < foldPressShield.left ||
                x > foldPressShield.right ||
                y < foldPressShield.top ||
                y > foldPressShield.bottom
              )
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
          style={{
            left: foldPressShield.left,
            top: foldPressShield.top,
            width: foldPressShield.width,
            height: foldPressShield.height,
          }}
          onPointerLeave={() => setFoldPressShield(null)}
          onPointerDown={(event) => event.preventDefault()}
        />
      )}
    </nav>
  );
}

const MODES: readonly { mode: AppMode; label: string; icon: "chat" | "eng" }[] = [
  { mode: "work", label: "Atlas", icon: "chat" },
  { mode: "code", label: "Code", icon: "eng" },
];

/** Atlas | Code: one pill of two icon keys (the rail's head never sets "Atlas" as text), beside
 * the lockup open and stacked under the mark folded. Open, it takes the room up to the fold key,
 * so the key's own `ml-auto` keeps it at the row's end. */
function ModeSwitch({ mode, folded }: { mode: AppMode; folded: boolean }) {
  const navigator = useNavigator();
  const pill = (
    <div
      role="group"
      aria-label="Workspace mode"
      data-rail-mode=""
      className={cn(
        "no-drag flex flex-none gap-0.5 rounded-[10px] bg-paper-3 p-0.5",
        folded && "mb-2.5 flex-col self-center",
      )}
    >
      {MODES.map((each) => (
        <button
          key={each.mode}
          data-raw="tab"
          type="button"
          aria-label={each.label}
          aria-pressed={mode === each.mode}
          title={each.label}
          onClick={() => {
            setAppMode(each.mode);
            navigator.go(each.mode === "code" ? "code" : "home");
          }}
          className={cn(
            "flex size-7 items-center justify-center rounded-[6px] text-ink-3 transition-colors duration-150 hover:text-ink",
            "aria-pressed:bg-paper-2 aria-pressed:text-ink aria-pressed:shadow-(--shadow-sheet)",
          )}
        >
          <Icon name={each.icon} size="xs" />
        </button>
      ))}
    </div>
  );
  return folded ? pill : <div className="flex min-w-0 flex-1 justify-end">{pill}</div>;
}

function RailUpdate({ folded, offScreen }: { folded: boolean; offScreen: boolean }) {
  const { card } = useUpdateFoot(folded);
  return card && !offScreen && <UpdateCard card={card} />;
}

export const RAIL_LOCKUP = APP_LOCKUP;

function RailHead({
  folded,
  menu,
  lights,
  onCloseMenu,
  foldKey,
  mode,
}: {
  folded: boolean;
  menu: boolean;
  lights: boolean;
  onCloseMenu: () => void;
  foldKey: ReactNode;
  mode: AppMode;
}) {
  const navigator = useNavigator();
  return (
    <>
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
          lights ? "pt-[49px]" : "pt-3.5",
        )}
      >
        <div
          data-rail-brand=""
          className={cn(
            "mb-2.5 flex h-10 items-center gap-2.5 px-2",
            !folded && "gap-2 pr-0",
            lights && "h-11",
            folded && "justify-center px-0",
          )}
        >
          <button
            type="button"
            aria-label="Atlas home"
            // Folded, the key is the tile alone, so its ring takes the tile's corners.
            className={cn("no-drag flex min-w-0 items-center", folded && "rounded-[4px]")}
            onClick={() => navigator.go("home")}
          >
            {folded ? <AtlasMark size={20} /> : <Lockup size={RAIL_LOCKUP} />}
          </button>
          {!folded && <ModeSwitch mode={mode} folded={false} />}
          {menu ? (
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
        {folded && <ModeSwitch mode={mode} folded />}
      </div>
    </>
  );
}
