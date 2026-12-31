// A takeover's frame: lockup, steps, scene and foot, with no rail or top bar (ported from old Atlas
// apps/desktop/src/renderer/views/atlas/FirstRunFrame.tsx).
import type { ReactNode } from "react";
import { cn } from "../lib/utils";
import { APP_LOCKUP, Lockup } from "./brand";
import { Icon } from "./icon";
import { Diamond } from "./mark";
import { Button } from "./ui/button";

/** Where the user is in a run of scenes, counted from 0. */
export interface Steps {
  at: number;
  of: number;
}

export function TakeoverFrame({
  center = false,
  steps,
  foot,
  children,
}: {
  center?: boolean;
  /** One diamond per scene, filled up to here. */
  steps?: Steps;
  foot?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="relative isolate flex h-full min-h-0 flex-col overflow-hidden px-6 py-[22px]">
      <div className="relative z-[1] flex min-h-8 items-center gap-3 pb-2 max-[420px]:flex-wrap max-[420px]:gap-y-2.5">
        <Lockup size={APP_LOCKUP} />
        {steps && (
          <div
            role="img"
            aria-label={`Step ${steps.at + 1} of ${steps.of}`}
            className="ml-auto flex gap-2.5 text-ink-3 max-[420px]:ml-0 max-[420px]:basis-full"
          >
            {Array.from({ length: steps.of }, (_, k) => (
              <Diamond key={k} on={k <= steps.at} className={cn(k <= steps.at && "text-ink")} />
            ))}
          </div>
        )}
      </div>
      <div className="relative z-[1] flex min-h-0 flex-1 flex-col items-center justify-center py-6 [@media(max-height:674px)]:py-0">
        {/* The words scroll inside the card, so its foot is in sight in the shortest window. */}
        <div className="flex max-h-full min-h-0 w-full max-w-[640px] flex-col overflow-hidden rounded-sheet bg-paper-2 shadow-(--shadow-raise)">
          <div
            className={cn(
              // Flex children shrink to fit, so a list with overflow-hidden would hide
              // its own rows.
              "flex min-h-0 flex-col gap-6 overflow-auto px-10 py-10 max-[560px]:px-5 [@media(max-height:674px)]:gap-4 [@media(max-height:674px)]:py-5 [&>*]:shrink-0",
              center && "items-center text-center",
            )}
          >
            {children}
          </div>
          {foot && (
            <div className="flex min-h-[51px] flex-none items-center justify-between border-t border-hair-2 px-5 py-3">
              {foot}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

/** A takeover's foot: Back on the left (or `left`, a line of where the user is, or nothing), the
 * one primary key on the right. */
export function TakeoverFoot({
  onBack,
  left,
  next,
  nextLabel,
  canGoOn = true,
}: {
  onBack?: () => void;
  left?: ReactNode;
  next: () => void;
  nextLabel: string;
  canGoOn?: boolean;
}) {
  return (
    <>
      {onBack ? (
        <Button variant="ghost" size="sm" onClick={onBack}>
          <Icon name="left" size="s" />
          Back
        </Button>
      ) : (
        <span className="min-w-0">{left}</span>
      )}
      <Button variant="primary" disabled={!canGoOn} onClick={next}>
        {nextLabel}
        <Icon name="right" size="s" />
      </Button>
    </>
  );
}
