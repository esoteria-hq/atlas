// Needs you (ESO-101 decision D1; was Approvals, .scratch/card-system/spec.md
// decision 10): everything that needs the user, wherever it was asked (a routine, Atlas's own work,
// a chat, a Compose press), grouped by who's waiting: Now (Atlas's work waits on them), Today,
// Whenever. One thing open at a time, as its own card; the rest a line each (app/needs). Only what
// waits on the user is here: what Atlas finished is on Home and What
// Atlas did, one footer line away (DoneToday). A result card only ever shows here when a notice or
// a routine's runs open that work (`approvals/{id}`). A notice opens one card
// (`approvals/{work}` with that card as its tab), opened, brought into view and focused.
import { useStore } from "@nanostores/react";
import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useEffect, useRef, useState } from "react";
import type { ExecutionCard } from "../../../contract/generated";
import { useCardSeen } from "../../api/card-seen";
import { useEngine } from "../../api/engine-context";
import { kept } from "../../api/page-copy";
import { needingCardsOf, resultWords, useExecutionCards } from "../../api/executions";
import { type Need, needCounts, useNeeds } from "../../api/needs";
import { Empty, Page, ReadFailed, Skeleton } from "../../components/page";
import { variant } from "../../lib/variant";
import { SayHint } from "../../components/say";
import { useModelOff } from "../../api/health";
import { useDayPhrase } from "../session";
import { useNavigator } from "../../store/nav";
import { useShownReach } from "../../store/reach";
import { show } from "../../store/voice";
import { $whyDismissed, leavingOpened } from "../../store/dismiss-reasons";
import { ReasonPlace } from "../cards/DismissReasons";
import { ResultCard } from "../cards/ResultCard";
import { WorkAsks } from "../cards/WorkAsks";
import { DoneToday } from "../needs/DoneToday";
import { NeedsLine } from "../needs/NeedsLine";
import { NeedsList } from "../needs/NeedsList";
import { focusFree } from "../shell/keep-place";
import { useScreenMeta } from "../shell/screen-meta";
import { ActionUpdates } from "./ActionUpdates";
import { SetAsideCards, useSetAside } from "./SetAsideCards";
import { useOutOfDate } from "../../components/out-of-date";
import { after, every } from "../../lib/timers";
import { useRovingList } from "../../components/use-roving-list";

export function ApprovalsPage() {
  useScreenMeta({ crumbs: [["Needs you"]] });
  const nav = useNavigator();
  const { id: selected, tab: openedCard, visit } = useStore(nav.$nav);
  useOpenedCard(openedCard, visit);
  const read = useExecutionCards();
  const works = read.data?.cards ?? [];
  const { items, shown, loaded, failed, failingSince } = useNeeds();
  const modelOff = useModelOff();
  // R144 (D-c3) as R147 restates it: the cards have never been read, so the page says so, and what
  // it still holds is drawn under it. Once they have been read, a failed refresh prints nothing
  // until no read has succeeded for 5 s, and then only `This may be out of date.` in the title row.
  const readFailed = failed;
  // R192: the loss is said once a page; while the top bar says Atlas can't be reached, it says it.
  const failingLong = useStaleSince(failingSince);
  const offline = useShownReach() === "offline";
  // The cards set aside are read on their own timer; theirs failing on and on says it too.
  const setAside = useSetAside();
  const setAsideOutOfDate = useOutOfDate([setAside]);
  const stale = (failingLong || setAsideOutOfDate) && !offline;
  const drawn = loaded || (readFailed && items.length > 0);
  const [t1] = useState(() => variant("needs"));
  const opened = works.find((work) => work.id === selected && !needingCardsOf(work).length);
  const unlisted = !!selected && read.isSuccess && !works.some((work) => work.id === selected);
  // The work the user just dismissed here keeps its place while it asks why, unless they opened
  // other work since.
  const leaving = leavingOpened(useStore($whyDismissed));
  const result = opened && opened.id !== leaving?.id ? opened : (leaving ?? opened);
  // Every row and the open card are one list the arrows walk; from rest ArrowDown enters it at the
  // lit card (REDESIGN-R5 3.3).
  const {
    ref: walkRef,
    onKeyDown: walkKeys,
    onFocus: walkFocus,
  } = useRovingList<HTMLElement>({ fromRest: true });
  return (
    // Taste set T1 "b" (a build that is not packaged only) prints no sentence: the stopped card
    // under the title says it.
    <Page
      title="Needs you"
      measure="read"
      right={
        stale ? (
          <p role="status" data-stale="" className="m-0 text-meta text-ink-3">
            This may be out of date.
          </p>
        ) : undefined
      }
      // Nothing is said and no row is drawn until both reads are in (R92): on a large profile the
      // approval list answers seconds after the work list, and a page drawn from one of them says
      // a count and hides a held card that are both untrue.
      line={
        t1 === "b" || !loaded ? undefined : (
          <NeedsLine items={items} headOnly={t1 === "d" && needCounts(items).stops > 0} />
        )
      }
    >
      {result && resultWords(result) !== null && (
        <SeenWork key={result.id} id={result.id}>
          <ReasonPlace place={{ list: "opened", work: result }}>
            <ResultCard work={result} />
          </ReasonPlace>
        </SeenWork>
      )}
      {/* A notice can open work that isn't listed yet. */}
      {unlisted && selected !== leaving?.id && (
        <SeenWork key={selected} id={selected}>
          <UnlistedWork id={selected} />
        </SeenWork>
      )}
      {readFailed && (
        <ReadFailed what="its cards" busy={read.isFetching} onRetry={() => void read.refetch()} />
      )}
      {/* Rows at their height, only while nothing has been read yet (R29). */}
      {!loaded && !readFailed && <Skeleton rows={4} />}
      {loaded && !readFailed && shown.length === 0 && (
        <Empty title="Nothing is stopping Atlas.">
          {/* It asks what only the model answers, so with the model off it gives way (R31). */}
          {!modelOff && <EmptySay />}
        </Empty>
      )}
      <section
        ref={walkRef}
        onKeyDown={walkKeys}
        onFocus={walkFocus}
        aria-label="What needs you"
        data-ui-anchor="cards"
        className="flex flex-col gap-8"
      >
        {drawn && (
          // The card just dismissed keeps its place while it asks why (`shown`).
          <NeedsList items={shown} grouped picked={pickedBy(shown, selected, openedCard)} />
        )}
      </section>
      <ActionUpdates recentOnly />
      <SetAsideCards read={setAside} />
      <DoneToday />
    </Page>
  );
}

/** The first starter Atlas wrote from the user's day, else "What did you do today?": its own
 * child, so the starter is reported shown only where it is drawn. */
function EmptySay() {
  const today = useDayPhrase();
  return <SayHint say={[today]} className="justify-center" />;
}

/** How long the cards' refresh may fail, with no read succeeding, before the page says so (R147). */
export const STALE_AFTER_MS = 5000;

/** Whether `since` (when the reads began failing) is `STALE_AFTER_MS` or more ago; a timer looks
 * again at that moment, so the line comes at 5 s without waiting for another render. */
function useStaleSince(since: number | null): boolean {
  const due = since === null ? null : since + STALE_AFTER_MS;
  const [reached, setReached] = useState<number | null>(null);
  useEffect(() => {
    if (due === null) return;
    return after(Math.max(0, due - Date.now()), () => setReached(due));
  }, [due]);
  return due !== null && reached === due;
}

/** What a notice opened, as the list's key: the card itself, else the work it belongs to. */
function pickedBy(items: readonly Need[], work: string | null, card: string | null) {
  const keys = [card ? `card:${card}` : null, work ? `work:${work}` : null].filter(
    (key): key is string => key !== null,
  );
  return keys.find((key) => items.some((need) => need.key === key)) ?? null;
}

/** The card a notice opened, by the id its frame carries (`data-card`): lit when it is an
 * approval card, brought into view and focused as soon as it shows, by the page's rule
 * (`focusFree`): once the user has put focus somewhere else meanwhile, it stops looking. */
function useOpenedCard(card: string | null, visit: number) {
  useEffect(() => {
    if (!card) return;
    show(card);
    const look = every(100, () => {
      if (!focusFree(document.querySelector("main"))) return look();
      const found = [...document.querySelectorAll("[data-card]")].find(
        (element) => element.getAttribute("data-card") === card,
      );
      const sheet = found?.querySelector("section");
      if (!sheet) return;
      look();
      found?.scrollIntoView?.({ block: "nearest" });
      sheet.focus({ preventScroll: true });
    });
    const giveUp = after(10_000, look);
    return () => {
      look();
      giveUp();
    };
  }, [card, visit]);
}

/** Work drawn as its own card outside the list, reported seen as the list's rows are (Seen). */
function SeenWork({ id, children }: { id: string; children: ReactNode }) {
  const at = useRef<HTMLDivElement>(null);
  useCardSeen(at, [{ card_id: id, card: "atlas" }]);
  return <div ref={at}>{children}</div>;
}

/** Work a notice opened before the card list has it: its cards, read on their own. */
function UnlistedWork({ id }: { id: string }) {
  const engine = useEngine();
  const read = useQuery({
    queryKey: ["execution", id],
    queryFn: () => engine.request("execution.get", { task_id: id }),
    ...kept,
    retry: false,
  });
  const work: ExecutionCard | undefined = read.data?.card;
  if (!work) return null;
  return needingCardsOf(work).length ? (
    <WorkAsks work={work} />
  ) : resultWords(work) !== null ? (
    <ReasonPlace place={{ list: "opened", work }}>
      <ResultCard work={work} />
    </ReasonPlace>
  ) : null;
}
