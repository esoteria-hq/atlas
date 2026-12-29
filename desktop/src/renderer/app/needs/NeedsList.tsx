// What needs the user, drawn once for the Needs you page and for Home: one thing open at a time.
import { useStore } from "@nanostores/react";
import {
  type ReactNode,
  useEffect,
  useEffectEvent,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { NOTHING_SEEN, seenOf, useCardSeen } from "../../api/card-seen";
import {
  isUrgentAlert,
  liveTasks,
  needingCardsOf,
  useExecutionCards,
  waitsOnRep,
  workOf,
} from "../../api/executions";
import {
  kindWords,
  type Need,
  type NeedKind,
  type NeedWhen,
  $openNeed,
  $openNeedKey,
  needCounts,
  needWords,
  needWorth,
  needWorths,
  whenWords,
  WHENS,
} from "../../api/needs";
import { figure, inPlayWords } from "../../api/worth";
import { aboutWords, CardCloses, CardStatePill, RovingCards } from "../../components/card-frame";
import type { IconName } from "../../components/icon";
import { OpenLayer } from "../../components/open-layer";
import { SectionLabel } from "../../components/page";
import type { ApprovalCard } from "../../../contract/generated";
import { useApprovals } from "../../store/approvals";
import { useTeammateAttention } from "../../api/teammates";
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
import { ApprovalCardView } from "../approvals/ApprovalCardView";
import { DecideContext } from "../approvals/decide-context";
import { CardGroupView } from "../approvals/CardGroupView";
import { ICON } from "../approvals/card-view-parts";
import { takesVoice, useActableOf } from "../approvals/card-voice";
import { useCardState } from "../approvals/CardActionState";
import { useLostApp } from "../approvals/lost-app";
import { CategoryTag, type CategoryOf, WorkCategoryTag } from "../approvals/CategoryTag";
import { ReasonPlace } from "../cards/DismissReasons";
import { ResultCard } from "../cards/ResultCard";
import { WorkAsks } from "../cards/WorkAsks";
import { useAskedRow } from "./asked-row";
import { useRowCountdown } from "./row-countdown";
import { RowQuickActions, rowPreview } from "./RowQuickActions";
import { HomeMore, HomeRow, HomeRows } from "../home/home-parts";
import { after, nextFrame } from "../../lib/timers";
import { focusFree, notePress, type PressNote } from "../shell/keep-place";
import { bringOpenedIntoView } from "../shell/open-in-view";
import { cn } from "../../lib/utils";
import { type Variant, variant } from "../../lib/variant";
import { isLong, KeepsPlace, listKey } from "../../components/long-list";
import { longerThanShown } from "./letter-lines";
import { NeedsLong } from "./NeedsLong";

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

/** The mark a need wears wherever it is listed: its card's own, else its kind's. */
export const needIcon = (need: Need): IconName =>
  need.from === "approval" ? ICON[need.part.card.kind] : KIND_ICON[need.kind];

const KIND_ICON: Record<NeedKind, IconName> = {
  yes: "yes",
  answer: "help",
  unblock: "lock",
};

function useOpen(items: readonly Need[], picked: string | null, movedAtPick: UserMove) {
  const moved = useUserMove();
  const movedTo = moved ? ownCard(items, moved) : undefined;
  const pickedNeed = items.find((need) => need.key === picked);
  if (movedTo && moved !== movedAtPick) return { need: movedTo, resting: false };
  return { need: pickedNeed ?? items[0], resting: true };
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
  items,
  grouped = false,
  first,
  more,
  picked: pickedFromOutside = null,
  clampLetters = false,
  startShut = false,
  onShut,
  quickActions,
}: {
  items: readonly Need[];
  grouped?: boolean;
  first?: number;
  more?: (rest: number) => void;
  picked?: string | null;
  clampLetters?: boolean;
  startShut?: boolean;
  onShut?: (openFirst: (() => void) | null) => void;
  quickActions?: boolean;
}) {
  const [mine, setMine] = useState<{
    key: string;
    under: string | null;
    moved: UserMove;
  } | null>(null);
  const [movedAtStart] = useState(() => usersOwn($inView.get()));
  const [atRest, setAtRest] = useState<UserMove>(movedAtStart);
  const ours = mine && mine.under === pickedFromOutside ? mine : null;
  const picked = ours ? ours.key : pickedFromOutside;
  const { need: opening, resting } = useOpen(items, picked, ours ? ours.moved : atRest);
  const moved = useUserMove();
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
  const elsewhere = onRow(useStore($target));
  const open = shutNow || elsewhere ? undefined : opening;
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
  useLayoutEffect(() => placeFocus(focusNext.current));
  const shutIds = shutNow
    ? items.flatMap((need) =>
        need.from === "approval" ? (need.group ?? [need.part]).map((part) => part.card.id) : [],
      )
    : [];
  const shutKey = shutIds.join(" ");
  useEffect(() => unlight(shutKey ? shutKey.split(" ") : []), [shutKey]);
  const restingKey = open && resting && !ours && !pickedFromOutside ? open.key : null;
  const wantsLight = useRef(true);
  const wasElsewhere = useRef(elsewhere);
  const lighted = useRef(false);
  // An effect event, since React's compiler skips an effect whose deps rule is disabled.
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
  const openCardId = open?.from === "approval" ? open.part.card.id : null;
  const openNeedKey = open?.key ?? null;
  useEffect(() => {
    $openNeed.set(openCardId);
    $openNeedKey.set(openNeedKey);
    return () => {
      $openNeed.set(null);
      $openNeedKey.set(null);
    };
  }, [openCardId, openNeedKey]);
  const approvals = useApprovals();
  const fromOf = workOf(useExecutionCards().data?.cards ?? []);
  const openThis = (need: Need) => {
    const card = need.from === "approval" ? need.part.card.id : null;
    setShut(null);
    setClosing(null);
    const frame = card ?? frameOf(need);
    if (frame) show(frame);
    if (frame && need.from === "approval" && !need.group && !takesVoice(need.part.card))
      arrive(frame, false);
    setMine({ key: need.key, under: pickedFromOutside, moved: latestMove() });
    const find = () => document.querySelector<HTMLElement>(`[data-need="${CSS.escape(need.key)}"]`);
    watchFocus({ key: need.key, to: "card", wasAt: null });
    bringOpenedIntoView(find);
  };
  const aside = (need: Need) => need !== open;
  const rowOf = (need: Need) => (
    <ReasonPlace key={need.key} place={{ list: "needs", need }}>
      <NeedRow
        need={need}
        fromOf={fromOf}
        plain={quickActions !== undefined ? !quickActions : !grouped}
        onOpen={() => openThis(need)}
      />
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
    const wasAt = card?.getBoundingClientRect().top ?? null;
    const press = closedBy.current ?? notePress();
    closedBy.current = null;
    const stays = startShut || need.key === restsOn?.key;
    const movedTo = document.activeElement !== press.held ? rowWithFocus() : undefined;
    if (!movedTo) watchFocus({ key: need.key, to: "row", wasAt }, press);
    else
      watchFocus({
        key: movedTo,
        to: !stays && movedTo === restsOn?.key ? "card" : "row",
        wasAt: document.activeElement?.getBoundingClientRect().top ?? null,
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
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) closed(need);
    else setClosing(need.key);
  };
  const closeLater = useEffectEvent((key: string) => {
    const going = items.find((need) => need.key === key);
    if (!going) return;
    return after(CLOSE_MS, () => closed(going));
  });
  useEffect(() => (closing ? closeLater(closing) : undefined), [closing]);
  const opened = (need: Need) => (
    <OpenLayer key={need.key} onClose={close(need)}>
      <div
        ref={openAt}
        data-need={need.key}
        {...listKey(need.key)}
        className={cn(
          "flex flex-col gap-3 motion-reduce:animate-none",
          closing === need.key ? "animate-close" : "animate-open",
        )}
      >
        <RovingCards value>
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
    const drawn = items.filter((need) => need === open || shown.includes(need));
    const hidden = rest.length - shown.length;
    return (
      <DecideContext.Provider value={approvals.decide}>
        {(drawn.length > 0 || (more && hidden > 0)) && (
          <HomeRows>
            {oneListWithOpenCard(drawn, open, rowOf, opened)}
            {more && hidden > 0 && (
              <HomeMore
                words={`${hidden} more ${hidden === 1 ? "needs" : "need"} you`}
                onOpen={() => more(hidden)}
              />
            )}
          </HomeRows>
        )}
      </DecideContext.Provider>
    );
  }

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
  return (
    <>
      {WHENS.map((when) => {
        const group = items.filter((need) => need.when === when);
        if (!group.length) return null;
        if (folded && when !== "now") return null;
        return (
          <section
            key={when}
            aria-label={whenWords(when, group).label}
            className="flex flex-col gap-3"
          >
            <GroupHead when={when} group={group} taste={t1 === "d" ? "a" : t1} />
            <HomeRows>{oneListWithOpenCard(group, open, rowOf, opened)}</HomeRows>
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

const PINNED_HEAD = "sticky top-0 z-[2] -my-2 bg-paper-2 py-2";

function GroupHead({
  when,
  group,
  taste,
}: {
  when: NeedWhen;
  group: readonly Need[];
  taste: Variant;
}) {
  const words = whenWords(when, group);
  const count = needCounts(group).all || undefined;
  if (taste === "c")
    return (
      <SectionLabel
        className={PINNED_HEAD}
        after={words.label}
        {...(count !== undefined ? { count } : {})}
      >
        {words.allStop ? "Stopping Atlas" : T1_LABELS[when]}
      </SectionLabel>
    );
  const plain = taste === "a";
  return (
    <SectionLabel
      className={PINNED_HEAD}
      {...(plain && when === "today" ? { said: words.why } : { after: words.why })}
      {...(plain && when === "now" ? { tone: "stopped" as const } : {})}
      {...(count !== undefined ? { count } : {})}
    >
      {words.label}
    </SectionLabel>
  );
}

/** The need's own card, when it is one card and not a group. */
const voiced = (need: Need) => (need.from === "approval" && !need.group ? need.part.card : null);

function NeedRow({
  need,
  onOpen,
  fromOf,
  plain = false,
}: {
  need: Need;
  onOpen: () => void;
  fromOf: FromOf;
  plain?: boolean;
}) {
  const single = voiced(need);
  const actable = useActableOf(single);
  useEffect(
    () => (single && actable && takesVoice(single) ? addActable(single.id, actable) : undefined),
    [single, actable],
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
  const asked = useAskedRow(need);
  const { question, suggestion } = asked;
  const answering = asked.held.held ?? asked.held.said;
  const countdown = useRowCountdown(need, asked.held);
  const refused = need.from === "approval" && !need.group ? need.part.problem : null;
  const w = needWorth(need);
  const from = fromWords(need, fromOf);
  const oneLine = need.when === "now" && need.kind === "unblock";
  const second = refused
    ? refused
    : answering
      ? `Your answer: ${answering.words}`
      : suggestion
        ? `Suggested: ${suggestion.option} · ${suggestion.why}`
        : oneLine
          ? from && !String(question ?? title).includes(from)
            ? from
            : ""
          : [need.kind === "yes" ? null : kindWords(need), line || from]
              .filter(Boolean)
              .join(" · ");
  const preview = !plain && !detail && !second ? rowPreview(need) : undefined;
  return (
    <HomeRow
      icon={card ? ICON[card.kind] : workNeedIcon(need)}
      title={question ?? title}
      line={refused ?? detail ?? (plain && !answering ? undefined : second || preview || undefined)}
      end={<NeedTag need={need} fromOf={fromOf} />}
      after={countdown ?? undefined}
      afterRoom="pr-56"
      hoverActions={
        !plain && !answering && !countdown ? (
          <RowQuickActions need={need} asked={asked} />
        ) : undefined
      }
      label={`${question ?? title}, ${kindWords(need).toLowerCase()}`}
      description={[
        need.stops ? "Atlas is stopped on this" : null,
        refused || answering || suggestion ? second : null,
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
      description={[kindWords(need), detail].filter(Boolean).join(", ")}
      onOpen={onOpen}
      data={{ "data-need-row": need.key, "data-held-by": need.heldBy ?? "" }}
      listKey={need.key}
      seen={seenOf(need)}
      className="pl-9 [&>button>span:first-child]:text-ink-3"
    />
  );
}

function frameOf(need: Need): string | null {
  if (need.from === "approval") return need.group ? null : need.part.card.id;
  const work = need.work;
  if (work.stuck) return work.task.id;
  return liveTasks(work).find((task) => waitsOnRep(task, work))?.id ?? null;
}

function TeammatePill({ name }: { name: string }) {
  return (
    <span
      data-teammate-pill=""
      className="inline-flex items-center rounded-full border border-hair-2 bg-paper px-2 py-0.5 text-[11px] font-medium text-ink-3"
    >
      {name}
    </span>
  );
}

function NeedTag({ need, fromOf }: { need: Need; fromOf: FromOf }) {
  const attention = useTeammateAttention().data ?? [];
  if (need.from === "work") {
    const match = attention.find(
      (item) =>
        (item.kind === "stuck_routine" &&
          (item.routine_id === need.work.origin.id || item.task_id === need.work.task.id)) ||
        (item.kind === "question" && item.task_id === need.work.task.id) ||
        (item.kind === "login" &&
          (item.routine_id === need.work.origin.id || item.task_id === need.work.task.id)) ||
        (item.kind === "connect" && item.task_id === need.work.task.id),
    );
    const tag = <WorkCategoryTag work={need.work} figureOnly />;
    if (!match) return tag;
    return (
      <span className="inline-flex items-center gap-1.5">
        <TeammatePill name={match.teammate_name} />
        {tag}
      </span>
    );
  }
  const card = need.part.card;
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
  const tag = state ? <CardStatePill state={state} /> : <CategoryTag figureOnly {...money} />;
  if (!card.teammate) return tag;
  return (
    <span className="inline-flex items-center gap-1.5">
      <TeammatePill name={card.teammate.name} />
      {tag}
    </span>
  );
}

function fromWords(need: Need, fromOf: FromOf): string {
  if (need.from === "work") return aboutWords(need.work) ?? "";
  if (need.from === "approval") {
    const work = fromOf(need.part.card);
    return work ? (aboutWords(work) ?? "") : "";
  }
  return "";
}

type FromOf = ReturnType<typeof workOf>;

function workNeedIcon(need: Need): IconName {
  if (need.from !== "work") return KIND_ICON[need.kind];
  if (need.work.stuck?.fix === "try_again") return "reload";
  if (isUrgentAlert(need.work)) {
    const source = (aboutWords(need.work) ?? "").toLowerCase();
    if (source.includes("mail") || source.includes("gmail") || source.includes("outlook"))
      return "mail";
    return "doc";
  }
  return KIND_ICON[need.kind];
}

function OpenNeed({ need, fromOf }: { need: Need; fromOf: FromOf }) {
  if (need.from === "approval" && need.group) return <CardGroupView parts={need.group} lit />;
  if (need.from === "approval")
    return <ApprovalCardView part={need.part} from={fromOf(need.part.card)} />;
  if (!needingCardsOf(need.work).length && isUrgentAlert(need.work))
    return <ResultCard work={need.work} />;
  return <WorkAsks work={need.work} />;
}

function ClampedLetter({
  need,
  fromOf,
}: {
  need: Extract<Need, { from: "approval" }>;
  fromOf: FromOf;
}) {
  const [whole, setWhole] = useState(false);
  const long = longerThanShown(
    need.part.card.body.kind === "email.send" ? need.part.card.body.email.body : "",
  );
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
