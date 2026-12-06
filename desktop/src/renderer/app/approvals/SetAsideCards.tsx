// Needs you's Set aside list: the cards the user put off with Not now,
// approval cards and Atlas's own, newest first, each its heading, when it comes back and Bring it
// back now. Live 2026-10-20 a card set aside was nowhere until 8am, so a rep who changed their
// mind had no way to it. A refusal says why on its row, which stays. None set aside: nothing drawn.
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
import { setAsideWords } from "../../../shared/card-outcome";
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

const SET_ASIDE = ["set-aside-cards"];

interface Aside {
  /** An approval card's, or an Atlas card's (its work's id). */
  card: "approval" | "atlas";
  id: string;
  heading: string;
  until: number;
}

export function useSetAside() {
  const engine = useEngine();
  // Read again whenever the waiting cards change: a Not now takes one off them and onto here.
  const waiting = useStore(useApprovals().$approvals).parts.map((part) => part.card.id);
  const works = (useExecutionCards().data?.cards ?? []).map((work) => work.id);
  const queries = useQueryClient();
  return useQuery({
    queryKey: [...SET_ASIDE, waiting.join(","), works.join(",")],
    queryFn: async ({ queryKey }): Promise<Aside[]> => {
      const [approvals, works] = await Promise.all([
        engine.request("approval.list", { set_aside: true }),
        // Only each card's heading shows here, so the least of each discussion and follow-ups.
        engine.requestNewer(
          "execution.list",
          { set_aside: true, discussion: "newest", followups: "live" },
          { set_aside: true },
        ),
      ]);
      // The page copy keeps the newest list alone: the lists read for other cards go.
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
          until: work.set_aside_until ?? 0,
        })),
        ...approvals.cards.map((card) => ({
          card: "approval" as const,
          id: card.id,
          heading: card.heading || card.summary,
          until: card.set_aside_until ?? 0,
        })),
      ];
    },
    // Kept (ESO-484: the section drew 0.4 s after the page on every launch), and drawn from the
    // last list while the cards changing reads it again.
    ...kept,
    placeholderData: () => lastSetAside(queries),
    refetchInterval: 5000,
  });
}

/** The newest list of set-aside cards the window holds. */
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
export function SetAsideCards({ read }: { read: ReturnType<typeof useSetAside> }) {
  const cards = read.data ?? [];
  if (!cards.length) return null;
  return (
    <section aria-label="Set aside" className="flex flex-col gap-2">
      <h2 className="m-0 text-meta font-medium text-ink-2">Set aside</h2>
      <ul className="m-0 flex list-none flex-col rounded-sheet bg-paper-2 p-0 shadow-[inset_0_0_0_1px_var(--color-hair-2)] [&>li+li]:border-t [&>li+li]:border-hair-2">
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
