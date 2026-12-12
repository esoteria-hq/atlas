// Needs you: everything that needs the user, wherever it was asked, grouped by who's waiting.
import { useStore } from "@nanostores/react";
import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useEffect, useRef, useState } from "react";
import type { ExecutionCard } from "../../../contract/generated";
import { useCardSeen } from "../../api/card-seen";
import { useEngine } from "../../api/engine-context";
import { kept } from "../../api/page-copy";
import { needingCardsOf, resultWords, useExecutionCards } from "../../api/executions";
import { $openNeedKey, type Need, needCounts, useNeeds } from "../../api/needs";
import { useTodayActivity } from "../../api/today-activity";
import { Empty, Page, ReadFailed, Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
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
import { NeedsReadyBar } from "../needs/NeedsReadyBar";
import {
  DoneTodayList,
  filterNeeds,
  type NeedsTab,
  NeedsToolbar,
  QueueStepper,
} from "../needs/NeedsToolbar";
import { focusFree } from "../shell/keep-place";
import { useScreenMeta } from "../shell/screen-meta";
import { ActionUpdates } from "./ActionUpdates";
import { SetAsideCards, useSetAside } from "./SetAsideCards";
import { OutOfDateNote, useOutOfDate } from "../../components/out-of-date";
import { after, every } from "../../lib/timers";
import { useRovingList } from "../../components/use-roving-list";

export function ApprovalsPage() {
  useScreenMeta({ crumbs: [["Needs you"]] });
  const nav = useNavigator();
  const { id: selected, tab: openedCard, visit } = useStore(nav.$nav);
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
  const doneCount = useTodayActivity().acted.length;
  const setAsideOutOfDate = useOutOfDate([setAside]);
  const stale = (failingLong || setAsideOutOfDate) && !offline;
  const drawn = bothListsRead || (readFailed && items.length > 0);
  const [t1] = useState(() => variant("needs"));
  const [tab, setTab] = useState<NeedsTab>("all");
  const [steppedKey, setSteppedKey] = useState<string | null>(null);
  const openKey = useStore($openNeedKey);
  const queueTab = tab !== "aside" && tab !== "done";
  const tabShown = queueTab ? filterNeeds(shown, tab) : [];
  const activePicked =
    steppedKey && tabShown.some((need) => need.key === steppedKey)
      ? steppedKey
      : pickedBy(tabShown, selected, openedCard);
  const openIndex = tabShown.findIndex((need) => need.key === (openKey ?? activePicked));
  const activeNeed = (openIndex >= 0 ? tabShown[openIndex] : tabShown[0]) ?? undefined;
  const stepQueue = (delta: -1 | 1) => {
    if (tabShown.length < 2) return;
    const base = Math.max(openIndex, 0);
    const next = tabShown[(base + delta + tabShown.length) % tabShown.length];
    if (next) setSteppedKey(next.key);
  };
  const opened = works.find((work) => work.id === selected && !needingCardsOf(work).length);
  const unlisted = !!selected && read.isSuccess && !works.some((work) => work.id === selected);
  const leaving = leavingOpened(useStore($whyDismissed));
  const result = opened && opened.id !== leaving?.id ? opened : (leaving ?? opened);
  const {
    ref: walkRef,
    onKeyDown: walkKeys,
    onFocus: walkFocus,
  } = useRovingList<HTMLElement>({ fromRest: true });
  return (
    <Page
      title="Needs you"
      measure="wide"
      right={
        <div className="flex items-center gap-2">
          {stale && <OutOfDateNote />}
          {queueTab && drawn && (
            <QueueStepper index={openIndex} total={tabShown.length} onStep={stepQueue} />
          )}
          <Button size="sm" variant="quiet" onClick={() => nav.go("trail")}>
            What Atlas did
          </Button>
        </div>
      }
      line={
        t1 === "b" || !bothListsRead ? undefined : (
          <NeedsLine items={items} headOnly={t1 === "d" && needCounts(items).stops > 0} />
        )
      }
    >
      {drawn && (
        <NeedsToolbar
          items={items}
          tab={tab}
          setAsideCount={setAsideCount}
          doneCount={doneCount}
          onTab={(next) => {
            setTab(next);
            setSteppedKey(null);
          }}
        />
      )}
      {result && resultWords(result) !== null && (
        <SeenWork key={result.id} id={result.id}>
          <ReasonPlace place={{ list: "opened", work: result }}>
            <ResultCard work={result} />
          </ReasonPlace>
        </SeenWork>
      )}
      {unlisted && selected !== leaving?.id && (
        <SeenWork key={selected} id={selected}>
          <UnlistedWork id={selected} />
        </SeenWork>
      )}
      {readFailed && <ReadFailed what="its cards" busy={busy} onRetry={retry} />}
      {!bothListsRead && !readFailed && <Skeleton rows={4} />}
      {tab === "aside" ? (
        <SetAsideCards read={setAside} showEmpty />
      ) : tab === "done" ? (
        <DoneTodayList />
      ) : (
        <>
          {bothListsRead && !readFailed && tabShown.length === 0 && (
            <Empty
              title={tab === "all" ? "Nothing is stopping Atlas." : `Nothing in ${tabLabel(tab)}.`}
            >
              {tab === "all" && (doneCount > 0 || setAsideCount > 0) && (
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
              {tab === "all" && !modelOff && <EmptySay />}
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
              <NeedsList
                items={tabShown}
                grouped={tab === "all"}
                quickActions
                picked={activePicked}
              />
            )}
          </section>
          {tab === "all" && <ActionUpdates recentOnly />}
          {tab === "all" && <SetAsideCards read={setAside} />}
          {drawn && <NeedsReadyBar need={activeNeed} />}
        </>
      )}
      <DoneToday />
    </Page>
  );
}

function tabLabel(tab: NeedsTab): string {
  if (tab === "stopping") return "Stopping";
  if (tab === "questions") return "Questions";
  if (tab === "approvals") return "Approvals";
  if (tab === "aside") return "Set aside";
  if (tab === "done") return "Done";
  return "Needs you";
}

function EmptySay() {
  const today = useDayPhrase();
  return <SayHint say={[today]} className="justify-center" />;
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
      const found = [...document.querySelectorAll("[data-card]")].find(
        (element) => element.getAttribute("data-card") === card,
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
  return <div ref={at}>{children}</div>;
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
