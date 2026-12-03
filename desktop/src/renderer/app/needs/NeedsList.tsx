// What needs the user, drawn once for the Needs you page and for Home (ESO-101): one thing open at
// a time, as its own approved card (an approval card, Atlas's question or stuck card, or a chat's
// ask with the way back to its chat), and the rest a line each that opens it in its place. The
// page groups them by who's waiting (Now, Today, Whenever); Home shows the first few. The open one
// follows the light: "show me the next one", a notice, or a row clicked moves it.
import { useStore } from "@nanostores/react";
import { useQuery } from "@tanstack/react-query";
import {
  Fragment,
  type ReactNode,
  useEffect,
  useEffectEvent,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { NOTHING_SEEN, seenOf, useCardSeen } from "../../api/card-seen";
import { useEngine } from "../../api/engine-context";
import { kept } from "../../api/page-copy";
import { liveTasks, useExecutionCards, waitsOnRep, workOf } from "../../api/executions";
import {
  KIND_WORDS,
  type Need,
  type NeedKind,
  type NeedWhen,
  $openNeed,
  needCounts,
  needWords,
  needWorth,
  needWorths,
  WHEN_WORDS,
  WHENS,
} from "../../api/needs";
import { figure, inPlayWords } from "../../api/worth";
import { aboutWords, CardCloses, CardStatePill, RovingCards } from "../../components/card-frame";
import type { IconName } from "../../components/icon";
import { OpenLayer } from "../../components/open-layer";
import { SectionLabel } from "../../components/page";
import type { ApprovalCard } from "../../../contract/generated";
import { useApprovals } from "../../store/approvals";
import {
  $inView,
  $target,
  addActable,
  arrive,
  leave,
  type MovedBy,
  onRow,
  show,
  unlight,
} from "../../store/voice";
import { ApprovalCardView, DecideContext } from "../approvals/ApprovalCardView";
import { CardGroupView } from "../approvals/CardGroupView";
import { ICON } from "../approvals/card-view-parts";
import { takesVoice, useActableOf } from "../approvals/card-voice";
import { useCardState } from "../approvals/CardActionState";
import { useLostApp } from "../approvals/lost-app";
import { CategoryTag, type CategoryOf, WorkCategoryTag } from "../approvals/CategoryTag";
import { ReasonPlace } from "../cards/DismissReasons";
import { WorkAsks } from "../cards/WorkAsks";
import { HomeMore, HomeRow, HomeRows } from "../home/home-parts";
import { after, nextFrame } from "../../lib/timers";
import { focusFree, notePress, type PressNote } from "../shell/keep-place";
import { bringOpenedIntoView } from "../shell/open-in-view";
import { cn } from "../../lib/utils";
import { type Variant, variant } from "../../lib/variant";
import { isLong, KeepsPlace, listKey } from "../../components/long-list";
import { longerThanShown } from "./letter-lines";
import { NeedsLong } from "./NeedsLong";

/** How long focus waits for what an open or a close draws before it gives up (D-b1). */
const FOCUS_WAIT_MS = 1000;

/** Where focus goes after an open (the card) or a close (its row), from when (D-b1). */
type FocusWanted = {
  key: string;
  to: "card" | "row";
  /** Where the closing card's top was, so the row takes its place under the user. */
  wasAt: number | null;
  kept?: boolean;
  placed?: boolean;
  press: PressNote; // what held focus at the press that opened or closed it
} | null;

/** The card or row `want` names, as the page now draws it. */
function focusTarget(want: NonNullable<FocusWanted>): HTMLElement | null {
  return want.to === "card"
    ? (document
        .querySelector<HTMLElement>(`[data-need="${CSS.escape(want.key)}"]`)
        ?.querySelector<HTMLElement>("section") ?? null)
    : document.querySelector<HTMLElement>(`[data-need-row="${CSS.escape(want.key)}"]`);
}

/** Focus is still where the open or close began: the row that opened, or in the card that closed. */
function stillOn(want: NonNullable<FocusWanted>): boolean {
  const active = document.activeElement;
  const key = CSS.escape(want.key);
  return want.to === "card"
    ? !!active?.closest(`[data-need-row="${key}"]`)
    : !!active?.closest(`[data-need="${key}"]`);
}

/** Focus is on nothing: the window's body, or the page itself after what held it was removed. */
function focusLost(): boolean {
  const active = document.activeElement;
  return !active || active === document.body || active.tagName === "MAIN" || !active.isConnected;
}

/** How long an open card takes to close back to its row (`--animate-close`). */
const CLOSE_MS = 150;

/** Each kind's mark on a row. */
export const KIND_ICON: Record<NeedKind, IconName> = {
  yes: "yes",
  answer: "help",
  unblock: "lock",
};

/** The thing open now, and why. The light wins whenever it is moved to a card from elsewhere ("show
 * me the next one", a row, Open in Needs you, a notice): the approval card it lands on opens. Else
 * what the user or a notice picked, else the first: the page's arrival state. The light the window
 * sets by itself (the newest draft) never chooses. */
function useOpen(items: readonly Need[], picked: string | null, movedAtPick: UserMove) {
  const moved = useUserMove();
  const movedTo = moved ? ownCard(items, moved) : undefined;
  const pickedNeed = items.find((need) => need.key === picked);
  if (movedTo && moved !== movedAtPick) return { need: movedTo, resting: false };
  return { need: pickedNeed ?? items[0], resting: true };
}

/** The need of this list a move of the light landed on, if it landed on one of its cards. */
const ownCard = (items: readonly Need[], move: NonNullable<UserMove>) =>
  items.find(
    (need) =>
      need.from === "approval" &&
      (need.group ?? [need.part]).some((part) => part.card.id === move.card),
  );

/** A move of the light the user made (`show`), as the list reads it. */
type UserMove = { card: string; by: MovedBy } | null;
const usersOwn = (move: UserMove): UserMove => (move?.by === "window" ? null : move);

/** The light's last move by the user: a move the window made by itself (the light falling to the
 * next card as the lit one left, lit-in-view.ts) is passed over, so it never chooses what a list
 * opens, nor opens a shut one (R40). Null once the pointer or focus moved the light. */
function useUserMove(): UserMove {
  const moved = useStore($inView);
  const [held, setHeld] = useState<UserMove>(() => usersOwn(moved));
  if (moved?.by !== "window" && moved !== held) setHeld(moved);
  return moved?.by === "window" ? held : moved;
}

export function NeedsList({
  items,
  grouped = false,
  first,
  more,
  picked: pickedFromOutside = null,
  clampLetters = false,
  startShut = false,
  onShut,
}: {
  items: readonly Need[];
  /** Under Now, Today and Whenever (the page); else one list (Home). */
  grouped?: boolean;
  /** How many to draw, the open one among them (Home); all when unset. */
  first?: number;
  /** Where the rest are, when only the first few show. */
  more?: (rest: number) => void;
  /** A key a notice opened (`card:<id>`, `work:<id>`). */
  picked?: string | null;
  /** An open letter shows its first lines (Home), so its yes stays on the first screen. */
  clampLetters?: boolean;
  /** Nothing is drawn open until a row is opened (Home on a short window, N4). */
  startShut?: boolean;
  /** Told, while nothing is open, how to open the first row (null once something is open), so a
   * page can offer it by voice. */
  onShut?: (openFirst: (() => void) | null) => void;
}) {
  // The user's own pick holds until a notice opens something else.
  const [mine, setMine] = useState<{
    key: string;
    under: string | null;
    moved: UserMove;
  } | null>(null);
  // The light's last move as the list first showed: one from an earlier visit opens nothing. A
  // close that puts the page back in its arrival state takes the move it closed on as its own, so
  // that move no longer opens the card it named (Rule A.5).
  const [movedAtStart] = useState(() => usersOwn($inView.get()));
  const [atRest, setAtRest] = useState<UserMove>(movedAtStart);
  const ours = mine && mine.under === pickedFromOutside ? mine : null;
  const picked = ours ? ours.key : pickedFromOutside;
  const { need: opening, resting } = useOpen(items, picked, ours ? ours.moved : atRest);
  // Escape closed the open card back to its row (REDESIGN-R5 3.3), or a short Home starts shut
  // (N4): nothing is drawn open, every need is a row, until a row is opened, the light is moved to
  // one of this list's own cards ("Show me the next one") or a notice picks one. A move of the light
  // to anything outside the list (a Today row on Home taking it) leaves it shut (W1).
  const moved = useUserMove();
  // The user's last move as this list last drew it, for a pick or a close made after: a show()
  // just made is read from the store, which the list has not drawn yet.
  const movedNow = useRef(moved);
  useEffect(() => {
    movedNow.current = moved;
  });
  const latestMove = () => {
    const now = $inView.get();
    return now?.by === "window" ? movedNow.current : now;
  };
  const [shut, setShut] = useState<{ moved: UserMove; picked: string | null } | null>(() =>
    startShut ? { moved: movedAtStart, picked: pickedFromOutside } : null,
  );
  const reopened = !!shut && moved !== shut.moved && !!moved && !!ownCard(items, moved);
  const shutNow = !!shut && shut.picked === pickedFromOutside && !reopened;
  // A row opened in place outside this list holds the light (Home's Finding or Result): nothing of
  // this list is drawn open while it does, so the page never shows a second, unlit card (Rule A.3).
  const elsewhere = onRow(useStore($target));
  const open = shutNow || elsewhere ? undefined : opening;
  const openAt = useRef<HTMLDivElement>(null);
  useCardSeen(openAt, open ? seenOf(open) : NOTHING_SEEN);
  // The card closing: it fades out (150 ms) before it becomes its row.
  const [closing, setClosing] = useState<string | null>(null);
  // Where focus goes once React has drawn what an open or a close set (D-b1): into the card that
  // opened, back on the row that closed. Taken from React's commit, and then from each frame for a
  // second while focus is on nothing, never from one frame alone: a frame that came before React
  // drew the row found nothing to focus and nothing tried again, and the card that held focus was
  // then removed (focus on nothing, 2 tries in 10 at 840x560); a card drawn again after it opened
  // (a card group) dropped the focus put on its first drawing.
  const focusNext = useRef<FocusWanted>(null);
  const placeFocus = (want: FocusWanted) => {
    if (!want || focusNext.current !== want) return;
    const here = focusTarget(want);
    if (!here || here.contains(document.activeElement)) return;
    // Drawn first, by the rule for a wait its press began (Rule B.3: from the rail too, if pressed);
    // after that only when focus was dropped (drawn again) or never left where it began.
    if (!want.placed && !focusFree(here.closest("main"), want.press)) {
      focusNext.current = null;
      return;
    }
    if (want.placed && !focusLost() && !stillOn(want)) return;
    want.placed = true;
    here.focus({ preventScroll: true });
    const pane = here.closest("main");
    if (want.to === "row" && pane && want.wasAt !== null && !want.kept) {
      pane.scrollTop += here.getBoundingClientRect().top - want.wasAt;
      want.kept = true;
    }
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
  useLayoutEffect(() => placeFocus(focusNext.current));
  // While shut, this list's cards take no light and no word; a card elsewhere still does (R43).
  const shutIds = shutNow
    ? items.flatMap((need) =>
        need.from === "approval" ? (need.group ?? [need.part]).map((part) => part.card.id) : [],
      )
    : [];
  const shutKey = shutIds.join(" ");
  useEffect(() => unlight(shutKey ? shutKey.split(" ") : []), [shutKey]);
  // N6: on Needs you and on Home (R41), the card drawn open at rest is lit, though the user has not
  // picked it (only safe words act on it, app/shell/heard.ts): as the list first shows, and again
  // each time the page comes back to it (Rule A.5), then held, with no breath. A short Home starts
  // shut and lights nothing (N4); a card a notice or "show me the next one" chose is a pick.
  const restingKey = open && resting && !ours && !pickedFromOutside ? open.key : null;
  // Lit at rest only as the list first shows, after a close puts the page back at rest, and when a
  // row outside the list gives the light back; never because the list changed under it (a card
  // decided: the light falls to the next by itself, lit-in-view.ts).
  const wantsLight = useRef(true);
  const wasElsewhere = useRef(elsewhere);
  const lighted = useRef(false);
  // Read fresh when the page comes to rest, not a reason to run again (React's compiler compiles
  // an effect event; a disabled deps rule it would skip).
  const lightAtRest = useEffectEvent(() => {
    if (wasElsewhere.current && !elsewhere) wantsLight.current = true;
    wasElsewhere.current = elsewhere;
    if (!restingKey || !wantsLight.current) return;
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
  // Once each time the page comes to rest.
  useEffect(() => lightAtRest(), [restingKey, elsewhere]);
  useEffect(() => leave, []);
  // What is open, for "Show me the next one" to move on from (NeedsLine).
  const openCardId = open?.from === "approval" ? open.part.card.id : null;
  useEffect(() => {
    $openNeed.set(openCardId);
    return () => $openNeed.set(null);
  }, [openCardId]);
  const approvals = useApprovals();
  const fromOf = workOf(useExecutionCards().data?.cards ?? []);
  const openThis = (need: Need) => {
    const card = need.from === "approval" ? need.part.card.id : null;
    setShut(null);
    setClosing(null);
    // Opened, it takes the light as a picked card does, Atlas's own work too (its frame's id), so
    // a row opened in place elsewhere (a Finding, R46) gives the light up (R75). A card no spoken
    // verb lands on (a held draft whose yes failed) is lit as the arrival's card is, so it opens as
    // the ordinary lit card and never as an unlit one (W4).
    const frame = card ?? frameOf(need);
    if (frame) show(frame);
    if (frame && need.from === "approval" && !need.group && !takesVoice(need.part.card))
      arrive(frame, false);
    setMine({ key: need.key, under: pickedFromOutside, moved: latestMove() });
    // The line becomes its card: focus follows it there once it is drawn, so the keyboard never
    // drops to the page; a card that opened past the pane's edge (a row low on a short window)
    // comes into view.
    const find = () => document.querySelector<HTMLElement>(`[data-need="${CSS.escape(need.key)}"]`);
    watchFocus({ key: need.key, to: "card", wasAt: null });
    // R96: brought into view after its last layout (its say line has decided whether it wraps),
    // with 12 px clear under its keys.
    bringOpenedIntoView(find);
  };
  const aside = (need: Need) => need !== open;
  // A card the user just dismissed asks why in its place, as a row or open (ReasonPlace).
  const rowOf = (need: Need) => (
    <ReasonPlace key={need.key} place={{ list: "needs", need }}>
      <NeedRow need={need} fromOf={fromOf} plain={!grouped} onOpen={() => openThis(need)} />
    </ReasonPlace>
  );
  // While nothing is open, the page may offer the first row by voice ("Show me" on Home).
  const firstShut = shutNow && !grouped ? items[0] : undefined;
  const offerFirst = useEffectEvent(() => {
    if (!onShut) return;
    onShut(firstShut ? () => openThis(firstShut) : null);
  });
  // Follows the first shut row only.
  const firstShutKey = firstShut?.key;
  useEffect(() => offerFirst(), [onShut, firstShutKey]);
  // Closed: the card is a row again, and the keyboard's place is on that row. The page goes back
  // to its arrival state (Rule A.5): on Needs you and a tall Home, the card it arrived on opens and
  // lights again, unless that card is the one the user closed, which stays a row until they leave;
  // a short Home is rows (N4). The row they closed stays where it was under them.
  const closedBy = useRef<PressNote | null>(null); // noted at the close's press, before it plays
  const closed = (need: Need) => {
    setClosing(null);
    leave();
    const restsOn = items.find((one) => one.key === pickedFromOutside) ?? items[0];
    const card = document.querySelector<HTMLElement>(`[data-need="${CSS.escape(need.key)}"]`);
    const wasAt = card?.getBoundingClientRect().top ?? null;
    // Back on its row once React has drawn it there, the row kept where the card was.
    watchFocus({ key: need.key, to: "row", wasAt }, closedBy.current ?? notePress());
    closedBy.current = null;
    if (startShut || need.key === restsOn?.key)
      setShut({ moved: latestMove(), picked: pickedFromOutside });
    else {
      setShut(null);
      setMine(null);
      setAtRest(latestMove());
      wantsLight.current = true;
      const lit = $target.get();
      if (need.from === "approval" && lit === need.part.card.id) $target.set(null);
    }
  };
  // Escape closes it wherever focus is (Rule B, `OpenLayer`); a field in it gives up focus first.
  const close = (need: Need) => () => {
    closedBy.current = notePress();
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) closed(need);
    else setClosing(need.key);
  };
  // The close plays out (`animate-close`, 150 ms), then the card is its row.
  const closeLater = useEffectEvent((key: string) => {
    const going = items.find((need) => need.key === key);
    if (!going) return;
    return after(CLOSE_MS, () => closed(going));
  });
  // Once per close.
  useEffect(() => (closing ? closeLater(closing) : undefined), [closing]);
  const opened = (need: Need) => (
    <OpenLayer key={need.key} onClose={close(need)}>
      <div
        ref={openAt}
        data-need={need.key}
        {...listKey(need.key)}
        // Lit, the card takes 20 px clear above and below (the list's 12 px gap and 8 more), so the
        // dot light reads as a whole halo, never cropped by the rows beside it (R26).
        className={cn(
          "flex flex-col gap-3 motion-reduce:animate-none has-[.dotlight]:my-2",
          closing === need.key ? "animate-close" : "animate-open",
        )}
      >
        <RovingCards value>
          {/* Its own Close card key closes it as Escape does. */}
          <CardCloses value={close(need)}>
            <ReasonPlace place={{ list: "needs", need }}>
              {clampLetters && need.from === "approval" && !need.group ? (
                <ClampedLetter need={need} fromOf={fromOf} />
              ) : (
                <OpenNeed need={need} fromOf={fromOf} />
              )}
            </ReasonPlace>
          </CardCloses>
        </RovingCards>
      </div>
    </OpenLayer>
  );

  if (!grouped) {
    const rest = items.filter(aside);
    const shown = first === undefined ? rest : rest.slice(0, open ? first - 1 : first);
    // The open one keeps its place among the rows: the rows before it, it, the rows after.
    const at = open ? items.indexOf(open) : -1;
    const before = shown.filter((need) => items.indexOf(need) < at);
    const below = shown.filter((need) => items.indexOf(need) > at);
    return (
      <DecideContext.Provider value={approvals.decide}>
        {before.length > 0 && <HomeRows>{before.map(rowOf)}</HomeRows>}
        {open && opened(open)}
        {(below.length > 0 || (more && shown.length < rest.length)) && (
          <HomeRows>
            {below.map(rowOf)}
            {more && shown.length < rest.length && (
              <HomeMore
                words={`${rest.length - shown.length} more ${rest.length - shown.length === 1 ? "needs" : "need"} you`}
                onOpen={() => more(rest.length - shown.length)}
              />
            )}
          </HomeRows>
        )}
      </DecideContext.Provider>
    );
  }

  // A notice, a link or "show me the next one" can open one far down a long list: it is scrolled
  // to there. The user's own pick is a line they see, and the first is at the top.
  const inView = open && open.key !== ours?.key && open !== items[0] ? open.key : null;
  return (
    <DecideContext.Provider value={approvals.decide}>
      <KeepsPlace long={isLong(items.length)}>
        {isLong(items.length) ? (
          <NeedsLong items={items} open={open} rowOf={rowOf} opened={opened} inView={inView} />
        ) : (
          <NeedGroups items={items} open={open} rowOf={rowOf} opened={opened} />
        )}
      </KeepsPlace>
    </DecideContext.Provider>
  );
}

/** Taste set T1 (REDESIGN-R5 16; a build that is not packaged only): "b" draws only what stops
 * Atlas and folds the rest to one row; "c" names the groups by whose turn it is. */
const T1_LABELS: Record<NeedWhen, string> = {
  now: "Stopping Atlas",
  today: "Ready for your yes",
  whenever: "Ready for your yes",
};

function NeedGroups({
  items,
  open,
  rowOf,
  opened,
}: {
  items: readonly Need[];
  open: Need | undefined;
  rowOf: (need: Need) => ReactNode;
  opened: (need: Need) => ReactNode;
}) {
  const [t1] = useState(() => variant("needs"));
  const [unfolded, setUnfolded] = useState(false);
  const counts = needCounts(items);
  const stopped = counts.stops > 0;
  // T1 "b" and "d" fold what waits on a yes to one row while something stops Atlas; "d" also
  // carries the money those yeses put in play, at the row's right end (R60).
  const folded =
    (t1 === "b" || t1 === "d") &&
    stopped &&
    !unfolded &&
    open?.when !== "today" &&
    open?.when !== "whenever";
  const rest = counts.all - counts.stops;
  const money =
    t1 === "d"
      ? inPlayWords(items.flatMap((need) => (need.kind === "yes" ? needWorths(need) : [])))
      : null;
  return (
    <>
      {WHENS.map((when) => {
        const group = items.filter((need) => need.when === when);
        if (!group.length) return null;
        if (folded && when !== "now") return null;
        // Rows before and after the open one keep their places in the group's order.
        const at = open ? group.indexOf(open) : -1;
        const order: (Need | Need[])[] =
          at < 0 || !open ? [group] : [group.slice(0, at), open, group.slice(at + 1)];
        return (
          <section key={when} aria-label={WHEN_WORDS[when].label} className="flex flex-col gap-3">
            <GroupHead when={when} count={needCounts(group).all} taste={t1 === "d" ? "a" : t1} />
            {order.map((piece, i) =>
              Array.isArray(piece) ? (
                piece.length ? (
                  <HomeRows key={i}>{piece.map(rowOf)}</HomeRows>
                ) : (
                  <Fragment key={i} />
                )
              ) : (
                opened(piece)
              ),
            )}
          </section>
        );
      })}
      {folded && rest > 0 && (
        <HomeRows>
          <HomeMore
            words={`${rest} more ${rest === 1 ? "is" : "are"} ready for your yes`}
            figure={money}
            onOpen={() => setUnfolded(true)}
          />
        </HomeRows>
      )}
    </>
  );
}

/** A group head pinned as its rows scroll under it. Its paper reaches 8 px above and below its
 * words, so a row passing under is hidden before it meets them, never sliced at the words' edge;
 * the negative margins keep the head where it sits at rest. */
const PINNED_HEAD = "sticky top-0 z-[2] -my-2 bg-paper-2 py-2";

function GroupHead({ when, count: all, taste }: { when: NeedWhen; count: number; taste: Variant }) {
  const words = WHEN_WORDS[when];
  // A group holding only a dismissed card's reasons row counts nothing: it prints no number.
  const count = all || undefined;
  if (taste === "c")
    return (
      <SectionLabel className={PINNED_HEAD} after={words.label} count={count}>
        {T1_LABELS[when]}
      </SectionLabel>
    );
  // Pinned as its rows scroll under it, so a long group never loses which group it is. In the
  // default set (a), Now says "Atlas is stopped" in ink behind the pause mark, the page's one
  // statement of it, and Today's "ready for your yes" is read, not drawn: the line above already
  // says it (R59).
  const plain = taste === "a";
  return (
    <SectionLabel
      className={PINNED_HEAD}
      after={plain && when === "today" ? undefined : words.why}
      said={plain && when === "today" ? words.why : undefined}
      tone={plain && when === "now" ? "stopped" : undefined}
      count={count}
    >
      {words.label}
    </SectionLabel>
  );
}

/** One thing that needs the user, a line: its kind, what it is, and at its end its card's tag
 * (Grow, Save or Answer) or, once its yes failed, its state; never a time (the user, 2026-11-06:
 * Now, Today and Whenever already say when). A card held by a lost connection's card is drawn as
 * its own row under it (R70). */
function NeedRow({
  need,
  onOpen,
  fromOf,
  plain = false,
}: {
  need: Need;
  onOpen: () => void;
  fromOf: FromOf;
  /** One line: its title alone, the rest in its description (Home, R10). */
  plain?: boolean;
}) {
  // An approval card on screen as a line is still "next" to a spoken "show me the next one", by
  // its open card's rule: a paused line registered alone draws the light off the paused card just
  // opened, which opens the line's card back (issue 08 of home-today-output).
  // A card group's line stands for no one card: a spoken yes is one exact card the user sees.
  const card = need.from === "approval" ? need.part.card : null;
  const voiced = need.from === "approval" && !need.group ? card : null;
  const actable = useActableOf(voiced);
  useEffect(
    () => (voiced && actable && takesVoice(voiced) ? addActable(voiced.id, actable) : undefined),
    [voiced, actable],
  );
  if (need.from === "approval" && need.heldBy) return <HeldRow need={need} onOpen={onOpen} />;
  return <NeedLine need={need} onOpen={onOpen} fromOf={fromOf} plain={plain} />;
}

function NeedLine({
  need,
  onOpen,
  fromOf,
  plain,
}: {
  need: Need;
  onOpen: () => void;
  fromOf: FromOf;
  plain: boolean;
}) {
  const card = need.from === "approval" ? need.part.card : null;
  const { title, line, detail } = needWords(need);
  const question = useChatQuestion(need);
  const w = needWorth(need);
  // Atlas is stopped on a Now item: its mark is the pause bars, shape not colour (REDESIGN-R5 4.3).
  const stopped = need.when === "now";
  const from = fromWords(need, fromOf);
  // A Now row that unblocks is one line (R70): the group already says the kind, the tag says the
  // yes didn't go, and an app its title names is not said twice. What is left, if anything, shows.
  const oneLine = stopped && need.kind === "unblock";
  const second = oneLine
    ? from && !String(question ?? title).includes(from)
      ? from
      : ""
    : [need.kind === "yes" ? null : KIND_WORDS[need.kind], line || from]
        .filter(Boolean)
        .join(" · ");
  return (
    <HomeRow
      icon={stopped ? "pause" : card ? ICON[card.kind] : KIND_ICON[need.kind]}
      title={question ?? title}
      // A yes's mark says what it is (an email, an invite); an answer or an unblock says so.
      line={detail ?? (plain ? undefined : second || undefined)}
      end={<NeedTag need={need} fromOf={fromOf} />}
      // What is printed is what it is called (R120, W13): its printed title word for word, then
      // its state; the engine's longer summary is said after, in its description.
      label={`${question ?? title}, ${KIND_WORDS[need.kind].toLowerCase()}`}
      // Said after the name: what the mark and the money show (never by sight alone).
      description={[
        stopped ? "Atlas is stopped on this" : null,
        detail,
        plain ? line || from || null : oneLine ? line || null : null,
        w ? `${w.book === "grow" ? "Grow" : "Save"} ${figure(w)}` : null,
        card && !(need.from === "approval" && need.group) && card.summary !== (question ?? title)
          ? card.summary
          : null,
      ]
        .filter(Boolean)
        .join(", ")}
      onOpen={onOpen}
      data={{ "data-need-row": need.key }}
      listKey={need.key}
      seen={seenOf(need)}
    />
  );
}

/** A failed card its lost connection's card holds (R70): the shared one-line row, one indent in
 * (its mark's cell at the blocker's title edge), its kind's own mark in ink-3 (never the pause
 * mark: it does not stop Atlas), its title, its `Didn't send` tag, no second line. Named
 * "Post in #deals, didn't send, held until Slack is reconnected". */
function HeldRow({
  need,
  onOpen,
}: {
  need: Extract<Need, { from: "approval" }>;
  onOpen: () => void;
}) {
  const card = need.part.card;
  const { title, detail } = needWords(need);
  const lost = useLostApp(card);
  const state = useCardState(card);
  const said = [
    title,
    state?.word.toLowerCase(),
    lost ? `held until ${lost.app.name} is reconnected` : null,
  ]
    .filter(Boolean)
    .join(", ");
  return (
    <HomeRow
      icon={ICON[card.kind]}
      title={title}
      end={<NeedTag need={need} fromOf={() => null} />}
      label={said}
      line={detail ?? undefined}
      description={[KIND_WORDS[need.kind], detail].filter(Boolean).join(", ")}
      onOpen={onOpen}
      data={{ "data-need-row": need.key, "data-held-by": need.heldBy ?? "" }}
      listKey={need.key}
      seen={seenOf(need)}
      className="pl-9 [&>button>span:first-child]:text-ink-3"
    />
  );
}

/** The id the open need's card frame carries (`data-card`), which the light is keyed by: an
 * approval card's own; for Atlas's own work its stuck card's or its asking task's; none for a card
 * group, which takes no voice and is not lit. */
function frameOf(need: Need): string | null {
  if (need.from === "approval") return need.group ? null : need.part.card.id;
  const work = need.work;
  if (work.stuck_reason && work.stuck_fix) return work.task.id;
  return liveTasks(work).find((task) => waitsOnRep(task, work))?.id ?? null;
}

/** The end of a row: its card's tag as the open card shows it, or its state once its yes failed. */
function NeedTag({ need, fromOf }: { need: Need; fromOf: FromOf }) {
  // A row ends in its money or nothing: the Answer tag is the open card's alone (N2).
  if (need.from === "work") return <WorkCategoryTag work={need.work} figureOnly />;
  const card = need.part.card;
  // A card group's row ends in the total its head shows (`groupWorth`), never its first card's.
  const money: CategoryOf = need.group
    ? { worth: needWorth(need), category: card.category }
    : {
        financial: card.financial,
        worth: needWorth(need),
        estimate: fromOf(card)?.estimate,
        category: card.category,
      };
  return <ApprovalTag card={card} money={money} />;
}

function ApprovalTag({ card, money }: { card: ApprovalCard; money: CategoryOf }) {
  const state = useCardState(card);
  if (state) return <CardStatePill state={state} />;
  return <CategoryTag figureOnly {...money} />;
}

/** Where a line's work came from: its routine, its app item, or Atlas's own work. */
function fromWords(need: Need, fromOf: FromOf): string {
  if (need.from === "work") return aboutWords(need.work) ?? "";
  if (need.from === "approval") {
    const work = fromOf(need.part.card);
    return work ? (aboutWords(work) ?? "") : "";
  }
  return "";
}

type FromOf = ReturnType<typeof workOf>;

/** The task a question line asks through: the work's task waiting on an answer. */
function askingTask(need: Need): string | null {
  if (need.kind !== "answer") return null;
  if (need.from === "work")
    return (
      liveTasks(need.work).find(
        (task) => waitsOnRep(task, need.work) && task.wait_reason === "answer",
      )?.id ?? null
    );
  return null;
}

/** The question a line asks, in Atlas's own words, read once it shows. */
function useChatQuestion(need: Need): string | null {
  const engine = useEngine();
  const id = askingTask(need);
  const read = useQuery({
    queryKey: ["task-questions", id],
    queryFn: () => engine.request("task.questions", { task_id: id ?? "" }),
    enabled: !!id,
    ...kept,
    staleTime: 30_000,
  });
  return id ? (read.data?.questions[0]?.question ?? null) : null;
}

/** The thing open: its own approved card, a card group's one card, or the work's asks. */
function OpenNeed({ need, fromOf }: { need: Need; fromOf: FromOf }) {
  if (need.from === "approval" && need.group) return <CardGroupView parts={need.group} lit />;
  if (need.from === "approval")
    return <ApprovalCardView part={need.part} from={fromOf(need.part.card)} />;
  return <WorkAsks work={need.work} />;
}

/** An approval card whose letter shows its first lines until the user asks for the whole. */
function ClampedLetter({
  need,
  fromOf,
}: {
  need: Extract<Need, { from: "approval" }>;
  fromOf: FromOf;
}) {
  const [whole, setWhole] = useState(false);
  const long = longerThanShown(need.part.card.email?.body ?? "");
  return (
    <>
      <div className={whole ? "" : "[&_.letter]:line-clamp-3"}>
        <OpenNeed need={need} fromOf={fromOf} />
      </div>
      {long && (
        <button
          type="button"
          onClick={() => setWhole(!whole)}
          className="self-start text-meta text-ink-3 underline decoration-hair underline-offset-[3px] hover:text-ink"
        >
          {whole ? "Show less" : "Show the whole email"}
        </button>
      )}
    </>
  );
}
