// Needs you's Set aside stretch: the cards the user put off with Not now,
// approval cards and Atlas's own, newest first, each its heading, when it comes back and Bring it
// back now, so a user who changes their mind has a way to it. A refusal says why on its tile,
// which stays. None set aside: nothing drawn.
import { answerOf } from "../../api";
import { useStore } from "@nanostores/react";
import {
  hashKey,
  type QueryClient,
  type QueryKey,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useState } from "react";
import { setAsideUntilOf, setAsideWords } from "../../../shared/card-outcome";
import type { EngineClient } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import { EXECUTIONS, useExecutionCards } from "../../api/executions";
import { kept } from "../../api/page-copy";
import { useRepZone } from "../../api/settings";
import { Plate } from "../../components/plate";
import { WalkGroup } from "../../components/walk";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { useNow } from "../../lib/use-now";
import { type Approvals, useApprovals } from "../../store/approvals";

const SET_ASIDE = ["set-aside-cards"];

interface Aside {
  card: "approval" | "atlas";
  id: string;
  heading: string;
  until: number;
}

export function useSetAside() {
  const engine = useEngine();
  const waitingIds = useStore(useApprovals().$approvals).parts.map((part) => part.card.id);
  const workIds = (useExecutionCards().data?.cards ?? []).map((work) => work.id);
  const queries = useQueryClient();
  return useQuery({
    queryKey: [...SET_ASIDE, waitingIds.join(","), workIds.join(",")],
    queryFn: async ({ queryKey }): Promise<Aside[]> => {
      const [approvals, works] = await Promise.all([
        engine.request("approval.list", { set_aside: true }),
        engine.requestNewer(
          "execution.list",
          { set_aside: true, discussion: "newest", followups: "live" },
          { set_aside: true },
        ),
      ]);
      const newest = hashKey(queryKey);
      queries.removeQueries({
        queryKey: SET_ASIDE,
        predicate: (query) => query.queryHash !== newest && query.getObserversCount() === 0,
      });
      return [
        ...works.cards.map((work) => ({
          card: "atlas" as const,
          id: work.id,
          heading: work.title,
          until: work.disposition.kind === "set_aside" ? work.disposition.until : 0,
        })),
        ...approvals.cards.map((card) => ({
          card: "approval" as const,
          id: card.id,
          heading: card.heading || card.summary,
          until: setAsideUntilOf(card) ?? 0,
        })),
      ];
    },
    ...kept,
    placeholderData: (_previous) => lastSetAside(queries),
    refetchInterval: 5000,
  });
}

function lastSetAside(queries: QueryClient): Aside[] | undefined {
  const at = (key: QueryKey) => queries.getQueryState(key)?.dataUpdatedAt ?? 0;
  const [newest] = queries
    .getQueriesData<Aside[]>({ queryKey: SET_ASIDE })
    .filter(([, data]) => data !== undefined)
    .sort(([a], [b]) => at(b) - at(a));
  return newest?.[1];
}

/** The list as `useSetAside` read it: the page reads it, so its title row says when the list may
 * be out of date. */
export function SetAsideCards({
  read,
  showEmpty = false,
}: {
  read: ReturnType<typeof useSetAside>;
  showEmpty?: boolean;
}) {
  const cards = read.data ?? [];
  if (!cards.length)
    return showEmpty ? (
      <section
        aria-label="Set aside"
        className="flex flex-1 flex-col items-center justify-center gap-1.5 text-center"
      >
        <Plate icon="clock" size="xl" className="mb-3" />
        <p className="m-0 text-body text-ink-2">Nothing set aside.</p>
        <p className="m-0 text-meta text-ink-3">What you put off comes back in the morning.</p>
      </section>
    ) : null;
  return (
    <WalkGroup name="Set aside" count={cards.length} className="walk-rows need-rows">
      <ul aria-label="Set aside" className="contents">
        {cards.map((card) => (
          <AsideTile key={`${card.card}:${card.id}`} card={card} />
        ))}
      </ul>
    </WalkGroup>
  );
}

const NOT_BROUGHT_BACK = "Atlas couldn't bring it back.";

async function bringBackNow(
  card: Aside,
  engine: EngineClient,
  approvals: Approvals,
  queries: QueryClient,
): Promise<void> {
  if (card.card === "approval")
    await engine.request("approval.decide", {
      approval_id: card.id,
      decision: "back_now",
      by: "pressed",
    });
  else {
    const { accepted } = await engine
      .once("execution.attention", {
        task_id: card.id,
        action: "back_now",
      })
      .then(answerOf);
    if (!accepted) throw new Error(NOT_BROUGHT_BACK);
  }
  approvals.refresh();
  await Promise.all([
    queries.invalidateQueries({ queryKey: SET_ASIDE }),
    queries.invalidateQueries({ queryKey: EXECUTIONS }),
  ]);
}

function AsideTile({ card }: { card: Aside }) {
  const engine = useEngine();
  const queries = useQueryClient();
  const approvals = useApprovals();
  const zone = useRepZone();
  const now = useNow(60_000);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  async function bringBack() {
    setBusy(true);
    setProblem(null);
    const brought = await attempt(bringBackNow(card, engine, approvals, queries));
    if (!brought.ok)
      setProblem(brought.error instanceof Error ? brought.error.message : NOT_BROUGHT_BACK);
    setBusy(false);
  }
  return (
    <li aria-label={card.heading} data-walk-item="" className="need-cell">
      <div className="need-tile need-aside">
        <Plate icon={card.card === "approval" ? "check" : "doc"} size="m" light={null} />
        <span className="need-title">{card.heading}</span>
        {problem ? (
          <p role="alert" className="m-0 mt-1.5 text-meta font-medium text-ink">
            {problem}
          </p>
        ) : (
          <span className="need-line">
            <span className="truncate">
              {setAsideWords(card.until, now, zone).replace(/^Set aside\. /, "")}
            </span>
          </span>
        )}
        <Button
          size="sm"
          variant="quiet"
          className="mt-3 self-start"
          disabled={busy}
          onClick={() => void bringBack()}
        >
          Bring it back now
        </Button>
      </div>
    </li>
  );
}
