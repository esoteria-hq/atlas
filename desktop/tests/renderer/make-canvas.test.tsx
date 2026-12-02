// Atlas's own Canvas on Make's opened piece (FIX-SPEC-R6 S34, wired at the join): Point at a part
// pins the part to Make's box, and the next words go to the piece's chat with it as
// `canvas_selection`; the box asks the one `Say what to change`.
import { screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { useCanvasHost } from "../../src/renderer/app/files/canvas-host";
import { SAY_WHAT_TO_CHANGE } from "../../src/renderer/app/views/view-words";
import { FakeEngine } from "./fake-engine";
import { openMake, publish, tiles } from "./make-world";

vi.mock("../../src/renderer/app/files/CanvasFrame", () => ({
  // The frame as its host sees it: what it offers.
  CanvasFrame: () => {
    const host = useCanvasHost();
    return host?.pick ? (
      <button
        type="button"
        onClick={() =>
          host.pick?.({ file_id: "f", at: "1:2", block: "Chart", row: null, text: "Q4" })
        }
      >
        Point at a part
      </button>
    ) : null;
  },
}));

it("pins a pointed-at part to Make's box and sends it with the next words", async () => {
  const engine = new FakeEngine();
  engine.seed("canvas-chat", [["rep", "Chart the quarter"]], "Q4 chart");
  publish(engine, { name: "Q4.canvas.tsx", kind: "canvas", session_id: "canvas-chat" });
  const { user } = await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(1));
  await user.click(tiles()[0] as HTMLElement);
  await user.click(await screen.findByRole("button", { name: "Point at a part" }));
  expect(screen.getByText(/About this part of the Canvas: Chart/)).toBeVisible();
  const box = screen.getByRole("textbox", { name: SAY_WHAT_TO_CHANGE });
  await user.type(box, "make it warmer{Enter}");
  await waitFor(() =>
    expect(
      engine.requests.find((request) => request.method === "prompt.submit")?.params,
    ).toMatchObject({
      session_id: "canvas-chat",
      text: "make it warmer",
      canvas_selection: { block: "Chart", text: "Q4" },
    }),
  );
  expect(screen.queryByText(/About this part of the Canvas/)).toBeNull();
});
