// A routine run's mark (Fable 2026-11-13): plum is Atlas working, never a run's state. Waiting on
// the user is the pause mark, never a dot; a find is a dot in its book's colour when it carries
// money, else ink; nothing new is the faint dot.
import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { RunMark } from "../../src/renderer/app/routines/RunMark";

const mark = (node: Parameters<typeof render>[0]) =>
  render(node).container.querySelector<HTMLElement>("[data-dot]");

it("waits on the user with the pause mark, never a dot", () => {
  const waiting = mark(<RunMark state="waiting" />);
  expect(waiting?.dataset.dot).toBe("waiting");
  expect(waiting?.querySelector('[data-icon="pause"]')).not.toBeNull();
  expect(waiting).not.toHaveClass("rounded-full");
});

it("draws a find with money in its book's colour, and one without in ink", () => {
  expect(mark(<RunMark state="found" book="grow" />)).toHaveClass("rounded-full", "bg-grow");
  expect(mark(<RunMark state="found" book="save" />)).toHaveClass("rounded-full", "bg-save");
  expect(mark(<RunMark state="found" />)).toHaveClass("rounded-full", "bg-ink");
});

it("keeps the faint dot for a run with nothing new, and plum for none of them", () => {
  expect(mark(<RunMark state="quiet" />)).toHaveClass("bg-ink-4");
  for (const node of [
    <RunMark key="w" state="waiting" />,
    <RunMark key="f" state="found" book="grow" />,
    <RunMark key="i" state="found" />,
    <RunMark key="q" state="quiet" />,
  ])
    expect(mark(node)?.outerHTML).not.toMatch(/work/);
});
