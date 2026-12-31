// Home's row: what waits, what is next and what came in, side by side. The hand
// takes hold of it and throws it, a wheel and the arrows move it, and it comes to rest with a leaf
// at its start. What a leaf opens stands over the row, in the middle of the page.
import { type KeyboardEvent, type ReactNode, useRef } from "react";
import { inField } from "../../components/open-layer";
import { useToastFloor } from "../../components/toast";
import { useRovingList } from "../../components/use-roving-list";
import { useStepBack } from "../../components/step-back";
import { OPENED, putAway, SEAT, useRowHand } from "../../components/row-hand";
import { $comingBackTo } from "../shell/keep-place";
import { InRow } from "./home-leaf";
import "./home.css";

export function HomeLane({ hidden, children }: { hidden: boolean; children: ReactNode }) {
  const lane = useRef<HTMLDivElement | null>(null);
  const floor = useRef<HTMLSpanElement>(null);
  const { ref, onKeyDown, onFocus } = useRovingList<HTMLDivElement>({
    fromRest: true,
    inPageOrder: true,
  });
  const attach = useRef(ref);
  useRowHand(lane, $comingBackTo.get() !== null);
  useStepBack(lane);
  useToastFloor(floor);
  return (
    <>
      <span ref={floor} hidden={hidden} aria-hidden="true" className="home-floor" />
      <div
        ref={(node) => {
          lane.current = node;
          const leave = attach.current(node);
          return () => {
            lane.current = null;
            leave?.();
          };
        }}
        hidden={hidden}
        data-home-row=""
        className="home-row"
        onKeyDown={(event) => {
          walkAcross(event);
          if (!event.defaultPrevented) onKeyDown(event);
        }}
        onFocus={onFocus}
      >
        <InRow value>{children}</InRow>
      </div>
    </>
  );
}

const stopOf = (seat: Element | undefined) =>
  seat instanceof HTMLButtonElement
    ? seat
    : (seat?.querySelector<HTMLElement>(".home-leaf-key, :scope > button") ?? null);

/** Left and right go from leaf to leaf, and from an open card on to the next thing, opening it
 * where it opens here. */
function walkAcross(event: KeyboardEvent<HTMLElement>): void {
  const by = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
  const at = event.target;
  if (!by || event.defaultPrevented || !(at instanceof Element) || inField(at)) return;
  if (event.metaKey || event.ctrlKey || event.altKey) return;
  const card = event.currentTarget.querySelector(OPENED);
  if (
    card?.contains(at) &&
    at.closest('[role="tablist"], [role="radiogroup"], [role="slider"], [role="menu"]')
  )
    return;
  const seats = [...event.currentTarget.querySelectorAll(SEAT)].filter(
    (seat) => !seat.parentElement?.closest(OPENED),
  );
  const here = seats.findIndex((seat) => seat.contains(at));
  const stop = stopOf(seats[here + by]);
  if (here < 0 || !stop) return;
  event.preventDefault();
  if (card) putAway();
  stop.focus({ preventScroll: true });
  if (card && (stop.hasAttribute("aria-expanded") || stop.dataset.needRow)) stop.click();
}
