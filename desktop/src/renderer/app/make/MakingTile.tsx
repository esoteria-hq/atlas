// A piece being made: first in the grid the moment the make starts, until its file arrives or it
// ends.
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useEngine } from "../../api/engine-context";
import { pictureDraftQuery } from "../../api/picture-drafts";
import { Icon } from "../../components/icon";
import { OutOfDateNote, useOutOfDate } from "../../components/out-of-date";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { useNow } from "../../lib/use-now";
import { waitWords } from "../../lib/wait-words";
import { useKeysWait } from "../../store/reach";
import { jobWaitsOnUser, jobWorks, StatusLine, useTasks } from "../session";
import { asksForPicture, kindById, ratioFrame } from "./kinds";
import { useLastWords } from "./last-words";
import type { MadeHere } from "./made-here";
import { MAKE_WORDS, makingLine, PIECE_KIND_WORD, SO_FAR_EVERY_MS, soFar } from "./make-words";
import { ShelfSpot } from "./shelf";

const frameOf = (made: MadeHere): readonly [number, number] =>
  made.kind === "picture" || made.ratio !== "auto"
    ? ratioFrame(made.ratio)
    : kindById(made.kind).frame;

/** How wide it stands: the shape asked for, and never too narrow for what it may have to say. */
export function makingRatio(made: MadeHere): number {
  const [w, h] = frameOf(made);
  return Math.min(16 / 9, Math.max(1.25, w / h));
}

export function MakingTile({
  made,
  lit,
  onEnded,
  onTryAgain,
  onDismiss,
}: {
  made: MadeHere;
  lit: boolean;
  onEnded: (id: string) => Promise<unknown>;
  onTryAgain: (made: MadeHere, past?: string) => void;
  onDismiss: (made: MadeHere) => void;
}) {
  const navigator = useNavigator();
  const waits = useKeysWait();
  const tasks = useTasks({
    sessionId: made.session,
    running: (listed) => !made.failed && !jobWaitsOnUser(listed),
  });
  const outOfDate = useOutOfDate([tasks]);
  const listed = tasks.data?.tasks ?? [];
  // Asked again, its chat still lists the job that failed until the new one starts.
  const again = !!made.past && listed.some((task) => task.id === made.past);
  const all = again ? [] : listed;
  const asks = made.failed ? null : jobWaitsOnUser(all);
  const ended = !!made.failed || (all.length > 0 && !jobWorks(all) && !asks);
  const [settled, setSettled] = useState(false);
  useEffect(() => {
    if (!ended) return;
    let current = true;
    void onEnded(made.id).finally(() => current && setSettled(true));
    return () => {
      current = false;
    };
  }, [ended, made.id, onEnded]);
  if (settled && !ended) setSettled(false);
  const words = useLastWords(made.session, settled && !made.failed);
  const now = useNow(SO_FAR_EVERY_MS);
  const job = all.find((task) => !task.parent_id);
  const doing = job?.steps?.filter((step) => step.status === "started").at(-1)?.doing;
  const past = new Set(made.past ? [made.past] : []);
  const draft = useQuery(pictureDraftQuery(useEngine(), made.session, !ended && !asks, past)).data;
  // Once it is known to be a picture the line says so throughout, whatever step goes on.
  const known =
    made.kind !== "any"
      ? kindById(made.kind).word
      : draft || asksForPicture(made.words)
        ? PIECE_KIND_WORD.picture
        : null;
  const ratio = makingRatio(made);
  const session = made.session;
  const openChat = session && (
    <Button
      variant="ghost"
      size="sm"
      {...{ "data-roving": "" }}
      onClick={() => navigator.go("session", { id: session })}
    >
      {MAKE_WORDS.openChat}
    </Button>
  );

  if (asks) {
    return (
      <ShelfSpot ratio={ratio} data={{ "data-make-waits": made.id }}>
        <span className={SPOT}>
          <span className="flex size-full flex-col justify-between bg-paper-2 p-4">
            <span className="text-body text-ink">{waitWords(asks.wait_reason)}</span>
            <span className="flex flex-wrap gap-1.5">{openChat}</span>
          </span>
        </span>
        <span className={UNDER}>{outOfDate && <OutOfDateNote />}</span>
      </ShelfSpot>
    );
  }
  if (settled) {
    const why = made.failed || (words ?? MAKE_WORDS.couldNotMake);
    return (
      <ShelfSpot ratio={ratio} data={{ "data-make-ended": made.id }}>
        <span className={SPOT}>
          <span className="flex size-full flex-col justify-between bg-paper-2 p-4">
            <span className="flex items-start gap-1">
              <span title={why} className="line-clamp-3 min-w-0 flex-1 text-body text-ink">
                {why}
              </span>
              <Button
                variant="ghost"
                size="icon-xs"
                {...{ "data-roving": "" }}
                aria-label={MAKE_WORDS.dismiss}
                className="flex-none"
                onClick={() => onDismiss(made)}
              >
                <Icon name="x" size="xs" />
              </Button>
            </span>
            <span className="flex flex-wrap gap-1.5">
              {openChat}
              <Button
                variant="ghost"
                size="sm"
                {...{ "data-roving": "" }}
                disabled={waits}
                onClick={() => onTryAgain(made, job?.id)}
              >
                {MAKE_WORDS.tryAgain}
              </Button>
            </span>
          </span>
        </span>
        <span className={UNDER}>
          <Asked words={made.words} />
        </span>
      </ShelfSpot>
    );
  }
  return (
    <ShelfSpot ratio={ratio} data={{ "data-making": made.id }}>
      <span className={cn(SPOT, "raise", lit && "dotlight dotlight-working")}>
        {draft ? (
          <span className="relative flex size-full items-center justify-center bg-paper-3">
            <img
              alt={MAKE_WORDS.draftAlt}
              data-making-draft={draft.number}
              src={`data:image/jpeg;base64,${draft.jpeg}`}
              className="size-full object-contain"
            />
            <span className="absolute bottom-2 left-2 rounded-[6px] bg-paper-2 px-2 py-0.5 text-label font-medium text-ink-2 shadow-(--shadow-line)">
              {MAKE_WORDS.draftOf(draft.number)}
            </span>
          </span>
        ) : (
          <span
            aria-hidden="true"
            data-making-frame=""
            className="flex size-full flex-col gap-2 bg-paper-2 p-5"
          >
            <i className="block h-3 w-[72%] animate-skeleton rounded-[6px] bg-paper-3 motion-reduce:animate-none" />
            <i className="block h-3 w-[42%] animate-skeleton rounded-[6px] bg-paper-3 motion-reduce:animate-none" />
          </span>
        )}
      </span>
      <span className={UNDER}>
        <Asked words={made.words} />
        {outOfDate ? (
          <OutOfDateNote />
        ) : (
          <span className="block min-w-0 overflow-hidden">
            <StatusLine
              line={null}
              note={`${known ? makingLine(known) : (doing ?? makingLine(null))} · ${soFar(made.startedAt, now)}`}
            />
          </span>
        )}
      </span>
    </ShelfSpot>
  );
}

/** Where it will stand, and the room for words under it. */
const SPOT = "relative block h-(--art) w-full overflow-hidden rounded-[6px] shadow-(--shadow-card)";
const UNDER = "mt-2.5 flex h-[34px] min-w-0 flex-col";

/** What the user asked for, so a tile with nothing in it yet still says what it will be. */
function Asked({ words }: { words: string }) {
  return (
    <span title={words} className="truncate text-meta leading-4 font-medium text-ink">
      {words}
    </span>
  );
}
