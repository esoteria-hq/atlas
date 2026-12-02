// Full keeps the box (FIX-SPEC-R6 S30): with the side pane expanded over the page, the chat's
// heading and messages are hidden but the box stays, one line, in the 760 px column under the
// pane, so the user can say something about the thing without leaving it. While Atlas works, the
// chat's Status line is drawn once, over the box. When a card in this chat waits on the user, one
// raised row over the box says so, and Show (or Return on the row) leaves Full with that card lit
// and brought into view. Escape, with focus outside a frame, goes back to beside.
import { type ReactNode, useEffect, useRef } from "react";
import { READ_COLUMN } from "../../components/page";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { bringIntoView, cardFoot } from "../../lib/scroll-into-view";
import { nextFrame } from "../../lib/timers";
import { cn } from "../../lib/utils";
import { useLitCard } from "../../store/lit-card";
import { StatusLine } from "./StatusLine";

/** R5's sentence for what stops Atlas, with its count. */
export const stoppedOn = (n: number) => `Atlas is stopped on ${n} ${n === 1 ? "thing" : "things"}.`;

export function FullBox({
  waiting,
  working,
  jobLine,
  onShow,
  onBeside,
  children,
}: {
  /** How many cards in this chat wait on the user. */
  waiting: number;
  /** Atlas is at work in this chat. */
  working: boolean;
  jobLine: string | null;
  /** Leaves Full: the chat shows again. */
  onShow: () => void;
  /** Escape: back to beside. */
  onBeside: () => void;
  /** The box. */
  children: ReactNode;
}) {
  const lit = useLitCard();
  const row = useRef<HTMLDivElement>(null);
  const show = () => {
    onShow();
    // R20: the waiting card is lit and brought into view once the chat is drawn again.
    nextFrame(() => {
      const card = [...document.querySelectorAll<HTMLElement>("[data-card]")].find(
        (element) => element.getAttribute("data-card") === lit,
      );
      if (card) bringIntoView(card, { smooth: true, foot: cardFoot(card) });
    });
  };
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.isComposing || event.defaultPrevented) return;
      if (document.activeElement instanceof HTMLIFrameElement) return;
      event.preventDefault();
      onBeside();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onBeside]);
  return (
    <div data-full-box="" className="flex flex-none flex-col pt-3 [&_form]:mb-3">
      <div className={cn(READ_COLUMN, "flex flex-col gap-2 empty:hidden")}>
        {working && (
          <div className="px-1">
            <StatusLine line={jobLine} note={null} />
          </div>
        )}
        {waiting > 0 && (
          <div
            ref={row}
            role="group"
            tabIndex={0}
            data-acts-on-return=""
            aria-label={stoppedOn(waiting)}
            onKeyDown={(event) => {
              if (event.key !== "Enter" || event.target !== event.currentTarget) return;
              event.preventDefault();
              show();
            }}
            className="raise flex h-11 items-center gap-2 px-3 text-body text-ink"
          >
            <Icon name="pause" size="xs" />
            <span className="min-w-0 flex-1 truncate">{stoppedOn(waiting)}</span>
            <Button variant="ghost" size="sm" onClick={show}>
              Show
            </Button>
          </div>
        )}
      </div>
      {children}
    </div>
  );
}
