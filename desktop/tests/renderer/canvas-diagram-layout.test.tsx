// The kit's diagram layout, at the size a Canvas over a big export draws: a flow of every step
// (src/canvas/kit/diagrams.tsx).
import { expect, it } from "vitest";
import { computeDAGLayout } from "../../src/canvas/kit/diagrams";

it("lays out a 2,000-step chain in well under a second", () => {
  const nodes = Array.from({ length: 2_000 }, (_, index) => ({ id: `n${index}` }));
  // Listed last to first, the order that makes ranking take a pass per step.
  const edges = nodes
    .slice(1)
    .map((node, index) => ({ from: `n${index}`, to: node.id }))
    .reverse();

  const started = performance.now();
  const layout = computeDAGLayout({ nodes, edges });

  expect(performance.now() - started).toBeLessThan(1_000);
  expect(layout.ranks).toHaveLength(2_000);
  expect(layout.nodes.at(-1)).toMatchObject({ id: "n1999", rank: 1999, order: 0 });
});

it("lays out a small flow with a loop as before: each rank in its parents' order", () => {
  const layout = computeDAGLayout({
    nodes: [{ id: "lead" }, { id: "call" }, { id: "demo" }, { id: "won" }, { id: "lost" }],
    edges: [
      { from: "lead", to: "call" },
      { from: "lead", to: "demo" },
      { from: "demo", to: "won" },
      { from: "call", to: "lost" },
      { from: "lost", to: "lead" },
    ],
  });

  expect(layout.nodes.map(({ id, rank, order, x, y }) => [id, rank, order, x, y])).toEqual([
    ["lead", 0, 0, 160, 30],
    ["call", 1, 0, 78, 122],
    ["demo", 1, 1, 242, 122],
    ["lost", 2, 0, 78, 214],
    ["won", 2, 1, 242, 214],
  ]);
  expect(layout.edges.map((edge) => edge.isBackEdge)).toEqual([false, false, false, false, true]);
  expect([layout.width, layout.height]).toEqual([320, 244]);
});
