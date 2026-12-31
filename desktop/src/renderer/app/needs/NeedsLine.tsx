// The line under Needs you's title: how many things are blocked, how many are urgent news and how
// many wait for a yes.
import { useStore } from "@nanostores/react";
import { useEffect, useState } from "react";
import { isNews, type Need, needCounts, needWorths, waitingWords } from "../../api/needs";
import { inPlayWords } from "../../api/worth";
import { $stopping } from "../../store/stopping";
import { firstUnblock } from "../../store/taught";
import { after } from "../../lib/timers";

export { waitingWords } from "../../api/needs";

const WORKING_MS = 2_000;
const FIRST_WORKING_MS = 4_000;

/** What waits on the user and the money that rides on it; null when nothing waits. */
export function needsSentence(
  items: readonly Need[],
): { head: string; money: string | null; stopped: boolean } | null {
  const counts = needCounts(items);
  if (!counts.all) return null;
  const yeses = items.flatMap((need) => (need.kind === "yes" ? needWorths(need) : []));
  return {
    head: waitingWords({ ...counts, news: needCounts(items.filter(isNews)).all }),
    money: inPlayWords(yeses) || null,
    stopped: counts.stops > 0,
  };
}

function useWorkingAgain(items: readonly Need[]): boolean {
  const blocked = items.filter((need) => need.stops).map((need) => need.key);
  const shape = blocked.join("\n");
  const stopping = useStore($stopping).size > 0;
  // React's "previous props" pattern: compared while drawing, so the line changes in the same
  // frame.
  const [seen, setSeen] = useState<{ shape: string; total: number } | null>(null);
  const [working, setWorking] = useState(0);
  if (!seen || seen.shape !== shape || seen.total !== items.length) {
    setSeen({ shape, total: items.length });
    const was = seen?.shape ? seen.shape.split("\n") : [];
    const left = was.some((key) => !blocked.includes(key));
    // Not while something else still blocks it, nor when the user stopped the work themselves.
    if (seen && left && !blocked.length && !stopping && items.length <= seen.total)
      setWorking((n) => n + 1);
  }
  const [shown, setShown] = useState(0);
  useEffect(() => {
    if (!working) return;
    return after(firstUnblock() ? FIRST_WORKING_MS : WORKING_MS, () => setShown(working));
  }, [working]);
  return working > shown;
}

export function NeedsLine({
  items,
  headOnly = false,
}: {
  items: readonly Need[];
  headOnly?: boolean;
}) {
  const said = needsSentence(items);
  const working = useWorkingAgain(items);
  if (!said && !working) return null;
  return (
    <div className="flex min-h-6 flex-wrap items-center gap-x-4 gap-y-1">
      <p role="status" className="m-0">
        {working || !said ? (
          "Atlas is working again."
        ) : (
          <>
            {said.stopped ? <span className="font-medium text-ink">{said.head}</span> : said.head}
            {!headOnly && said.money && (
              <>
                {" · "}
                <b className="font-medium text-ink">{said.money}</b> rides on them
              </>
            )}
          </>
        )}
      </p>
    </div>
  );
}
