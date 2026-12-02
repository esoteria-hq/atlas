// Atlas at work under its reply: the orb moving and, beside it, the Status line saying what Atlas
// is doing, Grok Bot's way: Atlas's own SetStatus ("is checking your calendar" shows as "Checking
// your calendar") or the engine's phrase for the kind of step it runs ("Digging around"), with dots
// moving after the words, and the orb with the dots alone while it thinks. Each line stays at least `HOLD_MS` so quick steps don't flicker
// (`HeldLine`, which the Compose capsule shares); a note on the conversation itself (compacting it)
// speaks over it. Shown only while the chat's turn state is at work (`store/turns.ts`: a run going or
// its job working between runs, on its helpers; never while it waits on the user), so
// the orb moves only then; a message the user sends into the run leaves it as it is (GLOSSARY: Status line).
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
        // Its words, with the dots moving after them in place of a still "…".
        <span className="flex min-w-0 items-baseline">
          <span className="truncate">{shownLine(held).replace(/…$/, "")}</span>
          <WorkingDots />
        </span>
      ) : (
        // Nothing to say yet: the dots beside the orb, so Atlas at work is never just a still dot.
        <WorkingDots />
      )}
    </div>
  );
}

/** Three dots pulsing in turn while Atlas works (still, at half strength, for reduced motion). */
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

/** `line` as it shows, held as `HeldLine` holds it. */
function useHeld(line: string | null): string | null {
  const [shown, setShown] = useState(line);
  const [held] = useState(() => new HeldLine(line, setShown));
  useEffect(() => held.set(line), [held, line]);
  useEffect(() => () => held.stop(), [held]);
  return shown;
}
