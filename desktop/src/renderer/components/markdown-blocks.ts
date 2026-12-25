// Draws a reply's markdown while it streams, reading only its end again: the blocks before it are
// kept as they were drawn. The page is what the whole text draws, down to React's keys, so the
// finished reply is drawn from the whole text without replacing anything on the page.
import { createElement, Fragment, isValidElement, type ReactNode } from "react";
import ReactMarkdown, { type Options } from "react-markdown";

interface Block {
  type: string;
  children?: Block[];
  position?: { start: { offset?: number }; end: { offset?: number } };
}

// The parser drops a byte-order mark that starts its text, and only there.
const NOT_APART = /^(?:\uFEFF|(?:[-+*]|\d+[.)])\s)/;
const AFTER_BLANK_LINE = /\n[ \t]*\r?\n$/;

/** Whether a block is one that can't be read apart from the rest: a link's or a footnote's
 * definition changes words anywhere in the reply, and what follows indented code is read by what
 * came before it. */
const needsWhole = (block: Block, text: string): boolean =>
  block.type === "definition" ||
  block.type === "footnoteDefinition" ||
  (block.type === "code" && !/[`~]/.test(text[block.position?.start.offset ?? 0] ?? "")) ||
  (block.children?.some((child) => needsWhole(child, text)) ?? false);

/** Where the last block that surely stands apart from the ones before it starts: after a blank
 * line, not indented and no list item, its first line whole and followed by another. */
function lastCut(blocks: readonly Block[], text: string): number {
  const lastLine = text.lastIndexOf("\n");
  for (let index = blocks.length - 1; index > 0; index -= 1) {
    const start = blocks[index]?.position?.start.offset ?? 0;
    const lineEnd = text.indexOf("\n", start);
    if (lineEnd === -1 || lineEnd >= lastLine) continue;
    const gap = text.slice(blocks[index - 1]?.position?.end.offset, start);
    if (AFTER_BLANK_LINE.test(gap) && !NOT_APART.test(text.slice(start, lineEnd + 1))) return start;
  }
  return 0;
}

function read(text: string, options: Options): { nodes: readonly ReactNode[]; blocks: Block[] } {
  let blocks: Block[] = [];
  const see = () => (tree: Block) => {
    blocks = tree.children ?? [];
  };
  const remarkPlugins = [...(options.remarkPlugins ?? []), see];
  const drawn = ReactMarkdown({ ...options, remarkPlugins, children: text });
  const children = isValidElement<{ children?: ReactNode }>(drawn) ? drawn.props.children : null;
  const nodes: readonly ReactNode[] = Array.isArray(children) ? children : [children ?? []].flat();
  return { nodes, blocks };
}

/** One reply's drawing, called with all its text each time. */
export function replyDrawing(): (text: string, options: Options, streaming: boolean) => ReactNode {
  let kept: ReactNode[] = [];
  let keptLength = 0;
  // The kept text and the line after it, which settled where it ends.
  let settled = "";
  let components: Options["components"];
  let whole = false;

  // react-markdown's keys count each tag from the start of its text: `p-1`, `p-2`.
  const after = (nodes: readonly ReactNode[]) => {
    const drawn = new Map<string, number>();
    for (const node of kept) {
      const tag = isValidElement(node) && node.key?.split("-")[0];
      if (tag) drawn.set(tag, (drawn.get(tag) ?? 0) + 1);
    }
    return nodes.map((node) => {
      if (!isValidElement<Record<string, unknown>>(node) || !node.key) return node;
      const [tag = "", count] = node.key.split("-");
      const key = `${tag}-${(drawn.get(tag) ?? 0) + Number(count)}`;
      return createElement(node.type, { ...node.props, key });
    });
  };

  return (text, options, streaming) => {
    if (!streaming || whole) return ReactMarkdown({ ...options, children: text });
    if (!text.startsWith(settled) || options.components !== components) {
      kept = [];
      keptLength = 0;
      settled = "";
      ({ components } = options);
    }
    const rest = text.slice(keptLength);
    let end = read(rest, options);
    if (end.blocks.some((block) => needsWhole(block, rest))) {
      whole = true;
      return ReactMarkdown({ ...options, children: text });
    }
    const cut = lastCut(end.blocks, rest);
    if (cut) {
      const done = read(rest.slice(0, cut), options);
      kept = [...kept, ...after(done.nodes), "\n"];
      keptLength += cut;
      settled = text.slice(0, text.indexOf("\n", keptLength) + 1);
      end = read(rest.slice(cut), options);
    }
    return createElement(Fragment, null, ...kept, ...after(end.nodes));
  };
}
