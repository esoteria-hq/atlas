// The line under Needs you's title: what stops Atlas and what waits on the user's yes.
import { useStore } from "@nanostores/react";
import { useEffect, useState } from "react";
import { $openNeed, type Need, needCounts, needWorths } from "../../api/needs";
import { inPlayWords } from "../../api/worth";
import { Orb } from "../../components/orb/Orb";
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

/** What stops Atlas and what waits on the user's yes, in Atlas's words; null when nothing does. */
export function needsSentence(
  items: readonly Need[],
): { head: string; more: string | null; money: string | null; stopped: boolean } | null {
  const { stops: stopped, all } = needCounts(items);
  if (!all) return null;
  const ready = all - stopped;
  const head = stopped
    ? `Atlas is stopped on ${things(stopped)}.`
    : `Atlas is waiting on your yes for ${things(ready)}.`;
  const more =
    stopped && ready ? `${ready} more ${ready === 1 ? "is" : "are"} ready for your yes.` : null;
  const yeses = items.flatMap((need) => (need.kind === "yes" ? needWorths(need) : []));
  return { head, more, money: inPlayWords(yeses) || null, stopped: stopped > 0 };
}

function useWorkingAgain(items: readonly Need[]): boolean {
  const now = items.filter((need) => need.when === "now").map((need) => need.key);
  const shape = now.join("\n");
  // React's "previous props" pattern: compared while drawing, so the line changes in the same
  // frame.
  const [seen, setSeen] = useState<{ shape: string; total: number } | null>(null);
  const [working, setWorking] = useState(0);
  if (!seen || seen.shape !== shape || seen.total !== items.length) {
    setSeen({ shape, total: items.length });
    const was = seen?.shape ? seen.shape.split("\n") : [];
    const left = was.some((key) => !now.includes(key));
    if (seen && left && items.length <= seen.total) setWorking((n) => n + 1);
  }
  const [shown, setShown] = useState(0);
  useEffect(() => {
    if (!working) return;
    return after(firstUnblock() ? FIRST_WORKING_MS : WORKING_MS, () => setShown(working));
  }, [working]);
  return working > shown;
}

const reducedMotion = () =>
  window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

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
    <div className="-mt-3 flex flex-col gap-2">
      <div className="flex items-start gap-3">
        <span className="mt-0.5 flex-none">
          <Orb size={24} state={working && !reducedMotion() ? "working" : "idle"} />
        </span>
        <p role="status" className="m-0 text-row leading-[1.55] text-ink-2">
          {working || !said ? (
            "Atlas is working again."
          ) : (
            <>
              {said.stopped ? <span className="font-medium text-ink">{said.head}</span> : said.head}
              {!headOnly && said.more && ` ${said.more}`}
              {!headOnly && said.money && (
                <>
                  {" "}
                  <b className="font-medium text-ink tabular-nums">{said.money}</b> rides on them.
                </>
              )}
            </>
          )}
        </p>
      </div>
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
