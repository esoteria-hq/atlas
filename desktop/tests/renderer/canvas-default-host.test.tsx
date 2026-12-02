// A Canvas open anywhere but a chat or Make (FIX-SPEC-R6 S34): the window's default host. No Point
// at a part is offered, and a reply key opens the Canvas's own chat with its words in the box,
// unsent: nothing is sent for the user.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, searchTo } from "./open-main-window";

const MODULE = 'const canvas_1 = require("atlas/canvas");';

afterEach(() => {
  Reflect.deleteProperty(navigator, "userActivation");
});

it("opens the Canvas's own chat with a reply's words in the box, unsent, and offers no Point at a part", async () => {
  const engine = new FakeEngine();
  engine.publishedFiles.set("canvas-v1", {
    id: "canvas-v1",
    task_id: "task",
    session_id: "chat",
    reply_id: null,
    name: "Q4 pipeline.canvas.tsx",
    kind: "canvas",
    media_type: "text/plain",
    size: 900,
    digest: "digest",
    created_at: 1791696600,
  });
  engine.canvases = [
    {
      canvas_id: "c1",
      title: "Q4 pipeline",
      version: 1,
      module: MODULE,
      file_id: "canvas-v1",
      updated_at: 1791696600,
    },
  ];
  engine.stored.store("chat", "rep", "Build me the Q4 pipeline");
  engine.stored.store("chat", "atlas", "Here it is.");
  const { user } = await openMainWindow({ engine });
  await searchTo(user, "What Atlas did");
  await user.click(await screen.findByRole("button", { name: /Q4 pipeline/ }));
  const file = await screen.findByRole("article", { name: "Q4 pipeline.canvas.tsx" });
  const frame = await within(file).findByTitle("Q4 pipeline");
  if (!(frame instanceof HTMLIFrameElement)) throw new Error("no frame");
  expect(within(file).queryByRole("button", { name: "Point at a part" })).toBeNull();

  act(() => {
    frame.focus();
    Object.defineProperty(navigator, "userActivation", {
      configurable: true,
      value: { isActive: true, hasBeenActive: true },
    });
    window.dispatchEvent(
      new MessageEvent("message", {
        data: { atlasCanvas: { kind: "reply", text: "Make the chart weekly" } },
        source: frame.contentWindow,
      }),
    );
  });

  const box = await screen.findByRole("textbox", { name: "Message Atlas" });
  await waitFor(() => expect(box).toHaveValue("Make the chart weekly"));
  expect(engine.requests.some((request) => request.method === "prompt.submit")).toBe(false);
});
