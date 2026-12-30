// Atlas out of reach, said once. A page with something kept shows it, and the line at the top says
// it may be old. A page with nothing kept has this in its place, and the line at the top gives way
// to it: one sentence, one key, the same on every page. A page that uses neither has the plain
// sentence at the top, which promises nothing.
//
//   const out = useUnanswered([people, deals]);
//   if (out) return <Page title="People"><AtlasOut /></Page>;
//
// `ReadFailed` (page.tsx) is a part of it while Atlas is out of reach (`AtlasOutPart`): the same
// sentence, quiet and once, with the line at the top still there. Never draw a count, "nothing yet"
// or "all connected" while `useUnanswered`.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { use, useLayoutEffect, useState } from "react";
import { cn } from "../lib/utils";
import { ReachContext, useKeysWait, useShownReach } from "../store/reach";
import { Button } from "./ui/button";

/** Who says it now, for the whole page and for a part of one: the first of each is the one
 * drawn. */
const $saying = atom<readonly symbol[]>([]);
const $partly = atom<readonly symbol[]>([]);

const SENTENCE = "This shows once Atlas can be reached again.";

/** The parts of a page that show what Atlas last had. */
const $keeping = atom<readonly symbol[]>([]);

/** Whether the page on the sheet shows something kept, so the line at the top may promise it. */
export const useKeptOnPage = (): boolean => useStore($keeping).length > 0;

/** Whether the page on the sheet says Atlas is out of reach itself. */
export const useSaidOnPage = (): boolean => useStore($saying).length > 0;

/** Atlas is out of reach and none of these reads was ever answered, here or before a restart: the
 * page knows nothing, and may not say how many there are. With one that was, the page shows it, and
 * the line at the top says it is what Atlas last had. While Atlas is still connecting it may answer
 * any moment, so the page has its loading rows. */
export function useUnanswered(reads: readonly { data: unknown }[]): boolean {
  const out = useKeysWait();
  const offline = useShownReach() === "offline";
  const known = reads.some((read) => read.data !== undefined && read.data !== null);
  const shows = out && known;
  useLayoutEffect(() => {
    if (!shows) return;
    const me = Symbol("kept");
    $keeping.set([...$keeping.get(), me]);
    return () => $keeping.set($keeping.get().filter((one) => one !== me));
  }, [shows]);
  return offline && !known;
}

/** Whether whoever calls it is the first of `$saying` or `$partly`, for as long as it is drawn. */
function useFirstToSay($list: typeof $saying): boolean {
  const [me] = useState(() => Symbol("atlas-out"));
  useLayoutEffect(() => {
    $list.set([...$list.get(), me]);
    return () => $list.set($list.get().filter((one) => one !== me));
  }, [$list, me]);
  return useStore($list)[0] === me;
}

/** One part of a page that Atlas didn't answer for, on a page that shows the rest. */
export function AtlasOutPart() {
  const first = useFirstToSay($partly);
  if (useSaidOnPage() || !first) return null;
  return (
    <p
      role="status"
      data-atlas-out="part"
      className="m-0 w-full py-6 text-center text-body text-ink-2"
    >
      {SENTENCE}
    </p>
  );
}

export function AtlasOut({ className }: { className?: string | undefined }) {
  if (!useFirstToSay($saying)) return null;
  return (
    <div
      role="status"
      data-atlas-out=""
      className={cn("flex flex-col items-center gap-3 pt-[18vh] text-center", className)}
    >
      <p className="m-0 text-body text-ink-2">{SENTENCE}</p>
      <TryAgain />
    </div>
  );
}

/** Asks for Atlas now, rather than at the next look. */
export function useTryAgain(): { trying: boolean; tryAgain: () => void } {
  const reach = use(ReachContext);
  const [trying, setTrying] = useState(false);
  const tryAgain = () => {
    if (!reach || trying) return;
    setTrying(true);
    void reach
      .checkNow()
      .catch(() => null)
      .then(() => setTrying(false));
  };
  return { trying, tryAgain };
}

function TryAgain() {
  const { trying, tryAgain } = useTryAgain();
  return (
    <Button variant="quiet" size="sm" aria-disabled={trying || undefined} onClick={tryAgain}>
      Try again
    </Button>
  );
}
