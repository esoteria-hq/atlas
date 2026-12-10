// Full keeps the box: with the side pane expanded over the page, the chat's box stays under it.
import { type ReactNode, useEffect, useRef } from "react";
import { READ_COLUMN } from "../../components/page";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { bringIntoView, cardFoot } from "../../lib/scroll-into-view";
import { nextFrame } from "../../lib/timers";
import { cn } from "../../lib/utils";
import { useLitCard } from "../../store/lit-card";
import { StatusLine } from "./StatusLine";
import { actsOnReturn } from "../../components/fresh-press-guard";

export const stoppedOn = (n: number) => `Atlas is stopped on ${n} ${n === 1 ? "thing" : "things"}.`;

export function FullBox({
  waiting,
  working,
  stopping = false,
  statusLine,
  statusNote = null,
  onShow,
  onBeside,
  children,
}: {
  waiting: number;
  working: boolean;
  stopping?: boolean;
  statusLine: string | null;
  statusNote?: string | null;
  onShow: () => void;
  onBeside: () => void;
  children: ReactNode;
}) {
  const lit = useLitCard();
  const row = useRef<HTMLDivElement>(null);
  const show = () => {
    onShow();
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
    <div data-full-box="" className="flex flex-none flex-col bg-paper pt-2 [&_form]:mb-2">
      <div className={cn(READ_COLUMN, "flex flex-col gap-2 empty:hidden")}>
        {working && (
          <div className="px-1">
            <StatusLine line={statusLine} note={statusNote} stopping={stopping} />
          </div>
        )}
        {waiting > 0 && (
          <div
            ref={row}
            role="group"
            tabIndex={0}
            {...actsOnReturn}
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
