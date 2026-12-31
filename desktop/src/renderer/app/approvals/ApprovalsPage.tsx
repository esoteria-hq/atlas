// Needs you: everything that needs the user, wherever it was asked, grouped by who's waiting.
import { useStore } from "@nanostores/react";
import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useEffect, useRef, useState } from "react";
import type { ExecutionCard } from "../../../contract/generated";
import { useCardSeen } from "../../api/card-seen";
import { useConnectors } from "../../api/connectors";
import { useEngine } from "../../api/engine-context";
import { kept } from "../../api/page-copy";
import { needingCardsOf, resultWords, useExecutionCards } from "../../api/executions";
import { type Need, needCounts, useNeeds } from "../../api/needs";
import { useHandledToday } from "../../api/today-activity";
import { AtlasOut, useUnanswered } from "../../components/atlas-out";
import { Empty, Page, ReadFailed, Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { Walk } from "../../components/walk";
import { variant } from "../../lib/variant";
import { useModelOff } from "../../api/health";
import { useDayPhrase } from "../session";
import { useNavigator } from "../../store/nav";
import { useShownReach } from "../../store/reach";
import { show } from "../../store/voice";
import { $whyDismissed, leavingOpened } from "../../store/dismiss-reasons";
import { ReasonPlace } from "../cards/DismissReasons";
import { ResultCard } from "../cards/ResultCard";
import { WorkAsks } from "../cards/WorkAsks";
import { NeedsLine } from "../needs/NeedsLine";
import { NeedsList } from "../needs/NeedsList";
import { SayNext, SunSay } from "../needs/NeedsSays";
import { DoneTray } from "../needs/DoneTray";
import { useOffQueue } from "../needs/flown";
import { type NeedsTab, NeedsToolbar } from "../needs/NeedsToolbar";
import { focusFree } from "../shell/keep-place";
import { useScreenMeta } from "../shell/screen-meta";
import { ActionUpdates } from "./ActionUpdates";
import { SetAsideCards, useSetAside } from "./SetAsideCards";
import { OutOfDateNote, useOutOfDate } from "../../components/out-of-date";
import { after, every } from "../../lib/timers";
import { useRovingList } from "../../components/use-roving-list";

const DONE = "done";

export function ApprovalsPage() {
  useScreenMeta({ crumbs: [["Needs you"]] });
  const nav = useNavigator();
  const { id: selected, tab: asked, visit } = useStore(nav.$nav);
  // Home's "handled today" opens what it counts; any other tab named is a card to open.
  const openedCard = asked === DONE ? null : asked;
  useOpenedCard(openedCard, visit);
  const read = useExecutionCards();
  const works = read.data?.cards ?? [];
  const { items, shown, bothListsRead, failed, failingSince, retry, busy } = useNeeds();
  const modelOff = useModelOff();
  // When the cards have never been read, the page says so, and what
  // it still holds is drawn under it. Once they have been read, a failed refresh prints nothing
  // until no read has succeeded for 5 s, and then only that it may be out of date in the title row.
  const readFailed = failed;
  const failingLong = useStaleSince(failingSince);
  const offline = useShownReach() === "offline";
  // The cards set aside are read on their own timer; theirs failing on and on says it too.
  const setAside = useSetAside();
  const setAsideCount = setAside.data?.length ?? 0;
  const doneCount = useHandledToday();
  const connectors = useConnectors();
  const setAsideOutOfDate = useOutOfDate([setAside]);
  const stale = (failingLong || setAsideOutOfDate) && !offline;
  // Out of reach, what was kept of either list shows; with nothing kept, the page says so.
  const drawn = bothListsRead || ((readFailed || offline) && items.length > 0);
  const neverRead = useUnanswered([{ data: drawn || undefined }]);
  const [t1] = useState(() => variant("needs"));
  const [tab, setTab] = useState<NeedsTab>(asked === DONE ? DONE : "all");
  const off = useOffQueue();
  const listed = shown.filter((need) => !off.answered(need));
  const tabShown = listed.filter((need) => !off.flown(need));
  const picked = pickedBy(tabShown, selected, openedCard);
  const opened = works.find((work) => work.id === selected && !needingCardsOf(work).length);
  const unlisted = !!selected && read.isSuccess && !works.some((work) => work.id === selected);
  const leaving = leavingOpened(useStore($whyDismissed));
  const result = opened && opened.id !== leaving?.id ? opened : (leaving ?? opened);
  const {
    ref: walkRef,
    onKeyDown: walkKeys,
    onFocus: walkFocus,
  } = useRovingList<HTMLElement>({ fromRest: true, inPageOrder: true });
  const resultShown = result && resultWords(result) !== null ? result : null;
  const unlistedShown = unlisted && selected !== leaving?.id ? selected : null;
  // With no app connected and nothing done, there is no day to ask about yet.
  const connected =
    doneCount > 0 ||
    (connectors.data?.connectors.some((one) => one.status === "on" || one.status === "need") ??
      true);
  const nothing = bothListsRead && !readFailed && listed.length === 0;
  return (
    <Page
      title="Needs you"
      measure="walk"
      right={stale && <OutOfDateNote />}
      about={
        tab === "done" ? (
          doneCount > 0 && `${doneCount} handled today`
        ) : tab === "aside" ? (
          setAsideCount > 0 && `${setAsideCount} set aside`
        ) : t1 === "b" || !bothListsRead ? undefined : (
          <NeedsLine items={items} headOnly={t1 === "d" && needCounts(items).now > 0} />
        )
      }
    >
      {drawn && (
        <NeedsToolbar
          items={tabShown}
          all={needCounts(items).all}
          tab={tab}
          setAsideCount={setAsideCount}
          doneCount={doneCount}
          onTab={setTab}
        />
      )}
      {readFailed && <ReadFailed what="its cards" busy={busy} onRetry={retry} />}
      {!drawn && !readFailed && !neverRead && <Skeleton rows={4} />}
      {neverRead && <AtlasOut />}
      {tab === "done" ? (
        <DoneTray />
      ) : tab === "aside" ? (
        setAsideCount > 0 ? (
          <Walk key="aside" label="What is set aside">
            <SetAsideCards read={setAside} />
          </Walk>
        ) : (
          <SetAsideCards read={setAside} showEmpty />
        )
      ) : neverRead ? null : nothing && !resultShown && !unlistedShown ? (
        <>
          <section
            aria-label="What needs you"
            data-ui-anchor="cards"
            className="needs-empty flex min-h-0 flex-1 flex-col"
          >
            <Empty title="Nothing is stopping Atlas." inline={setAsideCount > 0}>
              {(doneCount > 0 || setAsideCount > 0) && (
                <p className="m-0 text-meta text-ink-3">
                  {[
                    doneCount > 0 ? `${doneCount} handled today` : null,
                    setAsideCount > 0 ? `${setAsideCount} set aside` : null,
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
              )}
              {/* It asks what only the model answers, so with the model off it gives way. */}
              {connected ? (
                !modelOff && <EmptySay />
              ) : (
                <Button variant="quiet" onClick={() => nav.go("connectors")}>
                  Connect an app
                </Button>
              )}
            </Empty>
            {setAsideCount > 0 && (
              <Walk key="rest" label="What is set aside">
                <SetAsideCards read={setAside} />
              </Walk>
            )}
          </section>
          <div className="w-full max-w-[520px] self-center empty:hidden">
            <ActionUpdates recentOnly />
          </div>
        </>
      ) : (
        <Walk key="all" label="What waits on you">
          <SayNext items={tabShown} />
          {resultShown && (
            <SeenWork key={resultShown.id} id={resultShown.id}>
              <ReasonPlace place={{ list: "opened", work: resultShown }}>
                <ResultCard work={resultShown} />
              </ReasonPlace>
            </SeenWork>
          )}
          {unlistedShown && (
            <SeenWork key={unlistedShown} id={unlistedShown}>
              <UnlistedWork id={unlistedShown} />
            </SeenWork>
          )}
          <section
            ref={walkRef}
            onKeyDown={walkKeys}
            onFocus={walkFocus}
            aria-label="What needs you"
            data-ui-anchor="cards"
            className="contents"
          >
            {drawn && <NeedsList items={shown} grouped picked={picked} />}
          </section>
          <SetAsideCards read={setAside} />
          <div className="w-[380px] flex-none pt-1.5 empty:hidden">
            <ActionUpdates recentOnly />
          </div>
        </Walk>
      )}
    </Page>
  );
}

function EmptySay() {
  return <SunSay {...useDayPhrase()} />;
}

/** How long the cards' refresh may fail, with no read succeeding, before the page says so. */
export const STALE_AFTER_MS = 5000;

function useStaleSince(since: number | null): boolean {
  const due = since === null ? null : since + STALE_AFTER_MS;
  const [reached, setReached] = useState<number | null>(null);
  useEffect(() => {
    if (due === null) return;
    return after(Math.max(0, due - Date.now()), () => setReached(due));
  }, [due]);
  return due !== null && reached === due;
}

function pickedBy(items: readonly Need[], work: string | null, card: string | null) {
  const keys = [card ? `card:${card}` : null, work ? `work:${work}` : null].filter(
    (key): key is string => key !== null,
  );
  return keys.find((key) => items.some((need) => need.key === key)) ?? null;
}

/** How long a card a notice opened is looked for, to take focus once drawn. */
export const OPENED_LOOK_MS = 10_000;

function useOpenedCard(card: string | null, visit: number) {
  useEffect(() => {
    if (!card) return;
    show(card);
    const look = every(100, () => {
      if (!focusFree(document.querySelector("main"))) return look();
      const found = [...document.querySelectorAll("[data-card], [data-need]")].find(
        (element) =>
          element.getAttribute("data-card") === card ||
          element.getAttribute("data-need") === `work:${card}`,
      );
      const sheet = found?.querySelector("section");
      if (!sheet) return;
      look();
      found?.scrollIntoView?.({ block: "nearest" });
      sheet.focus({ preventScroll: true });
    });
    const giveUp = after(OPENED_LOOK_MS, look);
    return () => {
      look();
      giveUp();
    };
  }, [card, visit]);
}

function SeenWork({ id, children }: { id: string; children: ReactNode }) {
  const at = useRef<HTMLDivElement>(null);
  useCardSeen(at, [{ card_id: id, card: "atlas" }]);
  return (
    <div ref={at} className="need-opened" data-walk-item="">
      <div className="need-open">{children}</div>
    </div>
  );
}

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
