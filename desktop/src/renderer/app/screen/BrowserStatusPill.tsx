// Compact live status dot and pill for Atlas's browser in the chat header and side pane.
import { cn } from "../../lib/utils";
import type { BrowserStatus, BrowserStatusKind } from "./screen-words";

const DOT_TONE: Record<BrowserStatusKind, string> = {
  browsing: "bg-grow animate-pulse motion-reduce:animate-none",
  awake: "bg-ink",
  sleeping: "border-[1.5px] border-ink-3 bg-transparent",
  yours: "bg-save",
};

const PILL_TONE: Record<BrowserStatusKind, string> = {
  browsing: "border-grow-line bg-grow-soft text-ink",
  awake: "border-hair bg-paper text-ink-2",
  sleeping: "border-hair-2 bg-paper text-ink-3",
  yours: "border-save-line bg-save-soft text-ink",
};

export function BrowserStatusDot({ kind }: { kind: BrowserStatusKind }) {
  return (
    <span
      aria-hidden="true"
      data-browser-dot={kind}
      className={cn("size-[7px] flex-none rounded-full", DOT_TONE[kind])}
    />
  );
}

export function BrowserStatusPill({ status }: { status: BrowserStatus }) {
  return (
    <span
      data-browser-status={status.kind}
      className={cn(
        "inline-flex flex-none items-center gap-1.5 rounded-full border px-2 py-0.5 text-label font-medium",
        PILL_TONE[status.kind],
      )}
    >
      <BrowserStatusDot kind={status.kind} />
      <span>{status.label}</span>
    </span>
  );
}
