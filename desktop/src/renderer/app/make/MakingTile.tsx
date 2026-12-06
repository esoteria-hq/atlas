// A piece being made (FIX-SPEC-R6 S12; REDESIGN-R6 5.3): first in the grid the moment the make
// starts, in the same 4:3 cell, R29's skeleton inside it in the kind's proportion, raised, and
// under it the chat's Status line. Only the newest wears the plum light. When the task ends with no
// file of the kind, the tile becomes Atlas's own words for why, as an answer and never a fault: no
// alert, no red, the same place and proportion, with Open the chat and Try again. While the chat's
// task waits on the user (a question of Atlas's, a card's yes it holds for, or a stuck step only
// they can carry on, as its step limit), the make is neither: the tile says what Atlas waits on and offers the chat
// alone, where the user carries it on (Try again would start a second make), and it stays until
// the make goes on.
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useEngine } from "../../api/engine-context";
import { OutOfDateNote, useOutOfDate } from "../../components/out-of-date";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { waitWords } from "../../lib/wait-words";
import { useKeysWait } from "../../store/reach";
import { jobWaitsOnUser, jobWorks, StatusLine, useTasks } from "../session";
import { kindById, ratioFrame } from "./kinds";
import type { MadeHere } from "./made-here";
import { firstSentence, MAKE_WORDS } from "./make-words";
import { TileCell } from "./PieceTile";

/** The skeleton's proportion: the chosen ratio for a picture, else the kind's. */
const frameOf = (made: MadeHere): readonly [number, number] =>
  made.kind === "picture" ? ratioFrame(made.ratio) : kindById(made.kind).frame;

/** Atlas's last words in the make's chat, read once the make has ended with nothing. */
function useLastWords(session: string | null, ended: boolean): string | null {
  const engine = useEngine();
  const read = useQuery({
    queryKey: ["make-last-words", session],
    enabled: ended && !!session,
    queryFn: async () => {
      const { messages } = await engine.request("session.history", {
        session_id: session ?? "",
        turns: 1,
      });
      const said = messages.filter((message) => message.role === "atlas").at(-1)?.text ?? "";
      return said.trim() ? firstSentence(said) : null;
    },
  });
  return read.data ?? null;
}

export function MakingTile({
  made,
  lit,
  onEnded,
  onTryAgain,
}: {
  made: MadeHere;
  /** The newest making tile: the grid's one light. */
  lit: boolean;
  /** The make's task ended with no file yet: the gallery reads again once, then this settles. */
  onEnded: (id: string) => Promise<unknown>;
  onTryAgain: (made: MadeHere) => void;
}) {
  const navigator = useNavigator();
  const waits = useKeysWait();
  // Read every second while it is made, as a chat's run is: the make's task may start any moment.
  // While it waits on the user, every 15 seconds, as any chat's quiet task.
  const tasks = useTasks({
    sessionId: made.session,
    running: (listed) => !made.failed && !jobWaitsOnUser(listed),
  });
  const outOfDate = useOutOfDate([tasks]);
  const all = tasks.data?.tasks ?? [];
  const asks = made.failed ? null : jobWaitsOnUser(all);
  const ended = !!made.failed || (all.length > 0 && !jobWorks(all) && !asks);
  // Settled once the read after the end came back with still no file: then it is an answer.
  const [settled, setSettled] = useState(false);
  useEffect(() => {
    if (!ended) return;
    let current = true;
    void onEnded(made.id).finally(() => current && setSettled(true));
    return () => {
      current = false;
    };
  }, [ended, made.id, onEnded]);
  const words = useLastWords(made.session, settled && !made.failed);
  const [w, h] = frameOf(made);
  const openChat = made.session && (
    <Button
      variant="ghost"
      size="sm"
      {...{ "data-roving": "" }}
      onClick={() => navigator.go("session", { id: made.session ?? undefined })}
    >
      {MAKE_WORDS.openChat}
    </Button>
  );

  if (asks) {
    return (
      <li className="flex min-w-0 flex-col gap-1" data-make-waits={made.id}>
        <TileCell className="shadow-(--shadow-line)">
          <span className="flex size-full flex-col justify-between bg-paper-2 p-4">
            <span className="text-body text-ink">{waitWords(asks.wait_reason)}</span>
            <span className="flex flex-wrap gap-1.5">{openChat}</span>
          </span>
        </TileCell>
        {outOfDate ? <OutOfDateNote /> : <span className="h-5" />}
      </li>
    );
  }
  if (settled) {
    return (
      <li className="flex min-w-0 flex-col gap-1" data-make-ended={made.id}>
        <TileCell className="shadow-(--shadow-line)">
          <span className="flex size-full flex-col justify-between bg-paper-2 p-4">
            <span className="text-body text-ink">{words ?? MAKE_WORDS.couldNotMake}</span>
            <span className="flex flex-wrap gap-1.5">
              {openChat}
              <Button
                variant="ghost"
                size="sm"
                {...{ "data-roving": "" }}
                // Out of reach, Try again waits as every key does (R191, 2d3a49ead).
                disabled={waits}
                onClick={() => onTryAgain(made)}
              >
                {MAKE_WORDS.tryAgain}
              </Button>
            </span>
          </span>
        </TileCell>
        <span className="h-5" />
      </li>
    );
  }
  return (
    <li className="flex min-w-0 flex-col gap-1" data-making={made.id}>
      <TileCell className={cn("raise", lit && "dotlight dotlight-working")}>
        <span className="flex size-full items-center justify-center bg-paper-2 p-4">
          <span
            aria-hidden="true"
            data-making-frame=""
            style={{ aspectRatio: `${w} / ${h}` }}
            className={cn(
              "flex max-h-full max-w-full flex-col justify-center gap-2 rounded-[6px] bg-paper-3 p-3",
              w >= h ? "w-full" : "h-full",
            )}
          >
            <i className="block h-3 w-[72%] animate-skeleton rounded-[6px] bg-well motion-reduce:animate-none" />
            <i className="block h-3 w-[42%] animate-skeleton rounded-[6px] bg-well motion-reduce:animate-none" />
          </span>
        </span>
      </TileCell>
      {outOfDate ? (
        <OutOfDateNote />
      ) : (
        <div className="h-5 min-w-0 overflow-hidden">
          <StatusLine line={null} note={null} />
        </div>
      )}
    </li>
  );
}
