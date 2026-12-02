// Seen (GLOSSARY): tells the engine which cards were on screen on Needs you, Home and in a chat, a
// row or an open card, once at least half of it (or half the page, for a card taller than that)
// stayed in view for a second while the main window had focus. A card opened from its notice is brought
// into view and focused, so it counts the same way; a notice nobody opened draws no card. Each
// card is told once per window, gathered for a moment and sent together (`card.seen`); the engine
// keeps only the first time, for the Cards log.
import { use, useEffect, useEffectEvent, type RefObject } from "react";
import type { SeenCard } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { oneTimer } from "../lib/timers";
import { EngineContext } from "./engine-context";
import type { Need } from "./needs";

/** How long a card stays half in view, the window focused, before it counts as seen. */
export const SEEN_AFTER_MS = 1000;
/** How long seen cards gather before they go to the engine as one report. */
export const SENT_AFTER_MS = 2000;
/** The most cards one `card.seen` takes (`CardSeenParams`). */
const MOST = 500;
const HALF = 0.5;

const keyOf = (card: SeenCard) => `${card.card}:${card.card_id}`;

/** No cards: what a row that is no card watches. */
export const NOTHING_SEEN: readonly SeenCard[] = [];

/** The cards a Needs you row or open card puts on screen: its approval card, each card of a card
 * group, or the Atlas card of Atlas's own work by its task id. */
export function seenOf(need: Need): readonly SeenCard[] {
  if (need.from === "work") return [{ card_id: need.work.id, card: "atlas" }];
  return (need.group ?? [need.part]).map((part) => ({ card_id: part.card.id, card: "approval" }));
}

/** One window's reports to its engine: each card once, gathered, then sent together. A report the
 * engine didn't take lets its cards be told again. */
class SeenReports {
  private readonly told = new Set<string>();
  private gathered = new Map<string, SeenCard>();
  private readonly timer = oneTimer();

  constructor(private readonly engine: EngineClient) {}

  see(cards: readonly SeenCard[]) {
    for (const card of cards) {
      const key = keyOf(card);
      if (this.told.has(key)) continue;
      this.told.add(key);
      this.gathered.set(key, card);
    }
    if (this.gathered.size > 0 && !this.timer.armed())
      this.timer.start(SENT_AFTER_MS, () => this.send());
  }

  private send() {
    const cards = [...this.gathered.values()];
    this.gathered = new Map();
    for (let at = 0; at < cards.length; at += MOST) {
      const some = cards.slice(at, at + MOST);
      this.engine.once("card.seen", { cards: some }).catch(() => {
        for (const card of some) this.told.delete(keyOf(card));
      });
    }
  }
}

const reports = new WeakMap<EngineClient, SeenReports>();

function reportsOf(engine: EngineClient): SeenReports {
  let found = reports.get(engine);
  if (!found) {
    found = new SeenReports(engine);
    reports.set(engine, found);
  }
  return found;
}

/** Whether at least half of the card is in view, or half the page it scrolls in when the card is
 * taller than that. */
function halfInView(entry: IntersectionObserverEntry): boolean {
  if (!entry.isIntersecting) return false;
  const tall = entry.boundingClientRect.height;
  const page = entry.rootBounds?.height ?? tall;
  return entry.intersectionRect.height >= HALF * Math.min(tall, page) && tall > 0;
}

/** Reports `cards` seen once the element `at` holds (their row or open card) has been half in view
 * for `SEEN_AFTER_MS` in the focused window. No cards, or a row drawn with no engine (a preview):
 * nothing is watched. */
export function useCardSeen(at: RefObject<HTMLElement | null>, cards: readonly SeenCard[]): void {
  const engine = use(EngineContext);
  const watched = engine ? cards.map(keyOf).join(" ") : "";
  const report = useEffectEvent(() => {
    if (engine) reportsOf(engine).see(cards);
  });
  useEffect(() => {
    const node = at.current;
    if (!node || !watched || !globalThis.IntersectionObserver) return;
    const timer = oneTimer();
    let inView = false;
    const look = () => {
      if (!inView || !document.hasFocus()) return timer.cancel();
      if (!timer.armed())
        timer.start(SEEN_AFTER_MS, () => {
          if (inView && document.hasFocus()) report();
        });
    };
    const observer = new IntersectionObserver(
      (entries) => {
        const latest = entries.at(-1);
        inView = !!latest && halfInView(latest);
        look();
      },
      // The page scrolls inside `main`, not the window.
      { root: node.closest("main"), threshold: [0, 0.1, 0.25, HALF, 0.75, 1] },
    );
    observer.observe(node);
    window.addEventListener("focus", look);
    window.addEventListener("blur", look);
    return () => {
      observer.disconnect();
      timer.cancel();
      window.removeEventListener("focus", look);
      window.removeEventListener("blur", look);
    };
  }, [at, watched]);
}
