// Says where Atlas stands over the page as its sun (store/sun.ts), and draws nothing itself: over
// Home by the hour its clock says, over any other page beside its title, clear of its keys. From
// one page to the next they glide.
import { type RefObject, useEffect, useRef } from "react";
import { prefersReducedMotion } from "../../lib/reduced-motion";
import { type Cancel, every, nextFrame } from "../../lib/timers";
import { $hourOff, hourNow } from "../../store/hour-off";
import type { Stand } from "../../store/open-sky";
import { $sun } from "../../store/sun";
import { $windowShown } from "../../store/window-visibility";
import { HEAD_WORDS, lowAt, nightAt, sunAt, sunOverHead, sunOverHome, viewAt } from "./sun-path";

const GLIDE_MS = 760;
const MINUTE = 60_000;
/** How long a page may take to bring its title, and how often it is looked for. */
const TITLE_WAIT_MS = 2_500;
const LOOKS_MS = 180;

const glide = (t: number) => (t < 0.5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2);
const mix = (a: number, b: number, t: number) => a + (b - a) * t;

/** How far down the sheet the middle of Home's hour is, null where there is none. */
function clockIn(sheet: HTMLElement): number | null {
  const at = sheet.querySelector("[data-home] [data-clock]")?.getBoundingClientRect();
  return at?.height ? at.top + at.height / 2 - sheet.getBoundingClientRect().top : null;
}

/** Where the page's title ends, and where its own keys start beside it, in the sheet's pixels. */
function headOf(sheet: HTMLElement): { title: number; keys: number } {
  const box = sheet.getBoundingClientRect();
  const range = document.createRange();
  let title = 0;
  for (const line of sheet.querySelectorAll<HTMLElement>("main h1, main [data-page-line]")) {
    if (line.getBoundingClientRect().top - box.top > HEAD_WORDS) continue;
    // Its words, not the box they are in, which runs the page's width.
    const words = document.createTreeWalker(line, NodeFilter.SHOW_TEXT);
    while (words.nextNode()) {
      range.selectNodeContents(words.currentNode);
      title = Math.max(title, range.getBoundingClientRect().right - box.left);
    }
  }
  let keys = box.width;
  for (const key of sheet.querySelectorAll("main button, main a")) {
    const at = key.getBoundingClientRect();
    const beside = at.width > 0 && at.top - box.top < 100 && at.bottom - box.top > 40;
    if (beside && at.left - box.left > title) keys = Math.min(keys, at.left - box.left);
  }
  return { title, keys };
}

export function SunWay({
  stand,
  scroller,
}: {
  stand: Stand;
  /** The page's own scrolling: its words are looked for again as it changes. */
  scroller?: RefObject<HTMLElement | null>;
}) {
  const mark = useRef<HTMLElement>(null);
  const want = useRef(stand);
  const kick = useRef<() => void>(() => undefined);

  useEffect(() => {
    const sheet = mark.current?.parentElement;
    if (!sheet) return;
    let from: { x: number; y: number; near: number } | null = null;
    let went = 0;
    let arrived = performance.now();
    let looked = 0;
    let head = { title: 0, keys: Number.POSITIVE_INFINITY };
    let clock: number | null = null;
    let frame: Cancel | null = null;

    const goal = () => {
      const { width, height } = sheet.getBoundingClientRect();
      const sun = sunAt(hourNow());
      const whole = want.current === "home" || want.current === "middle";
      const at = whole
        ? sunOverHome(sun, viewAt(want.current, width, height, clock))
        : sunOverHead(sun, { width, ...head });
      return { ...at, near: whole ? 1 : 0 };
    };
    const tick = () => {
      frame = null;
      // A page not laid out yet has nowhere to stand over; its size brings this back.
      if (!sheet.clientWidth) return;
      const now = performance.now();
      const waits = now - arrived < TITLE_WAIT_MS;
      if (now - looked > LOOKS_MS) {
        looked = now;
        head = headOf(sheet);
        clock = clockIn(sheet);
      }
      const to = goal();
      const t = !from || prefersReducedMotion() ? 1 : Math.min(1, (now - went) / GLIDE_MS);
      const much = glide(t);
      const x = from ? mix(from.x, to.x, much) : to.x;
      const y = from ? mix(from.y, to.y, much) : to.y;
      const near = from ? mix(from.near, to.near, much) : to.near;
      const hour = hourNow();
      const night = nightAt(hour);
      const was = $sun.get();
      const moves = !was || Math.abs(was.x - x) + Math.abs(was.y - y) > 0.2;
      if (moves || was.near !== near || was.night !== night)
        $sun.set({ x, y, near, night, low: lowAt(hour) });
      if (t >= 1) from = null;
      if (from || waits) next();
    };
    const next = () => {
      if (!frame) frame = nextFrame(tick);
    };
    /** From where they are to wherever they belong now. */
    const go = () => {
      const was = $sun.get();
      from = was && { x: was.x, y: was.y, near: was.near };
      went = performance.now();
      next();
    };
    kick.current = () => {
      arrived = performance.now();
      looked = 0;
      go();
    };
    tick();
    const sized = new ResizeObserver(next);
    sized.observe(sheet);
    const page = scroller?.current;
    page?.addEventListener("scroll", next, { passive: true });
    const stops = [
      $hourOff.listen(next),
      $windowShown.listen(next),
      every(MINUTE, () => {
        if (!document.hidden) next();
      }),
    ];
    return () => {
      frame?.();
      sized.disconnect();
      page?.removeEventListener("scroll", next);
      for (const stop of stops) stop();
      kick.current = () => undefined;
    };
  }, [scroller]);

  useEffect(() => {
    if (want.current === stand) return;
    want.current = stand;
    kick.current();
  }, [stand]);

  return <i ref={mark} hidden data-stand={stand} />;
}
