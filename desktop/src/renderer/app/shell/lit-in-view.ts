// Keeps the lit card in view: scrolled to the page's nearest edge when the light moves to it from
// elsewhere.
import { useStore } from "@nanostores/react";
import { type RefObject, useEffect, useRef } from "react";
import {
  bringIntoView,
  bringLitOnArrival,
  cardFoot,
  wholeInView,
} from "../../lib/scroll-into-view";
import { LIT_CARD } from "../../components/lit-card";
import { type Cancel, nextFrame } from "../../lib/timers";
import { useLitCard } from "../../store/lit-card";
import { useNavigator } from "../../store/nav";
import { $actable, $inView } from "../../store/voice";

export function useLitInView() {
  const lit = useLitCard();
  const asked = useStore($inView);
  const visit = useStore(useNavigator().$nav).visit;
  const before = useRef({ lit, visit });
  const shown = useRef<typeof asked>(null);
  useEffect(() => {
    const was = before.current;
    before.current = { lit: was.visit === visit ? lit : null, visit };
    if (!lit || !asked) return;
    if (lit !== asked.card) {
      const fell =
        was.visit === visit && was.lit === asked.card && !$actable.get().includes(asked.card);
      if (fell) $inView.set({ card: lit, by: "window" });
      return;
    }
    if (asked === shown.current) return;
    const card = [...document.querySelectorAll("[data-card]")].find(
      (element) => element.getAttribute("data-card") === lit,
    );
    if (!card) return;
    shown.current = asked;
    if (card instanceof HTMLElement) bringIntoView(card, { smooth: true, foot: cardFoot(card) });
  }, [lit, asked, visit]);
}

const frameOf = (id: string) =>
  [...document.querySelectorAll<HTMLElement>("[data-card]")].find(
    (element) => element.getAttribute("data-card") === id,
  );

/** Whether the lit card's main key shows whole in the window; true when nothing can be measured. */
export function mainKeyInView(id: string): boolean {
  const frame = frameOf(id);
  if (!frame) return true;
  return wholeInView(frame.querySelector<HTMLElement>("[data-main-key]") ?? frame);
}

export function useChatArrivesLit(
  log: RefObject<HTMLElement | null>,
  {
    arrival,
    lit,
    opening,
    long,
  }: { arrival: string; lit: string; opening: boolean; long: boolean },
): void {
  const done = useRef<string | null>(null);
  useEffect(() => {
    if (done.current === arrival || opening) return;
    if (long || !lit) {
      done.current = arrival;
      return;
    }
    let second: Cancel = () => undefined;
    const first = nextFrame(() => {
      second = nextFrame(() => {
        const frame = log.current?.querySelector<HTMLElement>(LIT_CARD);
        if (!frame || done.current === arrival) return;
        done.current = arrival;
        bringLitOnArrival(frame);
      });
    });
    return () => {
      first();
      second();
    };
  }, [log, arrival, lit, opening, long]);
}
