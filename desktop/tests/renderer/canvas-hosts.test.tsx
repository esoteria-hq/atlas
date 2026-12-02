// Atlas's own Canvas on Make's opened piece (FIX-SPEC-R6 S34): it offers Point at a part and hands
// its picks and replies to Make (canvas-default-host.test.tsx has the window's own host).
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { OpenFile } from "../../src/renderer/api/files";
import { useCanvasHost } from "../../src/renderer/app/files/canvas-host";
import { PieceCanvas } from "../../src/renderer/app/files/PieceCanvas";

vi.mock("../../src/renderer/app/files/CanvasFrame", () => ({
  // The frame as the host sees it: what it offers, and what its keys would say.
  CanvasFrame: () => {
    const host = useCanvasHost();
    return (
      <div>
        {host?.pick && (
          <button
            type="button"
            onClick={() =>
              host.pick?.({ file_id: "f", at: "1:2", block: "Chart", row: null, text: "Q4" })
            }
          >
            Point at a part
          </button>
        )}
        <button
          type="button"
          onClick={() => host?.reply("Make it warmer", { fileId: "f", session: "s" })}
        >
          Reply key
        </button>
      </div>
    );
  },
}));

const FILE: OpenFile = {
  id: "f",
  name: "Q4.canvas.tsx",
  kind: "canvas",
  at: "2026-11-12T00:00:00Z",
};

it("on Make's piece offers Point at a part, and hands Make the pick and the reply once each", () => {
  const picks: unknown[] = [];
  const replies: string[] = [];
  render(
    <PieceCanvas
      file={FILE}
      onPick={(at) => picks.push(at)}
      onReply={(text) => replies.push(text)}
    />,
  );
  screen.getByRole("button", { name: "Point at a part" }).click();
  screen.getByRole("button", { name: "Reply key" }).click();
  expect(picks).toEqual([{ file_id: "f", at: "1:2", block: "Chart", row: null, text: "Q4" }]);
  expect(replies).toEqual(["Make it warmer"]);
});
