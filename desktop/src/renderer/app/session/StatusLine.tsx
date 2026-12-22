// Atlas at work under its reply: the Status line saying what Atlas is doing ("is checking your
// calendar" shows as "Checking your calendar"), with dots moving after the words, and the dots
// alone while it thinks; the page's orb moves meanwhile. Each line stays at least `HOLD_MS`
// so quick steps don't flicker (`HeldLine`, which the Compose capsule shares); a note on the
// conversation itself (compacting it) speaks over it. Shown only while the chat's turn state is at
// work (`store/turns.ts`: a run going or its job working between runs, on its helpers; never while
// it waits on the user), so it moves only then.
import { useEffect, useState } from "react";
import { ariaLine, HeldLine, shownLine } from "../../../shared/status-line";
import { WorkingDots } from "../../components/working-dots";

export function StatusLine({
  line,
  note,
  stopping = false,
}: {
  line: string | null;
  note: string | null;
  stopping?: boolean;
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
      className="flex min-w-0 items-center gap-2 text-meta text-ink-3"
    >
      {note ? (
        <span className="truncate">{note}</span>
      ) : held ? (
        <span className="flex min-w-0 items-baseline gap-1">
          <span className="truncate">{shownLine(held).replace(/…$/, "")}</span>
          <WorkingDots />
        </span>
      ) : (
        <WorkingDots />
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
