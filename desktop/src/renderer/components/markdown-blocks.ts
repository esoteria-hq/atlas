// Cuts a reply's markdown between its top-level blocks while it streams, so each block already
// written is drawn once. The cuts are the markdown parser's own.
import remarkGfm from "remark-gfm";
import remarkParse from "remark-parse";
import { unified } from "unified";
import { mathRemarkPlugin } from "../lib/markdown-math";

const parser = unified().use(remarkParse).use([remarkGfm, mathRemarkPlugin]);

// A link's or a footnote's definition is read by words anywhere in the text. This also takes some
// lines that aren't one, which costs only speed.
const DEFINITION = /^[ \t>*+\-\d.)]*\[(?:[^[\]\\]|\\[^])+\]:/m;
// A line after a blank one, up to where nothing typed after can make it the list item it isn't yet
// ("2" may still become "2. Next").
const OPENING = /\n[ \t]*\r?\n(?=([ \t]*(?:[-+*][^\n]|\d+[.)][^\n]|\d+[^\d.)\n]|[^\s\d\-+*])))/g;
const LIST_GOES_ON = /^(?:[ \t]|(?:[-+*]|\d+[.)])[ \t\r])/;
const FENCE_CLOSES = /^[ \t]*[`~$]+[ \t]*\r?\n/m;
const BLANK_LINE = /\n[ \t]*\r?\n[ \t]*$/;

type Block = ReturnType<typeof parser.parse>["children"][number];

const isIndentedCode = (block: Block, source: string) =>
  block.type === "code" && !/[`~]/.test(source[block.position?.start.offset ?? 0] ?? "");

/** Whether a block ends in indented code. How the parser reads a list just after it depends on what
 * came before the code, so no cut is made on either side. */
function endsInIndentedCode(block: Block, source: string): boolean {
  let last: Block = block;
  while ("children" in last) {
    const inner = last.children.at(-1);
    if (!inner) return false;
    last = inner as Block;
  }
  return isIndentedCode(last, source);
}

interface Cut {
  at: number;
  /** The end of the words that settle this cut. */
  settled: number;
}

/** One reply's cutter: its text so far as parts that, drawn one by one, are the whole. It keeps the
 * cuts it found, so each call parses only the last part. Text that never streams is left whole. */
export function blockCutter(): (text: string, streaming: boolean) => string[] {
  let read = "";
  let cuts: Cut[] = [];
  let last: "list" | "fence" | null = null;

  /** Whether the last block surely holds what came after it was read. One long list or code block
   * would otherwise be parsed again at each of its blank lines. */
  const goesOn = (text: string, openings: readonly Cut[]) => {
    if (last === "fence") return !FENCE_CLOSES.test(text.slice(read.length));
    return (
      last === "list" && openings.every((one) => LIST_GOES_ON.test(text.slice(one.at, one.settled)))
    );
  };

  return (text, streaming) => {
    if ((!streaming && !read) || DEFINITION.test(text)) return [text];

    if (!text.startsWith(read)) {
      let same = 0;
      while (read[same] === text[same]) same += 1;
      cuts = cuts.filter((cut) => cut.settled <= same);
      read = text.slice(0, cuts.at(-1)?.settled ?? 0);
      last = null;
    }

    const from = cuts.at(-1)?.at ?? 0;
    const openings = [...text.slice(from).matchAll(OPENING)].map((found) => {
      const line = from + found.index + found[0].length;
      return { at: line, settled: line + (found[1]?.length ?? 0) };
    });
    const unread = openings.filter((one) => one.settled > read.length);
    const newest = unread.at(-1);
    if (newest && !goesOn(text, unread)) {
      read = text.slice(0, newest.settled);
      const source = read.slice(from);
      const starts = new Set<number>();
      let before: Block | null = null;
      for (const block of parser.parse(source).children) {
        const end = before?.position?.end.offset ?? 0;
        const gap = source.slice(end, block.position?.start.offset);
        const apart = before && BLANK_LINE.test(gap) && !endsInIndentedCode(before, source);
        if (apart && !endsInIndentedCode(block, source)) {
          starts.add(from + end + gap.lastIndexOf("\n") + 1);
        }
        before = block;
      }
      if (before?.type === "list") last = "list";
      else if (before?.type === "math") last = "fence";
      else last = before?.type === "code" && !isIndentedCode(before, source) ? "fence" : null;
      cuts = [...cuts, ...openings.filter(({ at }) => starts.has(at))];
    }

    const edges = [0, ...cuts.map(({ at }) => at)];
    return edges.map((at, index) => text.slice(at, edges[index + 1]));
  };
}
