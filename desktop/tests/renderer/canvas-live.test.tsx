// A live Canvas in the side pane: it reads its connector sources on open and on Refresh.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { CanvasLiveConsent, CanvasSourceView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, searchTo } from "./open-main-window";

const READ_AT = Date.UTC(2026, 10, 2, 9, 41) / 1000;

function engineWithACanvas(
  sources: CanvasSourceView[],
  liveConsent: CanvasLiveConsent = sources.length > 0 ? "allowed" : "none",
): FakeEngine {
  const engine = new FakeEngine();
  engine.publishedFiles.set("canvas-v1", {
    id: "canvas-v1",
    task_id: "task",
    session_id: "chat",
    reply_id: null,
    name: "Live pipeline.canvas.tsx",
    kind: "canvas",
    media_type: "text/plain",
    size: 900,
    digest: "digest",
    created_at: 1791696600,
  });
  engine.canvases = [
    {
      canvas_id: "c1",
      title: "Live pipeline",
      version: 1,
      module: 'const canvas_1 = require("atlas/canvas");',
      file_id: "canvas-v1",
      updated_at: 1791696600,
      sources,
      live_consent: liveConsent,
    },
  ];
  return engine;
}

const SNAPSHOT: CanvasSourceView = {
  id: "deals",
  kind: "connector",
  value: { open: 0 },
  as_of: null,
  connector: "HubSpot",
};

async function openTheCanvas(engine: FakeEngine) {
  const opened = await openMainWindow({ engine });
  await searchTo(opened.user, "Activity");
  await opened.user.click(await screen.findByRole("button", { name: /Live pipeline/ }));
  const file = await screen.findByRole("article", { name: "Live pipeline.canvas.tsx" });
  return { ...opened, file };
}

it("reads a Canvas's sources as it opens and on Refresh, and hands the values to its frame", async () => {
  const engine = engineWithACanvas([SNAPSHOT]);
  let open = 40;
  engine.canvasRefresh = () => ({
    sources: [{ ...SNAPSHOT, value: { open: ++open }, as_of: READ_AT }],
    refreshed_at: READ_AT,
  });
  const { user, file } = await openTheCanvas(engine);
  const frame = await within(file).findByTitle<HTMLIFrameElement>("Live pipeline");
  const told = vi.spyOn(frame.contentWindow as Window, "postMessage");

  await waitFor(() => expect(engine.calls.filter((m) => m === "canvas.refresh")).toHaveLength(1));
  expect(await within(file).findByText(/^Updated /)).toBeInTheDocument();

  await user.click(within(file).getByRole("button", { name: "Refresh" }));

  await waitFor(() => expect(engine.calls.filter((m) => m === "canvas.refresh")).toHaveLength(2));
  await waitFor(() =>
    expect(told).toHaveBeenCalledWith(
      {
        atlasCanvas: {
          kind: "sources",
          sources: { deals: { value: { open: 42 }, asOf: READ_AT } },
        },
      },
      "*",
    ),
  );
});

it("hands the frame the pictures the Canvas keeps, as data addresses", async () => {
  const engine = engineWithACanvas([]);
  engine.canvases = engine.canvases.map((canvas) => ({
    ...canvas,
    images: [{ name: "chart", media_type: "image/png", digest: "d1" }],
  }));
  engine.canvasImages.set("c1/chart", { media_type: "image/png", data: "iVBORw0KGgo=" });
  const { file } = await openTheCanvas(engine);
  const frame = await within(file).findByTitle<HTMLIFrameElement>("Live pipeline");
  const told = vi.spyOn(frame.contentWindow as Window, "postMessage");
  frame.dispatchEvent(new Event("load"));

  await waitFor(() =>
    expect(told).toHaveBeenCalledWith(
      {
        atlasCanvas: {
          kind: "pictures",
          pictures: { chart: "data:image/png;base64,iVBORw0KGgo=" },
        },
      },
      "*",
    ),
  );
});

it("a Canvas with no sources reads nothing and has no Refresh", async () => {
  const engine = engineWithACanvas([]);
  const { file } = await openTheCanvas(engine);
  await within(file).findByTitle("Live pipeline");

  expect(within(file).queryByRole("button", { name: "Refresh" })).toBeNull();
  expect(engine.calls).not.toContain("canvas.refresh");
});

it("asks before reading live connector data and reads only after Allow live data", async () => {
  const engine = engineWithACanvas([SNAPSHOT], "needed");
  engine.canvasRefresh = () => ({
    sources: [{ ...SNAPSHOT, value: { open: 41 }, as_of: READ_AT }],
    refreshed_at: READ_AT,
  });
  const { user, file } = await openTheCanvas(engine);
  const frame = await within(file).findByTitle<HTMLIFrameElement>("Live pipeline");
  const told = vi.spyOn(frame.contentWindow as Window, "postMessage");

  expect(
    within(file).getByText("This page wants to read live data from HubSpot"),
  ).toBeInTheDocument();
  expect(engine.calls).not.toContain("canvas.refresh");
  expect(within(file).queryByRole("button", { name: "Refresh" })).toBeNull();

  await user.click(within(file).getByRole("button", { name: "Allow live data" }));

  await waitFor(() => expect(engine.calls).toContain("canvas.allow_live"));
  expect(engine.calls).not.toContain("canvas.refresh");
  expect(await within(file).findByText(/^Updated /)).toBeInTheDocument();
  await waitFor(() =>
    expect(told).toHaveBeenCalledWith(
      {
        atlasCanvas: {
          kind: "sources",
          sources: { deals: { value: { open: 41 }, asOf: READ_AT } },
        },
      },
      "*",
    ),
  );
});

it("notes that a Canvas changed when live consent must be re-approved", async () => {
  const engine = engineWithACanvas(
    [SNAPSHOT, { id: "mail", kind: "connector", value: [], as_of: null, connector: "Google" }],
    "changed",
  );
  const { file } = await openTheCanvas(engine);
  await within(file).findByTitle("Live pipeline");

  expect(
    within(file).getByText("This page wants to read live data from HubSpot and Google"),
  ).toBeInTheDocument();
  expect(within(file).getByText("This page changed and asks again.")).toBeInTheDocument();
  expect(engine.calls).not.toContain("canvas.refresh");
});

it("keeps manual Refresh immediate for connector sources while preserving routine slots", async () => {
  const ROUTINE_SLOT: CanvasSourceView = {
    id: "summary",
    kind: "routine",
    value: { note: "Initial summary" },
    as_of: READ_AT,
  };
  const engine = engineWithACanvas([SNAPSHOT, ROUTINE_SLOT]);
  engine.canvasRefresh = () => ({
    sources: [
      { ...SNAPSHOT, value: { open: 99 }, as_of: READ_AT + 60 },
      { ...ROUTINE_SLOT, value: { note: "Stale snapshot" }, as_of: READ_AT - 10 },
    ],
    refreshed_at: READ_AT + 60,
  });
  const { user, file } = await openTheCanvas(engine);
  const frame = await within(file).findByTitle<HTMLIFrameElement>("Live pipeline");
  const told = vi.spyOn(frame.contentWindow as Window, "postMessage");

  await user.click(within(file).getByRole("button", { name: "Refresh" }));

  expect(within(file).queryByText("New updates available")).toBeNull();
  await waitFor(() =>
    expect(told).toHaveBeenCalledWith(
      {
        atlasCanvas: {
          kind: "sources",
          sources: {
            deals: { value: { open: 99 }, asOf: READ_AT + 60 },
            summary: { value: { note: "Initial summary" }, asOf: READ_AT },
          },
        },
      },
      "*",
    ),
  );
});
