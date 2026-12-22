// The words a drawn picture shows, so the engine can tell a figure or date nobody gave.

/** Runs in the page. One entry a line of text as it is laid out: an SVG text whole, or the block its
 * pieces sit in. What is out of sight or only defined isn't there; words painted on a canvas can't
 * be read back. */
export const WORDS = `(() => {
  const lines = new Map();
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) {
    const node = walk.currentNode;
    const parent = node.parentElement;
    if (!node.textContent.trim() || parent.closest("script,style,defs,symbol,title,desc")) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    const box = range.getBoundingClientRect();
    if (!box.width || box.right < 0 || box.bottom < 0) continue;
    if (box.left > innerWidth || box.top > innerHeight) continue;
    let line = parent.closest("text") ?? parent;
    while (line.tagName !== "text" && line !== document.body && getComputedStyle(line).display.startsWith("inline"))
      line = line.parentElement;
    const placed = parent.tagName === "tspan" && ["x", "y", "dx", "dy"].some((at) => parent.hasAttribute(at));
    lines.set(line, (lines.get(line) ?? "") + (placed ? " " : "") + node.textContent);
  }
  return [...lines.values()].map((words) => words.replace(/\\s+/g, " ").trim().slice(0, 200)).slice(0, 200);
})()`;
