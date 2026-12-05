// Keeps the lit card in view (spec "The lit card", scrolling): when the light moves to a card from
// elsewhere ("next" said or clicked, a row on Home, Open in Approvals), a verb said lands on it, or
// the light falls from such a card that went (decided, put aside) to the next one on the same page,
// that card is scrolled to the page's nearest edge, at once when the rep's system asks for less
// motion. A card lit by the rep's pointer or focus is where they are already, and a page that opens
// on its lit card stays put.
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
    // The page that renders as the rep moves still holds the last page's cards: none is lit here.
    before.current = { lit: was.visit === visit ? lit : null, visit };
    if (!lit || !asked) return;
    if (lit !== asked.card) {
      const fell =
        was.visit === visit && was.lit === asked.card && !$actable.get().includes(asked.card);
      // The window's own move: it scrolls the card into view, and opens nothing (R40).
      if (fell) $inView.set({ card: lit, by: "window" });
      return;
    }
    if (asked === shown.current) return;
    // Each card's outermost element carries its id (ApprovalCardView, ProposalCard).
    const card = [...document.querySelectorAll("[data-card]")].find(
      (element) => element.getAttribute("data-card") === lit,
    );
    if (!card) return;
    shown.current = asked;
    // The shared least move (R121): clear of a pinned label, smooth, instant under Reduce Motion.
    if (card instanceof HTMLElement) bringIntoView(card, { smooth: true, foot: cardFoot(card) });
  }, [lit, asked, visit]);
}

/** The frame of card `id` on screen (each card's outermost element carries `data-card`). */
const frameOf = (id: string) =>
  [...document.querySelectorAll<HTMLElement>("[data-card]")].find(
    (element) => element.getAttribute("data-card") === id,
  );

/** R205: whether the lit card `id`'s main key shows whole in the window, so a spoken verb may act
 * on it; a card with no main key drawn is judged by its frame. True when the card draws no frame
 * this window can measure (nothing on screen to judge). */
export function mainKeyInView(id: string): boolean {
  const frame = frameOf(id);
  if (!frame) return true;
  return wholeInView(frame.querySelector<HTMLElement>("[data-main-key]") ?? frame);
}

/** R205 (WALK-B1, W1): a chat arrives with its lit card in view. Once per arrival (`arrival`, the
 * chat and the visit), the first time its history has loaded with a waiting thing lit (`lit`), the
 * lit frame in `log` is brought where `arrivalTarget` says, once its layout has settled (the
 * second frame). A chat whose history loads with nothing lit has arrived: a card that comes later
 * is not an arrival. A long chat follows its own end (LongChat.tsx) and is left to it. */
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
