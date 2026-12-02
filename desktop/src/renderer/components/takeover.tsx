// A takeover's frame (old Atlas apps/desktop/src/renderer/views/atlas/FirstRunFrame.tsx): the
// lockup at the top of an 880px column with the steps beside it, the scene below, and a foot with
// Back on the left and the one primary key on the right. No rail and no top bar. A tall scene
// scrolls inside the frame while the foot stays put.
import type { ReactNode } from "react";
import { cn } from "../lib/utils";
import { APP_LOCKUP, Lockup } from "./brand";
import { Icon } from "./icon";
import { Diamond } from "./mark";
import { Button } from "./ui/button";

/** Where the rep is in a run of scenes, counted from 0. */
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
    <div className="mx-auto flex h-full min-h-0 max-w-[880px] flex-col px-6 py-[22px]">
      <div className="relative z-[1] flex min-h-8 items-center gap-3 pb-2 max-[420px]:flex-wrap max-[420px]:gap-y-2.5">
        {/* 40 px, as the open rail draws it (V-R10). */}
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
      <div
        className={cn(
          // Each block keeps its height and the scene scrolls as a whole: a list that clips its
          // corners (overflow-hidden) would otherwise shrink to fit and hide its own rows.
          "flex min-h-0 flex-1 flex-col gap-6 overflow-auto pt-6 pb-8 [justify-content:safe_center] [&>*]:shrink-0",
          center && "items-center text-center",
        )}
      >
        {children}
      </div>
      {foot && (
        <div className="flex min-h-[51px] items-center justify-between border-t border-hair-2 pt-3">
          {foot}
        </div>
      )}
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
