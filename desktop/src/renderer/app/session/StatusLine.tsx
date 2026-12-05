// Atlas at work under its reply: the orb moving and the Status line saying what Atlas is doing.
import { useEffect, useState } from "react";
import { HeldLine, shownLine } from "../../../shared/status-line";
import { Orb } from "../../components/orb/Orb";

export function StatusLine({ line, note }: { line: string | null; note: string | null }) {
  const held = useHeld(line);
  return (
    <div
      role="status"
      aria-label={note ?? (held ? `Atlas ${held}` : "Atlas is working")}
      className="flex min-w-0 items-center gap-2 text-meta text-ink-3"
    >
      <span aria-hidden="true" className="grid size-[18px] flex-none place-items-center">
        <Orb size={18} state="working" />
      </span>
      {note ? (
        <span className="truncate">{note}</span>
      ) : held ? (
        <span className="flex min-w-0 items-baseline">
          <span className="truncate">{shownLine(held).replace(/…$/, "")}</span>
          <WorkingDots />
        </span>
      ) : (
        <WorkingDots />
      )}
    </div>
  );
}

function WorkingDots() {
  return (
    <span
      aria-hidden="true"
      data-working-dots=""
      className="ml-1 inline-flex items-center gap-[3px]"
    >
      {[0, 150, 300].map((delay) => (
        <i
          key={delay}
          className="block size-[4px] rounded-full bg-ink-3 animate-[working-dot_1.2s_ease-in-out_infinite] motion-reduce:animate-none motion-reduce:opacity-50"
          style={{ animationDelay: `${delay}ms` }}
        />
      ))}
    </span>
  );
}

function useHeld(line: string | null): string | null {
  const [shown, setShown] = useState(line);
  const [held] = useState(() => new HeldLine(line, setShown));
  useEffect(() => held.set(line), [held, line]);
  useEffect(() => () => held.stop(), [held]);
  return shown;
}
