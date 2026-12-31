// What needs the user, drawn once for the Needs you page and for Home: one thing open at a time.
import { useStore } from "@nanostores/react";
import {
  type ReactNode,
  use,
  useEffect,
  useEffectEvent,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { NOTHING_SEEN, seenOf, useCardSeen } from "../../api/card-seen";
import {
  liveTasks,
  needingCardsOf,
  useExecutionCards,
  waitsOnRep,
  workOf,
} from "../../api/executions";
import {
  type Need,
  type NeedWhen,
  $openNeedKey,
  needCounts,
  needWords,
  needWorths,
  whenWords,
  WHENS,
} from "../../api/needs";
import { inPlayWords } from "../../api/worth";
import { CardCloses, CardPile, RovingCards } from "../../components/card-frame";
import { OpenLayer } from "../../components/open-layer";
import { WalkGroup } from "../../components/walk";
import { useApprovals } from "../../store/approvals";
import {
  $inView,
  $target,
  arrive,
  leave,
  type MovedBy,
  onRow,
  show,
  unlight,
} from "../../store/voice";
import { DecideContext, GroupGoesContext } from "../approvals/decide-context";
import { takesVoice } from "../approvals/card-voice";
import { ReasonPlace } from "../cards/DismissReasons";
import { SAME_SENTENCE_MS } from "../cards/use-asking";
import { everyday } from "./RowQuickActions";
import { InRow } from "../home/home-leaf";
import { inAskBox } from "../../components/row-hand";
import { HomeMore, HomeRows } from "../home/home-parts";
import { after, nextFrame } from "../../lib/timers";
import { focusFree, notePress, type PressNote } from "../shell/keep-place";
import { bringOpenedIntoView } from "../shell/open-in-view";
import { cn } from "../../lib/utils";
import { type Variant, variant } from "../../lib/variant";
import { listKey } from "../../components/long-list";
import { needLight } from "./need-marks";
import { HearsOf, NeedRow } from "./NeedRow";
import { ClampedLetter, OpenNeed } from "./OpenNeed";
import "../session/hand.css";
import { LiftsOff } from "./LiftsOff";
import { MoreTile, WaitsTile } from "./NeedTile";
import { useAskedWords } from "./asked-question";
import { answerGoes, bringBack, flyOff, goesNow, groupGoes, useOffQueue } from "./flown";
import { type StepBy, Tray } from "./tray-motion";

/** How long a row or card the list drew keeps trying to take focus. */
export const FOCUS_WAIT_MS = 1000;

type FocusWanted = {
  key: string;
  to: "card" | "row";
  wasAt: number | null;
  scrolledTo?: number;
  placed?: boolean;
  press: PressNote;
} | null;

function focusTarget(want: NonNullable<FocusWanted>): HTMLElement | null {
  return want.to === "card"
    ? (document
        .querySelector<HTMLElement>(`[data-need="${CSS.escape(want.key)}"]`)
        ?.querySelector<HTMLElement>("section") ?? null)
    : document.querySelector<HTMLElement>(`[data-need-row="${CSS.escape(want.key)}"]`);
}

/** Holds the row where the closed card's top was for the whole focus wait, not one frame: the card
 * that rests at the top opens again and settles a frame later. Lets go once the user scrolls. */
function keepWhereCardWas(want: NonNullable<FocusWanted>, row: HTMLElement): void {
  const pane = row.closest("main");
  if (want.to !== "row" || want.wasAt === null || !pane) return;
  if (want.scrolledTo !== undefined && Math.abs(pane.scrollTop - want.scrolledTo) > 1) {
    want.wasAt = null;
    return;
  }
  const off = row.getBoundingClientRect().top - want.wasAt;
  if (Math.abs(off) >= 1) pane.scrollTop += off;
  want.scrolledTo = pane.scrollTop;
}

function stillOn(want: NonNullable<FocusWanted>): boolean {
  const active = document.activeElement;
  const key = CSS.escape(want.key);
  return want.to === "card"
    ? !!active?.closest(`[data-need-row="${key}"]`)
    : !!active?.closest(`[data-need="${key}"]`);
}

function rowWithFocus(): string | undefined {
  return document.activeElement?.closest<HTMLElement>("[data-need-row]")?.dataset.needRow;
}

function focusLost(): boolean {
  const active = document.activeElement;
  return !active || active === document.body || active.tagName === "MAIN" || !active.isConnected;
}

/** How long an open card takes to close before the list draws its row. */
export const CLOSE_MS = 150;

function useOpen(items: readonly Need[], picked: string | null, movedAtPick: UserMove) {
  const moved = useUserMove();
  const movedTo = moved ? ownCard(items, moved) : undefined;
  const pickedNeed = items.find((need) => need.key === picked);
  if (movedTo && moved !== movedAtPick) return { need: movedTo, resting: false };
  return { need: pickedNeed ?? items[0], resting: true };
}

/** The next thing in line after `key` as the list stood, else the last one before it. */
function lineAfter(order: string, key: string, items: readonly Need[]): string | null {
  const was = order.split("\n");
  const at = was.indexOf(key);
  const still = (one: string) => items.some((need) => need.key === one);
  return (
    was.slice(at + 1).find(still) ?? was.slice(0, Math.max(0, at)).reverse().find(still) ?? null
  );
}

const ownCard = (items: readonly Need[], move: NonNullable<UserMove>) =>
  items.find(
    (need) =>
      need.from === "approval" &&
      (need.group ?? [need.part]).some((part) => part.card.id === move.card),
  );

type UserMove = { card: string; by: MovedBy } | null;
const usersOwn = (move: UserMove): UserMove => (move?.by === "window" ? null : move);

function useUserMove(): UserMove {
  const moved = useStore($inView);
  const [held, setHeld] = useState<UserMove>(() => usersOwn(moved));
  if (moved?.by !== "window" && moved !== held) setHeld(moved);
  return moved?.by === "window" ? held : moved;
}

export function NeedsList({
  items: given,
  grouped = false,
  first,
  more,
  picked: pickedFromOutside = null,
  clampLetters = false,
  startShut = false,
  onShut,
}: {
  items: readonly Need[];
  grouped?: boolean;
  first?: number;
  more?: (rest: number) => void;
  picked?: string | null;
  clampLetters?: boolean;
  startShut?: boolean;
  onShut?: (openFirst: (() => void) | null) => void;
}) {
  const [tray] = useState(() => (grouped ? new Tray() : null));
  const off = useOffQueue();
  // Off the queue, though what waits out its Undo keeps its place on the tray.
  const cells = tray ? given.filter((need) => !off.answered(need)) : given;
  const items = tray ? cells.filter((need) => !off.flown(need)) : given;
  // On Needs you and in Home's row a card doesn't stand where its row does, so closing it moves
  // no page to keep the two level.
  const inPlace = !use(InRow) && !tray;
  const [mine, setMine] = useState<{
    key: string;
    under: string | null;
    moved: UserMove;
    /** Opened as the one before it went, not by the user. */
    next?: true;
  } | null>(null);
  const [movedAtStart] = useState(() => usersOwn($inView.get()));
  const [atRest, setAtRest] = useState<UserMove>(movedAtStart);
  const ours = mine && mine.under === pickedFromOutside ? mine : null;
  const picked = ours ? ours.key : pickedFromOutside;
  const { need: opening, resting } = useOpen(items, picked, ours ? ours.moved : atRest);
  const moved = useUserMove();
  const movedNow = useRef(moved);
  const latestMove = () => {
    const now = $inView.get();
    return now?.by === "window" ? movedNow.current : now;
  };
  const [shut, setShut] = useState<{ moved: UserMove; picked: string | null } | null>(() =>
    startShut ? { moved: movedAtStart, picked: pickedFromOutside } : null,
  );
  const reopened = !!shut && moved !== shut.moved && !!moved && !!ownCard(items, moved);
  const shutNow = !!shut && shut.picked === pickedFromOutside && !reopened;
  const elsewhere = onRow(useStore($target));
  const open = shutNow || elsewhere ? undefined : opening;
  // As the open card goes, the one after it opens, wherever in the queue that is, and stays open
  // though something before it comes, or comes back.
  const listed = items.map((need) => need.key).join("\n");
  const [line, setLine] = useState<{ listed: string; open: string | null }>({ listed, open: null });
  if (tray && (line.listed !== listed || line.open !== (open?.key ?? null))) {
    setLine({ listed, open: open?.key ?? null });
    const went = line.open !== null && !items.some((need) => need.key === line.open);
    const next = went ? lineAfter(line.listed, line.open ?? "", items) : null;
    if (next)
      setMine({
        key: next,
        under: pickedFromOutside,
        moved,
        ...(next !== items[0]?.key && { next: true as const }),
      });
  }
  const drawn = cells.map((need) => `${need.key}${off.flown(need) ? " waits" : ""}`).join("\n");
  const openAt = useRef<HTMLDivElement>(null);
  useCardSeen(openAt, open ? seenOf(open) : NOTHING_SEEN);
  const [closing, setClosing] = useState<string | null>(null);
  // Tried from React's commit and then each frame for a second: a frame before React draws the row
  // finds nothing to focus.
  const focusNext = useRef<FocusWanted>(null);
  const placeFocus = (want: FocusWanted) => {
    if (!want || focusNext.current !== want) return;
    const here = focusTarget(want);
    if (!here) return;
    if (!here.contains(document.activeElement)) {
      if (!want.placed && !focusFree(here.closest("main"), want.press)) {
        focusNext.current = null;
        return;
      }
      if (want.placed && !focusLost() && !stillOn(want)) return;
      want.placed = true;
      here.focus({ preventScroll: true });
    }
    keepWhereCardWas(want, here);
  };
  const watchFocus = (want: Omit<NonNullable<FocusWanted>, "press">, press = notePress()) => {
    const wanted = { ...want, press };
    focusNext.current = wanted;
    after(FOCUS_WAIT_MS, () => {
      if (focusNext.current === wanted) focusNext.current = null;
    });
    const step = () => {
      if (focusNext.current !== wanted) return;
      placeFocus(wanted);
      nextFrame(step);
    };
    nextFrame(step);
  };
  useLayoutEffect(() => {
    // What held the keyboard went: it goes to the card that is open now, else to the nearest tile.
    // A wait for a card that has itself gone since is over.
    const went = tray?.settle(open?.key ?? null, drawn);
    const waits = focusNext.current;
    if (tray && open && waits?.to === "card" && waits.key !== open.key)
      watchFocus({ key: open.key, to: "card", wasAt: null });
    else if (went && !waits) {
      if (open) watchFocus({ key: open.key, to: "card", wasAt: null });
      else tray?.land();
    }
    placeFocus(focusNext.current);
  });
  const shutIds = shutNow
    ? items.flatMap((need) =>
        need.from === "approval" ? (need.group ?? [need.part]).map((part) => part.card.id) : [],
      )
    : [];
  const shutKey = shutIds.join(" ");
  useEffect(() => unlight(shutKey ? shutKey.split(" ") : []), [shutKey]);
  const cameNext = !!ours?.next && open?.key === ours.key;
  const restingKey =
    open && ((resting && !ours && !pickedFromOutside) || cameNext) ? open.key : null;
  const wantsLight = useRef(true);
  const wasElsewhere = useRef(elsewhere);
  const lighted = useRef(false);
  // An effect event, since React's compiler skips an effect whose deps rule is disabled.
  const lightAtRest = useEffectEvent(() => {
    if (wasElsewhere.current && !elsewhere) wantsLight.current = true;
    wasElsewhere.current = elsewhere;
    if (!restingKey || !(wantsLight.current || cameNext)) return;
    const need = items.find((one) => one.key === restingKey);
    const frame = need ? frameOf(need) : null;
    if (!need || !frame) return;
    wantsLight.current = false;
    arrive(
      frame,
      need.from === "approval" && !need.group && takesVoice(need.part.card),
      lighted.current,
    );
    lighted.current = true;
  });
  useEffect(() => lightAtRest(), [restingKey, elsewhere]);
  // A list taken away also stops its focus wait, so it never takes focus to a row another list
  // draws.
  useEffect(
    () => () => {
      leave();
      focusNext.current = null;
    },
    [],
  );
  const openNeedKey = open?.key ?? null;
  useEffect(() => {
    $openNeedKey.set(openNeedKey);
    return () => $openNeedKey.set(null);
  }, [openNeedKey]);
  const approvals = useApprovals();
  const fromOf = workOf(useExecutionCards().data?.cards ?? []);
  const openThis = (need: Need, how: "press" | "step" | "next" = "press", focus = true) => {
    tray?.opens(how, need.key);
    const card = need.from === "approval" ? need.part.card.id : null;
    setShut(null);
    setClosing(null);
    const frame = card ?? frameOf(need);
    if (frame) show(frame);
    if (frame && need.from === "approval" && !need.group && !takesVoice(need.part.card))
      arrive(frame, false);
    setMine({ key: need.key, under: pickedFromOutside, moved: latestMove() });
    const find = () => document.querySelector<HTMLElement>(`[data-need="${CSS.escape(need.key)}"]`);
    if (focus) watchFocus({ key: need.key, to: "card", wasAt: null });
    if (!tray) bringOpenedIntoView(find);
  };
  /** The thing after the open one, or before it, stopping at the ends; the keyboard goes along when
   * it is on the card. */
  const step = (by: 1 | -1, how: StepBy) => {
    const at = open ? items.indexOf(open) : by > 0 ? -1 : items.length;
    const next = items[at + by];
    if (next && next !== open) openThis(next, "step", how === "card");
  };
  useEffect(() => {
    movedNow.current = moved;
    tray?.hears({
      step,
      next: () => {
        const after = items[(open ? items.indexOf(open) + 1 : 0) % items.length];
        if (after && after !== open) openThis(after, "next", false);
      },
      open: (key) => {
        const need = given.find((one) => one.key === key);
        if (need) openThis(need);
      },
      heard: (heard, typed) => {
        if (open?.from === "work") answerGoes(open.work, heard, typed ? SAME_SENTENCE_MS : 0);
        else if (open && !open.group && open.part.card.id === heard.target)
          goesNow(open.part.card, heard, approvals.decided);
      },
      sent: (key) => {
        const need = items.find((one) => one.key === key);
        if (need?.from === "approval") flyOff(need.part.card.id);
      },
    });
  });
  const aside = (need: Need) => need !== open;
  const drawOf = (need: Need) => (
    <ReasonPlace key={need.key} place={{ list: "needs", need }}>
      <NeedRow need={need} tile={grouped} fromOf={fromOf} onOpen={() => openThis(need)} />
    </ReasonPlace>
  );
  const firstShut = shutNow && !grouped ? items[0] : undefined;
  const offerFirst = useEffectEvent(() => {
    if (!onShut) return;
    onShut(firstShut ? () => openThis(firstShut) : null);
  });
  const firstShutKey = firstShut?.key;
  useEffect(() => offerFirst(), [onShut, firstShutKey]);
  const closedBy = useRef<PressNote | null>(null);
  const closed = (need: Need) => {
    setClosing(null);
    leave();
    const restsOn = items.find((one) => one.key === pickedFromOutside) ?? items[0];
    const card = document.querySelector<HTMLElement>(`[data-need="${CSS.escape(need.key)}"]`);
    const wasAt = inPlace ? (card?.getBoundingClientRect().top ?? null) : null;
    tray?.opens("close");
    const press = closedBy.current ?? notePress();
    closedBy.current = null;
    // On the tray a card closes to its tile and none opens in its place.
    const stays = startShut || !!tray || need.key === restsOn?.key;
    const movedTo = document.activeElement !== press.held ? rowWithFocus() : undefined;
    // A card "next" opened from beyond what is listed has no row to go back to: the first has.
    const listsIt = first === undefined || items.indexOf(need) < first;
    const row = listsIt ? need.key : (restsOn?.key ?? need.key);
    if (inAskBox()) focusNext.current = null;
    else if (!movedTo) watchFocus({ key: row, to: "row", wasAt }, press);
    else
      watchFocus({
        key: movedTo,
        to: !stays && movedTo === restsOn?.key ? "card" : "row",
        wasAt: inPlace ? (document.activeElement?.getBoundingClientRect().top ?? null) : null,
      });
    if (stays) setShut({ moved: latestMove(), picked: pickedFromOutside });
    else {
      setShut(null);
      setMine(null);
      setAtRest(latestMove());
      wantsLight.current = true;
      const lit = $target.get();
      if (need.from === "approval" && lit === need.part.card.id) $target.set(null);
    }
  };
  const close = (need: Need) => () => {
    closedBy.current = notePress();
    // On the tray it shrinks to its tile at once.
    if (tray || window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) closed(need);
    else setClosing(need.key);
  };
  const closeLater = useEffectEvent((key: string) => {
    const going = items.find((need) => need.key === key);
    if (!going) return;
    return after(CLOSE_MS, () => closed(going));
  });
  useEffect(() => (closing ? closeLater(closing) : undefined), [closing]);
  // Work that asks for several things at once is several cards, so none of them tops the pile.
  const underneath = (need: Need) =>
    need.from === "work" && needingCardsOf(need.work).length > 1 ? 0 : items.length - 1;
  const opened = (need: Need) => (
    <OpenLayer key={need.key} onClose={close(need)}>
      <div
        ref={openAt}
        data-need={need.key}
        {...listKey(need.key)}
        className={
          tray
            ? "need-open"
            : cn(
                "flex flex-col gap-3 motion-reduce:animate-none",
                closing === need.key ? "animate-close" : "lands",
              )
        }
      >
        <LiftsOff need={need.key} />
        <RovingCards value>
          <CardPile value={underneath(need)}>
            <CardCloses value={close(need)}>
              <ReasonPlace place={{ list: "needs", need }}>
                <GroupGoesContext
                  value={tray && need.from === "approval" ? (send) => groupGoes(need, send) : null}
                >
                  {clampLetters && need.from === "approval" && !need.group ? (
                    <ClampedLetter need={need} fromOf={fromOf} />
                  ) : (
                    <OpenNeed need={need} fromOf={fromOf} />
                  )}
                </GroupGoesContext>
              </ReasonPlace>
            </CardCloses>
          </CardPile>
        </RovingCards>
      </div>
    </OpenLayer>
  );

  if (!grouped) {
    const rest = items.filter(aside);
    const shown = first === undefined ? rest : rest.slice(0, open ? first - 1 : first);
    const rows = items.filter((need) => need === open || shown.includes(need));
    const left = rest.slice(shown.length);
    const hidden = left.length;
    return (
      <DecideContext.Provider value={approvals.decide}>
        {(rows.length > 0 || (more && hidden > 0)) && (
          <HomeRows>
            {oneListWithOpenCard(rows, open, drawOf, opened)}
            {more && hidden > 0 && (
              <HomeMore
                words={`${hidden} more ${hidden === 1 ? "needs" : "need"} you`}
                onOpen={() => more(hidden)}
              />
            )}
          </HomeRows>
        )}
        {/* "Next" goes on to what Home has no room to list. */}
        {!more && left.map((need) => <HearsOf key={need.key} need={need} />)}
      </DecideContext.Provider>
    );
  }

  return (
    <DecideContext.Provider value={approvals.decide}>
      <div ref={tray?.stand} className="contents">
        <NeedGroups items={cells} open={open} flown={off.flown} tileOf={drawOf} opened={opened} />
      </div>
    </DecideContext.Provider>
  );
}

const OPEN_CARD_GAP = "not-first:mt-3 not-last:mb-3";
const NO_LINE_ON_NEXT_ROW = "[&+li>button>div]:border-t-0";

function oneListWithOpenCard(
  needs: readonly Need[],
  open: Need | undefined,
  rowOf: (need: Need) => ReactNode,
  opened: (need: Need) => ReactNode,
): ReactNode[] {
  return needs.map((need) =>
    need === open ? (
      <li key={`open:${need.key}`} className={cn(OPEN_CARD_GAP, NO_LINE_ON_NEXT_ROW)}>
        {opened(need)}
      </li>
    ) : (
      rowOf(need)
    ),
  );
}

const T1_LABELS: Record<NeedWhen, string> = {
  now: "Needs you now",
  today: "Ready for your yes",
  whenever: "Ready for your yes",
};

function NeedGroups({
  items,
  open,
  flown,
  tileOf,
  opened,
}: {
  items: readonly Need[];
  open: Need | undefined;
  flown: ReturnType<typeof useOffQueue>["flown"];
  tileOf: (need: Need) => ReactNode;
  opened: (need: Need) => ReactNode;
}) {
  const [t1] = useState(() => variant("needs"));
  const [unfolded, setUnfolded] = useState(false);
  const counts = needCounts(items);
  const folded =
    (t1 === "b" || t1 === "d") &&
    counts.now > 0 &&
    !unfolded &&
    open?.when !== "today" &&
    open?.when !== "whenever";
  const rest = counts.all - counts.now;
  const money =
    t1 === "d"
      ? inPlayWords(items.flatMap((need) => (need.kind === "yes" ? needWorths(need) : [])))
      : null;
  const more = `${rest} more ${rest === 1 ? "is" : "are"} ready for your yes`;
  return (
    <>
      {WHENS.map((when) => {
        const group = items.filter((need) => need.when === when);
        if (!group.length || (folded && when !== "now")) return null;
        const count = needCounts(group).all;
        return (
          <WalkGroup
            key={when}
            name={t1 === "c" ? T1_LABELS[when] : whenWords(when, group).label}
            {...(count > 0 ? { count } : {})}
            keys={<WhyHere when={when} group={group} taste={t1} />}
            className="walk-rows need-rows"
          >
            <ul className="contents">
              {group.map((need) => (
                <NeedCell key={need.key} need={need} open={need === open}>
                  {need === open ? (
                    opened(need)
                  ) : need.leaving ? (
                    <div className="need-open">{tileOf(need)}</div>
                  ) : (
                    (waitsOf(need, flown(need)) ?? tileOf(need))
                  )}
                </NeedCell>
              ))}
              {folded && rest > 0 && (
                <MoreTile words={more} money={money} onOpen={() => setUnfolded(true)} />
              )}
            </ul>
          </WalkGroup>
        );
      })}
    </>
  );
}

const waitsOf = (need: Need, heard: ReturnType<ReturnType<typeof useOffQueue>["flown"]>) =>
  heard && need.from === "approval" ? (
    <WaitsTile heard={heard} onUndo={() => bringBack(need.part.card.id)} />
  ) : null;

/** One thing's place on the tray, the same place whether it is open, shut or waiting to go. */
function NeedCell({ need, open, children }: { need: Need; open: boolean; children: ReactNode }) {
  // Read here, so a question's tile and its card are titled the same from the first.
  const asked = useAskedWords(need);
  return (
    <li
      className="need-cell"
      data-need-cell={need.key}
      data-walk-item={needLight(need)}
      data-walk-name={asked ?? needWords(need).title}
      data-open={open || need.leaving ? "" : undefined}
      data-leads={open ? "" : undefined}
      data-flicks={everyday(need) ? "" : undefined}
    >
      {children}
    </li>
  );
}

/** What puts a thing in the group, read out where its name already says it. */
function WhyHere({
  when,
  group,
  taste,
}: {
  when: NeedWhen;
  group: readonly Need[];
  taste: Variant;
}) {
  const { label, why } = whenWords(when, group);
  const said = taste === "c" ? label : why;
  const quiet = (taste === "a" || taste === "d") && when !== "whenever";
  return <span className={quiet ? "sr-only" : "text-meta text-ink-3"}>{said}</span>;
}

function frameOf(need: Need): string | null {
  if (need.from === "approval") return need.group ? null : need.part.card.id;
  const work = need.work;
  if (work.stuck) return work.task.id;
  return liveTasks(work).find((task) => waitsOnRep(task, work))?.id ?? null;
}
