// Words with room for only a line or two: cut after a whole word, never in one, and whole on hover.
import { useLayoutEffect, useRef, useState } from "react";
import { cn } from "../lib/utils";

const CLAMP = { 1: "block truncate", 2: "line-clamp-2" } as const;
/** What a word leaves hanging where the ones after it are cut. */
const HANGS = /[\s,;:.\u2013\u2014-]+$/;

/** How wide the mark at the end of a cut is, in each font it has been asked in. */
const MARKS = new Map<string, number>();
function markWidth(node: HTMLElement): number {
  const { font, fontSize } = getComputedStyle(node);
  const known = MARKS.get(font);
  if (known !== undefined) return known;
  const pen = document.createElement("canvas").getContext("2d");
  if (pen) pen.font = font;
  const wide = pen?.measureText("\u2026").width || Number.parseFloat(fontSize) || 14;
  MARKS.set(font, wide);
  return wide;
}

/** How much of `text`, laid out whole in `node`, fits in its first lines with the mark of a
 * cut after it. It is only read off the page, word by word: writing to the page to try each guess
 * would have the whole of it worked out again every time. Null where that can't be told. */
function readCut(node: HTMLElement, text: string, lines: number): string | null {
  const letters = node.firstChild;
  if (!letters || node.textContent !== text) return null;
  // A hair under, so part of a pixel never lets on a word the box has no room for.
  const edge = node.getBoundingClientRect().left + node.clientWidth - 1;
  const room = edge - markWidth(node);
  const at = document.createRange();
  let [line, top, fits] = [0, Number.NEGATIVE_INFINITY, 0];
  let over = false;
  const words = [...text.matchAll(/\S+/g)];
  for (const [i, word] of words.entries()) {
    const end = word.index + word[0].length;
    at.setStart(letters, end - 1);
    at.setEnd(letters, end);
    const box = at.getBoundingClientRect();
    if (box.top > top + 2) {
      line++;
      top = box.top;
    }
    over = line > lines || box.right > edge;
    if (over) break;
    // On the last line the mark needs room of its own.
    if (line < lines || box.right <= room) fits = i + 1;
  }
  if (!over) return null;
  const kept = words.slice(0, Math.max(1, fits)).map(([word]) => word);
  return `${kept.join(" ").replace(HANGS, "")}\u2026`;
}

/** The same for a box that shows less than all of `text`: read off a copy that has the whole. */
function fitting(node: HTMLElement, text: string, lines: number): string {
  const read = readCut(node, text, lines);
  if (read !== null || node.textContent === text) return read ?? text;
  const copy = node.cloneNode(false);
  if (!(copy instanceof HTMLElement)) return text;
  copy.removeAttribute("title");
  copy.removeAttribute("data-content");
  copy.ariaHidden = "true";
  copy.textContent = text;
  Object.assign(copy.style, {
    position: "absolute",
    visibility: "hidden",
    width: `${node.clientWidth}px`,
  });
  node.after(copy);
  const cut = readCut(copy, text, lines) ?? text;
  copy.remove();
  return cut;
}

/** Not for words a yes is given to, which are never cut without a way to the rest
 * (`WholeWords`). */
export function CutWords({
  children: text,
  lines = 2,
  className,
}: {
  children: string;
  lines?: 1 | 2;
  className?: string | undefined;
}) {
  const box = useRef<HTMLSpanElement>(null);
  const [cut, setCut] = useState({ of: text, to: text });
  useLayoutEffect(() => {
    const node = box.current;
    if (!node) return;
    let width = -1;
    const fit = () => {
      if (node.clientWidth === width) return;
      width = node.clientWidth;
      const whole =
        node.textContent === text &&
        node.scrollWidth <= width &&
        node.scrollHeight <= node.clientHeight;
      const to = whole || width === 0 ? text : fitting(node, text, lines);
      setCut((was) => (was.of === text && was.to === to ? was : { of: text, to }));
    };
    fit();
    let gone = false;
    // Measured in the letters they are drawn in, which may still be on their way.
    if (document.fonts?.status === "loading")
      void document.fonts.ready.then(() => {
        width = -1;
        if (!gone) fit();
      });
    const leave = () => {
      gone = true;
    };
    if (typeof ResizeObserver === "undefined") return leave;
    const sized = new ResizeObserver(fit);
    sized.observe(node);
    return () => {
      leave();
      sized.disconnect();
    };
  }, [text, lines]);
  const shown = cut.of === text ? cut.to : text;
  return (
    <span
      ref={box}
      title={shown === text ? undefined : text}
      className={cn(CLAMP[lines], className)}
    >
      {shown}
    </span>
  );
}
