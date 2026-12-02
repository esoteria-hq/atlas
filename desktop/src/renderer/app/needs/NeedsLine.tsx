// The line under Needs you's title (REDESIGN-R5 section 4): Atlas is its subject, beside the small
// orb. Something in Now: "Atlas is stopped on 1 thing. 16 more are ready for your yes."; nothing
// in Now: "Atlas is waiting on your yes for 16 things."; then what the yeses put in play, as its
// own short sentence ("$41,672.50 rides on them."). When the user's act takes a Now item off the
// list, the orb works for 2 s and the line reads "Atlas is working again." alone: the one moment
// the page moves. "Show me the next one" stays registered under it, printed only while no card on
// the page is open (P10: one invitation to speak per screen). Home's line says the same sentence
// (needsSentence). How many Atlas finished today is the page's foot's (DoneToday), not this line's.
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

/** "1 thing", "16 things". */
const things = (n: number) => `${n} ${n === 1 ? "thing" : "things"}`;

/** How long the line says Atlas is working again after an unblock; the first time on this
 * computer, twice as long (REDESIGN-R5 14). */
const WORKING_MS = 2_000;
const FIRST_WORKING_MS = 4_000;

/** The first card of each card group listed, which the walk lands on to open its group. */
const groupsOf = (items: readonly Need[]) =>
  items.flatMap((need) => (need.from === "approval" && need.group ? [need.part.card.id] : []));

/** What stops Atlas and what waits on the user's yes, in Atlas's words, and what the yeses put in
 * play; null when nothing needs the user. */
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
  // A card group's yes puts each of its cards in play, not its first alone.
  const yeses = items.flatMap((need) => (need.kind === "yes" ? needWorths(need) : []));
  // No count of deals: the yeses are drafts, purchases and invites, not deals (audit A20).
  return { head, more, money: inPlayWords(yeses) || null, stopped: stopped > 0 };
}

/** Whether a Now item just left the list because the user acted: true for 2 s after a key that
 * was in Now is gone while the list did not grow in the same read; never on the first read. */
function useWorkingAgain(items: readonly Need[]): boolean {
  const now = items.filter((need) => need.when === "now").map((need) => need.key);
  const shape = now.join("\n");
  // The list as it was last drawn, and the read it was: compared while drawing (React's
  // "previous props" pattern), so the line changes in the same frame the item leaves.
  const [seen, setSeen] = useState<{ shape: string; total: number } | null>(null);
  const [working, setWorking] = useState(0);
  if (!seen || seen.shape !== shape || seen.total !== items.length) {
    setSeen({ shape, total: items.length });
    const was = seen?.shape ? seen.shape.split("\n") : [];
    const left = was.some((key) => !now.includes(key));
    if (seen && left && items.length <= seen.total) setWorking((n) => n + 1);
  }
  // Each unblock holds the line for 2 s from its own moment.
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
  /** Taste set T1 "d" (R60): the head alone; what else waits and its money are the fold row's. */
  headOnly?: boolean;
}) {
  const said = needsSentence(items);
  const working = useWorkingAgain(items);
  // One invitation (R82): the page's cue is drawn only while no card on the page prints its own
  // words, and not at all while Atlas is out of reach, where nothing can be said.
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
              {/* Something in Now: what stops Atlas is said once, in ink (R59). */}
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
      {/* A spoken yes is one exact card at a time: no "approve all". The phrase stays registered
          (said, it still walks the cards) but is printed only while no card is open. */}
      {drafts.length > 1 && (
        // A card group prints no words, so with one open the line's phrase is still the screen's
        // one invitation (R62). Hidden, the phrase stays registered and heard.
        <div className={cardWords > 0 || unreachable ? "hidden" : undefined}>
          <SayHint
            say={[
              {
                words: "Show me the next one",
                // From the open card: when no draft is lit (a question is open), the first draft.
                run: () => {
                  // A card group takes no voice, but is walked to as one thing.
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
