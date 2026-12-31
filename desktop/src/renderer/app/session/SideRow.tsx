// Things of a kind in one reply, side by side. The row keeps the conversation's width and goes
// sideways when it holds more: with two fingers, by the hand pulling it, or by the key at an end.
// Up and down stay the conversation's.
import { type ReactNode, type RefObject, useRef } from "react";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { prefersReducedMotion } from "../../lib/reduced-motion";
import { usePulledRow } from "../../lib/use-pulled-row";
import "./side-row.css";

export function SideRow({
  level = false,
  pulls = true,
  wide = false,
  children,
}: {
  /** Cards, all as tall as the tallest; without it each thing keeps its own height. */
  level?: boolean;
  /** Whether a mouse pulls it; not where its cards hold words to select and fields. */
  pulls?: boolean;
  /** Cards to read: the row runs on to the sheet's edge, as many of them whole as there is room
   * for, and of one more only its icon, never half a sentence. */
  wide?: boolean;
  children: ReactNode;
}) {
  const row = useRef<HTMLDivElement>(null);
  usePulledRow(row, pulls, wide);
  return (
    <div className="side-row-frame" data-wide={wide ? "" : undefined}>
      <div ref={row} data-side-row="" data-level={level ? "" : undefined} className="side-row">
        {children}
      </div>
      <End way={-1} row={row} />
      <End way={1} row={row} />
    </div>
  );
}

function End({ way, row }: { way: 1 | -1; row: RefObject<HTMLDivElement | null> }) {
  return (
    <span
      data-way={way > 0 ? "on" : "back"}
      className={way > 0 ? "side-row-key -right-3" : "side-row-key -left-3"}
    >
      <Button
        size="icon-sm"
        tabIndex={-1}
        aria-label={way > 0 ? "Further along" : "Back along"}
        onClick={() => {
          const node = row.current;
          if (!node) return;
          const first = node.firstElementChild?.getBoundingClientRect().width ?? 200;
          const across = Math.max(1, Math.floor(node.clientWidth / (first + 12)));
          node.scrollBy({
            left: way * across * (first + 12),
            behavior: prefersReducedMotion() ? "auto" : "smooth",
          });
        }}
      >
        <Icon name={way > 0 ? "right" : "left"} size="s" />
      </Button>
    </span>
  );
}
