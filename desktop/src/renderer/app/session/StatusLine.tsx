// Atlas at work under its reply: its mark, printed a little further with each step that finishes,
// and what it is doing in plain words ("is checking your calendar" shows as "Checking your
// calendar"); the mark alone while it thinks. The page's orb moves meanwhile. Each line stays at
// least `HOLD_MS` so quick steps don't flicker (`HeldLine`, which the Compose capsule shares); a
// note on the conversation itself (compacting it) speaks over it. Shown only while the chat's turn
// state is at work (`store/turns.ts`: a run going or its job working between runs, on its helpers;
// never while it waits on the user), so it moves only then.
import { useEffect, useState } from "react";
import { ariaLine, HeldLine, shownLine } from "../../../shared/status-line";
import { cn } from "../../lib/utils";
import { WorkingDots } from "../../components/working-dots";
import { WorkMark } from "./WorkMark";

export function StatusLine({
  line,
  note,
  stopping = false,
  done = 0,
  heard = false,
  dots = false,
}: {
  line: string | null;
  note: string | null;
  stopping?: boolean;
  /** Steps finished in this reply, which its mark is printed by. */
  done?: number;
  /** The step going on is drawn just above with the same words, so this line is only heard. */
  heard?: boolean;
  /** With no reply yet to print a mark by, three dots moving. */
  dots?: boolean;
}) {
  const held = useHeld(line);
  if (stopping) {
    return (
      <div
        role="status"
        aria-label="Stopping"
        className="flex min-w-0 items-center gap-2 text-meta text-ink-3"
      >
        <span className="truncate">Stopping…</span>
      </div>
    );
  }
  return (
    <div
      role="status"
      aria-label={note ?? (held ? ariaLine(held) : "Atlas is working")}
      className={cn(
        "flex min-h-6 min-w-0 items-center gap-2.5 text-body text-ink-2",
        heard && !note && "sr-only",
      )}
    >
      {dots ? (
        <WorkingDots />
      ) : (
        <WorkMark done={done} working className={note || held ? undefined : "size-[22px]"} />
      )}
      {(note ?? held) && (
        <span className="truncate">{note ?? shownLine(held ?? "").replace(/…$/, "")}</span>
      )}
    </div>
  );
}

function useHeld(line: string | null): string | null {
  const [shown, setShown] = useState(line);
  const [held] = useState(() => new HeldLine(line, setShown));
  useEffect(() => held.set(line), [held, line]);
  useEffect(() => () => held.stop(), [held]);
  return shown;
}
