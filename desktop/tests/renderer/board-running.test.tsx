// `Under way` (FIX-SPEC-AREAS 4.2, 7, A-R17; the Work redesign): a chat the engine says is this
// area's is drawn only while its job works, as a thin plum bar with `Atlas is on it` and never a
// light; when the work ends it is gone, and a document that work wrote opens into `Reads`.
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { boardShelves, BoardView, UnderWay } from "../../src/renderer/app/work/board";
import { progressOf, runningTitle } from "../../src/renderer/app/work/board/RunningBar";
import type { BoardReads } from "../../src/renderer/app/work/board";
import { chat, doc, draw, emptyReads, must } from "./board-fixtures";

const underWay = (reads: BoardReads) => (
  <UnderWay running={boardShelves(reads).underWay} progress={reads.progress} />
);
const board = (reads: BoardReads, arrived = new Set<string>()) => (
  <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={arrived} />
);
const bars = (container: HTMLElement) => [
  ...container.querySelectorAll<HTMLElement>("[data-work-running]"),
];

describe("Under way", () => {
  it("is drawn only while its chat's work goes on, a plum bar and its words, with no light", () => {
    const reads = emptyReads("marketing", {
      chats: [
        chat("chat-a", { preview: "Write me a LinkedIn ad for the Q1 webinar" }),
        chat("chat-b"),
        chat("chat-c"),
      ],
      working: new Set(["chat-a", "chat-b"]),
    });
    const { container } = draw(underWay(reads));
    expect(bars(container)).toHaveLength(2);
    expect(container.querySelectorAll(".dotlight")).toHaveLength(0);
    expect(screen.getAllByText("Atlas is on it")).toHaveLength(2);
    for (const bar of bars(container)) {
      const progress = must(bar.querySelector("[role=progressbar]"));
      expect(progress).toHaveAccessibleName("Atlas is on it");
      expect(progress.firstElementChild).toHaveClass("bg-work");
    }
  });

  it("is never a shelf of the board", () => {
    const reads = emptyReads("marketing", {
      chats: [chat("chat-a")],
      working: new Set(["chat-a"]),
    });
    const { container } = draw(board(reads));
    expect(container.querySelector("[data-shelf=underWay]")).toBeNull();
    expect(bars(container)).toHaveLength(0);
  });

  it("draws nothing for work going on in a chat that is not this area's", () => {
    const reads = emptyReads("finance", { chats: [], working: new Set(["chat-sales"]) });
    const { container } = draw(underWay(reads));
    expect(bars(container)).toHaveLength(0);
  });

  it("is gone when the work ends, and the read it wrote opens into its place", () => {
    const running = chat("chat-a");
    const working = emptyReads("marketing", { chats: [running], working: new Set(["chat-a"]) });
    const { container, redraw } = draw(underWay(working));
    expect(bars(container)).toHaveLength(1);
    const ended = emptyReads("marketing", {
      chats: [running],
      documents: [doc("d1", { session: "chat-a", area: "marketing" })],
    });
    redraw(
      <>
        {underWay(ended)}
        {board(ended, new Set(["d1"]))}
      </>,
    );
    expect(bars(container)).toHaveLength(0);
    expect(container.querySelector("[data-board-tile=read]")).toHaveAttribute("data-arrived");
  });

  it("is named by its chat's name, else its first message", () => {
    expect(runningTitle(chat("a", { title: "RevOps heads in New York" }))).toBe(
      "RevOps heads in New York",
    );
    expect(runningTitle(chat("b", { preview: "Find me every RevOps head at a Series B…" }))).toBe(
      "Find me every RevOps head at a Series B…",
    );
  });

  it("fills its bar by the done-of-total and says the step when the engine sends them, else breathes", () => {
    expect(progressOf({ status: "running" })).toBeNull();
    expect(progressOf({ progress: { done: "12", total: 40 } })).toBeNull();
    const said = progressOf({ progress: { done: 12, total: 40 }, step: "Finding work emails" });
    expect(said).toEqual({ done: 12, total: 40, step: "Finding work emails" });
    const reads = emptyReads("sales", {
      chats: [chat("chat-a"), chat("chat-b")],
      working: new Set(["chat-a", "chat-b"]),
      progress: new Map([["chat-a", must(said)]]),
    });
    const { container } = draw(underWay(reads));
    const [first, second] = bars(container);
    expect(first?.querySelector("[data-run-count]")).toHaveTextContent("12 of 40");
    expect(first?.querySelector("[data-run-step]")).toHaveTextContent("Finding work emails");
    const counted = must(first?.querySelector("[role=progressbar]"));
    expect(counted).toHaveAttribute("aria-valuenow", "12");
    expect(counted).toHaveAttribute("aria-valuemax", "40");
    expect(second?.querySelector("[data-run-count]")).toBeNull();
    expect(second?.querySelector("[data-run-step]")).toBeNull();
    const unknown = must(second?.querySelector("[role=progressbar]"));
    expect(unknown).not.toHaveAttribute("aria-valuenow");
    expect(unknown.firstElementChild).toHaveClass("animate-skeleton", "motion-reduce:animate-none");
  });
});
