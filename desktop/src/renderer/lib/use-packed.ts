// Leaves of words packed on a lane: each as tall as what it holds, one under another down a column
// and then on into the next. They take only the height they need to all be in view at once, or else
// all there is; a leaf too tall for that runs its words on into columns of its own.
import { type RefObject, useLayoutEffect } from "react";

/** Between two leaves, and between two of one leaf's columns. */
const GAP = 12;
const INNER_GAP = 32;
const STEP = 16;

interface Leaf {
  readonly node: HTMLElement;
  /** Its words, in columns `column` px wide. */
  readonly words: HTMLElement | null;
  readonly column: number;
  /** As it stands with its words in one column. */
  readonly wide: number;
  readonly tall: number;
  /** What of its height isn't words. */
  readonly rest: number;
}

const columnsAt = (leaf: Leaf, height: number): number =>
  leaf.tall <= height || !leaf.words
    ? 1
    : Math.max(1, Math.ceil((leaf.tall - leaf.rest) / Math.max(40, height - leaf.rest)));
const wideAt = (leaf: Leaf, height: number): number =>
  leaf.wide + (columnsAt(leaf, height) - 1) * (leaf.column + INNER_GAP);

/** How wide some leaves are, packed down columns `height` tall. */
export function packedWidth(
  leaves: readonly { wide: number; tall: number }[],
  height: number,
): number {
  let width = 0;
  let column = 0;
  let used = 0;
  for (const { wide, tall } of leaves) {
    const need = Math.min(tall, height);
    if (column > 0 && used + GAP + need <= height) {
      used += GAP + need;
      column = Math.max(column, wide);
      continue;
    }
    if (column > 0) width += column + GAP;
    column = wide;
    used = need;
  }
  return width + column;
}

function measured(node: HTMLElement): Leaf {
  const words = node.querySelector<HTMLElement>("[data-column]");
  const column = Number(words?.dataset.column ?? 0);
  node.style.height = "auto";
  if (words) words.style.width = `${column}px`;
  const tall = node.offsetHeight;
  return {
    node,
    words,
    column,
    wide: node.offsetWidth,
    tall,
    rest: words ? tall - words.offsetHeight : tall,
  };
}

function stand(leaf: Leaf, height: number): void {
  const { node, words, column, tall } = leaf;
  node.style.height = tall > height ? `${height}px` : "auto";
  node.style.gridRowEnd = `span ${Math.min(height, tall + GAP)}`;
  if (!words || tall <= height) return;
  const count = Math.max(1, Math.round((words.scrollWidth + INNER_GAP) / (column + INNER_GAP)));
  words.style.width = `${count * column + (count - 1) * INNER_GAP}px`;
}

/** Packs every `[data-packed]` inside `lane`, which stand side by side in one frame. `within`: as
 * wide as they stand at most, where the frame is tall enough for a second row instead. */
export function usePacked(
  lane: RefObject<HTMLElement | null>,
  within = Number.POSITIVE_INFINITY,
): void {
  useLayoutEffect(() => {
    const root = lane.current;
    const frame = root?.closest<HTMLElement>("[data-walk-lane]");
    if (!root || !frame || typeof ResizeObserver === "undefined") return;
    const sized = new ResizeObserver(() => fit());
    const fit = () => {
      const packs = [...root.querySelectorAll<HTMLElement>("[data-packed]")];
      const [first] = packs;
      if (!first) return;
      for (const pack of packs) pack.style.gridTemplateRows = "";
      const most = Math.floor(Math.min(...packs.map((pack) => pack.clientHeight)));
      if (most < 60) return;
      const held = packs.map((pack) =>
        [...pack.children].filter((one) => one instanceof HTMLElement).map(measured),
      );
      const style = getComputedStyle(frame);
      const wide =
        frame.clientWidth - Number.parseFloat(style.paddingLeft) * 2 - (packs.length - 1) * 40;
      const room = Math.min(wide, within);
      // What stands on the lane and isn't packed keeps its own width.
      const others = [...root.querySelectorAll<HTMLElement>("[data-unpacked]")].reduce(
        (sum, one) => sum + one.offsetWidth + 40,
        0,
      );
      const widthAt = (height: number) =>
        others +
        held.reduce(
          (sum, leaves) =>
            sum +
            packedWidth(
              leaves.map((leaf) => ({ wide: wideAt(leaf, height), tall: leaf.tall })),
              height,
            ),
          0,
        );
      const tallest = Math.max(...held.flat().map((leaf) => leaf.tall));
      let height = most;
      for (let at = Math.min(most, tallest); at < most; at += STEP)
        if (widthAt(at) <= room) {
          height = at;
          break;
        }
      for (const pack of packs) pack.style.gridTemplateRows = `repeat(${height}, 1px)`;
      for (const leaf of held.flat()) stand(leaf, height);
      for (const { words } of held.flat())
        for (const one of words?.children ?? []) sized.observe(one);
    };
    fit();
    sized.observe(frame);
    const changed = new MutationObserver(fit);
    changed.observe(root, { childList: true, subtree: true, characterData: true });
    return () => {
      sized.disconnect();
      changed.disconnect();
    };
  }, [lane, within]);
}
