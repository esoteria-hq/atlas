// Atlas's own Canvas on Make's opened piece.
import { act, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { useCanvasHost } from "../../src/renderer/app/files/canvas-host";
import { openPiece } from "../../src/renderer/app/make";
import { SAY_WHAT_TO_CHANGE } from "../../src/renderer/app/views/view-words";
import { type Navigator, useNavigator } from "../../src/renderer/store/nav";
import { FakeEngine } from "./fake-engine";
import { openMake, publish, tiles } from "./make-world";

const navRef = vi.hoisted(() => ({ nav: null as Navigator | null }));
vi.mock("../../src/renderer/app/make/MakeBox", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../src/renderer/app/make/MakeBox")>();
  return {
    ...actual,
    MakeBox: (props: Parameters<typeof actual.MakeBox>[0]) => {
      navRef.nav = useNavigator();
      return <actual.MakeBox {...props} />;
    },
  };
});

vi.mock("../../src/renderer/app/files/CanvasFrame", () => ({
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

it("opens a Canvas piece in Make when deep-linked by a version's file.id as well as of:canvasId", async () => {
  navRef.nav = null;
  const engine = new FakeEngine();
  engine.seed("canvas-chat", [["rep", "Chart the pipeline"]], "Pipeline chart");
  publish(engine, {
    id: "canvas-file-v1",
    name: "Pipeline.canvas.tsx",
    kind: "canvas",
    version_of: "canvas-q4",
    session_id: "canvas-chat",
  });
  const { user } = await openMake(engine);
  expect(navRef.nav).not.toBeNull();

  act(() => {
    openPiece(navRef.nav as Navigator, "canvas-file-v1");
  });

  await screen.findByRole("heading", { level: 1, name: "Pipeline" });
  expect(document.querySelector('[data-piece-open="of:canvas-q4"]')).not.toBeNull();

  await user.click(screen.getByRole("button", { name: "Close" }));
  await waitFor(() =>
    expect(document.activeElement).toBe(document.querySelector('[data-piece="of:canvas-q4"]')),
  );
});
