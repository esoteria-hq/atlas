// The capsule's small parts: the sheet's marks, keycaps, the one invitation, Copy and the time
// line.
import { useState } from "react";
import type { SeenRow } from "../../../preload/bridge";
import { useComposeKey } from "../../lib/compose-key";
import { useTimer } from "../../lib/timers";

type Mark = "copy" | "done" | "close" | "tab" | "eye" | "eye-off" | "open";

/** Drawn rather than typed: a symbol most fonts lack falls through to a box. */
export function SheetMark({ name }: { name: Mark }) {
  return (
    <svg className="sheet-glyph" viewBox="0 0 16 16" aria-hidden="true">
      {name === "copy" && (
        <>
          <rect x="5.6" y="2.6" width="7.8" height="7.8" rx="1.7" />
          <path d="M10.4 13.4H4.3a1.7 1.7 0 0 1-1.7-1.7V5.6" />
        </>
      )}
      {name === "done" && <path d="m3.4 8.4 3.1 3.1 6.1-6.6" />}
      {name === "close" && <path d="M4.2 4.2 11.8 11.8M11.8 4.2 4.2 11.8" />}
      {name === "tab" && <path d="M2.6 8h8.3M8 5.1 10.9 8 8 10.9M13.4 4.4v7.2" />}
      {(name === "eye" || name === "eye-off") && (
        <>
          <path d="M1.8 8s2.3-4.2 6.2-4.2S14.2 8 14.2 8 11.9 12.2 8 12.2 1.8 8 1.8 8Z" />
          <circle cx="8" cy="8" r="1" />
        </>
      )}
      {name === "eye-off" && <path d="M3 13 13 3" />}
      {name === "open" && <path d="M6.2 3.6h6.2v6.2M12.2 3.8 3.6 12.4" />}
    </svg>
  );
}

const COPIED_MS = 1_200;

export function useCopyTick(): { ticking: boolean; tick: () => void } {
  const [ticking, setTicking] = useState(false);
  const timer = useTimer();
  const tick = () => {
    setTicking(true);
    timer.start(COPIED_MS, () => setTicking(false));
  };
  return { ticking, tick };
}

export function CopyKey({ ticking, onCopied }: { ticking: boolean; onCopied: () => void }) {
  return (
    <button
      type="button"
      className="sheet-key"
      aria-label="Copy"
      data-copied={ticking || undefined}
      onClick={() => {
        window.atlas.capsule.act({ kind: "copy" });
        onCopied();
      }}
    >
      <SheetMark name={ticking ? "done" : "copy"} />
    </button>
  );
}

export function DoorKey() {
  return (
    <button
      type="button"
      className="sheet-key"
      aria-label="Open in Atlas"
      onClick={() => window.atlas.capsule.act({ kind: "open-in-atlas" })}
    >
      <SheetMark name="open" />
    </button>
  );
}

export function CloseKey({
  onClose = () => window.atlas.capsule.act({ kind: "close" }),
}: {
  onClose?: () => void;
}) {
  return (
    <button type="button" className="sheet-key" aria-label="Close" onClick={onClose}>
      <SheetMark name="close" />
    </button>
  );
}

export function SeenRowView({ seen }: { seen: SeenRow }) {
  return (
    <p
      className="sheet-seen"
      data-unseen={seen.mark === "eye-off" || undefined}
      aria-label={seen.label}
    >
      <SheetMark name={seen.mark} />
      <span aria-hidden="true">{seen.words}</span>
      {seen.act && (
        <button
          type="button"
          className="sheet-key-words"
          onClick={() => window.atlas.capsule.act({ kind: "seen-act" })}
        >
          Allow
        </button>
      )}
    </p>
  );
}

export function Caps({ caps }: { caps: readonly string[] }) {
  return (
    <>
      {caps.map((cap) => (
        <kbd key={cap} className="sheet-cap">
          {cap}
        </kbd>
      ))}
    </>
  );
}

export function Invite({ then }: { then: string }) {
  const key = useComposeKey();
  if (!key) return null;
  return (
    <p className="sheet-invite" data-invite="" aria-hidden="true">
      <span>{key.how}</span>
      <Caps caps={key.caps} />
      <span>{then}</span>
    </p>
  );
}

export function TimeLeft({
  endsAt,
  waitMs,
  hairline = false,
  bar = false,
}: {
  endsAt: number;
  waitMs: number;
  hairline?: boolean;
  bar?: boolean;
}) {
  const [into] = useState(() => Math.max(0, waitMs - Math.max(0, endsAt - Date.now())));
  return (
    <span
      className="time-left"
      data-hairline={hairline || undefined}
      data-bar-hairline={bar || undefined}
      aria-hidden="true"
    >
      <span
        className="time-left-run"
        data-time-left=""
        style={{ animationDuration: `${waitMs}ms`, animationDelay: `${-into}ms` }}
      />
    </span>
  );
}
