// The line under Needs you's title: what stops Atlas and what waits on the user's yes.
import { useStore } from "@nanostores/react";
import { useEffect, useState } from "react";
import { $openNeed, isNews, type Need, needCounts, needWorths } from "../../api/needs";
import { inPlayWords } from "../../api/worth";
import { SayHint } from "../../components/say";
import { firstUnblock } from "../../store/taught";
import { after } from "../../lib/timers";
import { $actable, actableNow, show } from "../../store/voice";
import { $printedCardWords } from "../../components/card-frame";
import { useReachNow } from "../../store/reach";

const things = (n: number) => `${n} ${n === 1 ? "thing" : "things"}`;

const WORKING_MS = 2_000;
const FIRST_WORKING_MS = 4_000;

const groupsOf = (items: readonly Need[]) =>
  items.flatMap((need) => (need.from === "approval" && need.group ? [need.part.card.id] : []));

/** What stops Atlas, what is urgent news and what waits on the user's yes, each counted as what it
 * is, in Atlas's words; null when nothing does. */
export function needsSentence(
  items: readonly Need[],
): { head: string; more: string | null; money: string | null; stopped: boolean } | null {
  const { stops: stopped, all } = needCounts(items);
  if (!all) return null;
  const news = needCounts(items.filter(isNews)).all;
  const ready = all - stopped - news;
  const are = (n: number) => `${n} more ${n === 1 ? "is" : "are"}`;
  const head = stopped
    ? `Atlas is stopped on ${things(stopped)}.`
    : news
      ? `Atlas has ${news} urgent ${news === 1 ? "thing" : "things"} to show you.`
      : `Atlas is waiting on your yes for ${things(ready)}.`;
  const more =
    [
      stopped && news ? `${are(news)} urgent news.` : null,
      (stopped || news) && ready ? `${are(ready)} ready for your yes.` : null,
    ]
      .filter(Boolean)
      .join(" ") || null;
  const yeses = items.flatMap((need) => (need.kind === "yes" ? needWorths(need) : []));
  return { head, more, money: inPlayWords(yeses) || null, stopped: stopped > 0 };
}

function useWorkingAgain(items: readonly Need[]): boolean {
  const stopping = items.filter((need) => need.stops).map((need) => need.key);
  const shape = stopping.join("\n");
  // React's "previous props" pattern: compared while drawing, so the line changes in the same
  // frame.
  const [seen, setSeen] = useState<{ shape: string; total: number } | null>(null);
  const [working, setWorking] = useState(0);
  if (!seen || seen.shape !== shape || seen.total !== items.length) {
    setSeen({ shape, total: items.length });
    const was = seen?.shape ? seen.shape.split("\n") : [];
    const left = was.some((key) => !stopping.includes(key));
    if (seen && left && items.length <= seen.total) setWorking((n) => n + 1);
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
  const cardWords = useStore($printedCardWords);
  const unreachable = useReachNow() === "offline";
  if (!said && !working) return null;
  const drafts = items.flatMap((need) =>
    need.from === "approval" && need.kind === "yes" ? [need.part.card.id] : [],
  );
  return (
    <div className="flex flex-col gap-2">
      <p role="status" className="m-0">
        {working || !said ? (
          "Atlas is working again."
        ) : (
          <>
            {said.stopped ? <span className="font-medium text-ink">{said.head}</span> : said.head}
            {!headOnly && said.more && ` ${said.more}`}
            {!headOnly && said.money && (
              <>
                {" "}
                <b className="font-medium text-ink">{said.money}</b> rides on them.
              </>
            )}
          </>
        )}
      </p>
      {drafts.length > 1 && (
        <div className={cardWords > 0 || unreachable ? "hidden" : undefined}>
          <SayHint
            say={[
              {
                words: "Show me the next one",
                run: () => {
                  const shown = actableNow(drafts, [...$actable.get(), ...groupsOf(items)]);
                  const lit = $openNeed.get();
                  const at = lit ? shown.indexOf(lit) : -1;
                  const next = shown[(at + 1) % shown.length];
                  if (next) show(next);
                },
                effect: "goes",
                doing: "Showing the next one",
              },
            ]}
          />
        </div>
      )}
    </div>
  );
}
