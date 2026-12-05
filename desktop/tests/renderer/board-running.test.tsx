// The running tile (FIX-SPEC-AREAS 4.2, 7, A-R17): a chat the engine says is this area's is drawn
// only while its job works; when the work ends it is gone, and a document that work wrote opens
// into `Reads`.
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { boardShelves, BoardView } from "../../src/renderer/app/work/board";
import { progressOf, runningTitle } from "../../src/renderer/app/work/board/RunningTile";
import type { BoardReads } from "../../src/renderer/app/work/board";
import { chat, doc, draw, emptyReads, must } from "./board-fixtures";

const view = (reads: BoardReads, arrived = new Set<string>()) => (
  <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={arrived} />
);

describe("the running tile", () => {
  it("is drawn only while its chat's work goes on, with the working orb and no light", () => {
    const reads = emptyReads("marketing", {
      chats: [
        chat("chat-a", { preview: "Write me a LinkedIn ad for the Q1 webinar" }),
        chat("chat-b"),
        chat("chat-c"),
      ],
      working: new Set(["chat-a", "chat-b"]),
    });
    const { container } = draw(view(reads));
    const tiles = [...container.querySelectorAll("[data-board-tile=running]")];
    expect(tiles).toHaveLength(2);
    // A-R17 as amended: the working orb beside its words is the sign; no tile wears a light.
    expect(container.querySelectorAll(".dotlight")).toHaveLength(0);
    expect(screen.getAllByText("Atlas is on it.")).toHaveLength(2);
  });

  it("draws nothing for work going on in a chat that is not this area's", () => {
    const reads = emptyReads("finance", { chats: [], working: new Set(["chat-sales"]) });
    const { container } = draw(view(reads));
    expect(container.querySelector("[data-board-tile=running]")).toBeNull();
  });

  it("is gone when the work ends, and the read it wrote opens into its place", () => {
    const running = chat("chat-a");
    const working = emptyReads("marketing", { chats: [running], working: new Set(["chat-a"]) });
    const { container, redraw } = draw(view(working));
    expect(container.querySelector("[data-board-tile=running]")).not.toBeNull();
    const ended = emptyReads("marketing", {
      chats: [running],
      documents: [doc("d1", { session: "chat-a", area: "marketing" })],
    });
    redraw(view(ended, new Set(["d1"])));
    expect(container.querySelector("[data-board-tile=running]")).toBeNull();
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

  it("draws a done-of-total and the step when the engine sends them, and nothing when absent", () => {
    expect(progressOf({ status: "running" })).toBeNull();
    expect(progressOf({ progress: { done: "12", total: 40 } })).toBeNull();
    const said = progressOf({ progress: { done: 12, total: 40 }, step: "Finding work emails" });
    expect(said).toEqual({ done: 12, total: 40, step: "Finding work emails" });
    const reads = emptyReads("sales", {
      chats: [chat("chat-a"), chat("chat-b")],
      working: new Set(["chat-a", "chat-b"]),
      progress: new Map([["chat-a", must(said)]]),
    });
    const { container } = draw(view(reads));
    const [first, second] = [...container.querySelectorAll("[data-board-tile=running]")];
    expect(first?.querySelector("[data-run-count]")).toHaveTextContent("12 of 40");
    expect(first?.querySelector("[data-run-step]")).toHaveTextContent("Finding work emails");
    expect(second?.querySelector("[data-run-count]")).toBeNull();
    expect(second?.querySelector("[data-run-step]")).toBeNull();
  });
});
