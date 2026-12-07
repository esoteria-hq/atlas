// A piece being made: first in the grid the moment the make starts, until its file arrives or it
// ends.
import { useQuery, useQueryClient } from "@tanstack/react-query";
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
import { dismissMade, type MadeHere } from "./made-here";
import { firstSentence, MAKE_WORDS } from "./make-words";
import { TileCell } from "./PieceTile";

const frameOf = (made: MadeHere): readonly [number, number] =>
  made.kind === "picture" ? ratioFrame(made.ratio) : kindById(made.kind).frame;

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
  lit: boolean;
  onEnded: (id: string) => Promise<unknown>;
  onTryAgain: (made: MadeHere) => void;
}) {
  const navigator = useNavigator();
  const queries = useQueryClient();
  const waits = useKeysWait();
  const tasks = useTasks({
    sessionId: made.session,
    running: (listed) => !made.failed && !jobWaitsOnUser(listed),
  });
  const outOfDate = useOutOfDate([tasks]);
  const all = tasks.data?.tasks ?? [];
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
                disabled={waits}
                onClick={() => onTryAgain(made)}
              >
                {MAKE_WORDS.tryAgain}
              </Button>
              <Button
                variant="ghost"
                size="sm"
                {...{ "data-roving": "" }}
                onClick={() => dismissMade(queries, made.id)}
              >
                {MAKE_WORDS.dismiss}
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
