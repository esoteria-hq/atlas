// Needs you's Set aside list: the cards the user put off with Not now,
// approval cards and Atlas's own, newest first, each its heading, when it comes back and Bring it
// back now, so a user who changes their mind has a way to it. A refusal says why on its row,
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
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { useNow } from "../../lib/use-now";
import { type Approvals, useApprovals } from "../../store/approvals";
import { useReachNow } from "../../store/reach";

const SET_ASIDE = ["set-aside-cards"];

interface Aside {
  card: "approval" | "atlas";
  id: string;
  heading: string;
  until: number;
}

export function useSetAside() {
  const engine = useEngine();
  const open = useReachNow() === "open";
  const waitingIds = useStore(useApprovals().$approvals).parts.map((part) => part.card.id);
  const workIds = (useExecutionCards().data?.cards ?? []).map((work) => work.id);
  const queries = useQueryClient();
  return useQuery({
    queryKey: [...SET_ASIDE, waitingIds.join(","), workIds.join(",")],
    enabled: open,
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
  if (!cards.length) {
    if (!showEmpty) return null;
    return (
      <section
        aria-label="Set aside"
        className="flex flex-col items-center gap-1.5 py-10 text-center"
      >
        <p className="m-0 text-body font-medium text-ink">Nothing set aside.</p>
        <p className="m-0 text-meta text-ink-3">
          Items you snooze with Not now wait here until morning.
        </p>
      </section>
    );
  }
  return (
    <section aria-label="Set aside" className="flex flex-col gap-2">
      <h2 className="m-0 text-meta font-medium text-ink-2">Set aside</h2>
      <ul className="m-0 flex list-none flex-col p-0 [&>li+li]:border-t [&>li+li]:border-hair-2">
        {cards.map((card) => (
          <AsideRow key={`${card.card}:${card.id}`} card={card} />
        ))}
      </ul>
    </section>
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

function AsideRow({ card }: { card: Aside }) {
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
    <li aria-label={card.heading} className="flex flex-col gap-1 px-4 py-3">
      <div className="flex min-w-0 items-center gap-3">
        <Icon
          name={card.card === "approval" ? "check" : "doc"}
          size="s"
          className="flex-none text-ink-3"
        />
        <span className="min-w-0 flex-1 truncate text-ink">{card.heading}</span>
        <span className="flex-none text-meta text-ink-3">
          {setAsideWords(card.until, now, zone).replace(/^Set aside\. /, "")}
        </span>
        <Button size="sm" variant="quiet" disabled={busy} onClick={() => void bringBack()}>
          Bring it back now
        </Button>
      </div>
      {problem && (
        <p role="alert" className="m-0 text-meta font-medium text-ink">
          {problem}
        </p>
      )}
    </li>
  );
}
