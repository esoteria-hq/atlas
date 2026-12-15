// Interactive Canvas controls: scroll restore, routine strip, guards, and Trail Open in Make.
import { focusManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { ArtifactView, PromptSubmitParams } from "../../src/contract/generated";
import {
  canvasRoutineMeta,
  frameSaid,
  hasNewerUpdate,
} from "../../src/renderer/app/files/canvas-host";
import { FOLLOW_MS } from "../../src/renderer/app/files/CanvasFrame";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, searchTo } from "./open-main-window";
import { openFromRail } from "./open-session";

const MODULE = 'const canvas_1 = require("atlas/canvas");';

function engineWithACanvas() {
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
      live_consent: "none",
    },
  ];
  return engine;
}

const CANVAS_IN_ACME: ArtifactView = {
  id: "canvas-v1",
  task_id: "task-acme",
  session_id: "acme",
  reply_id: 2,
  name: "Q4 pipeline.canvas.tsx",
  kind: "canvas",
  media_type: "text/plain",
  size: 900,
  digest: "d-canvas",
  created_at: 1791696600,
};

async function canvasBesideAcme(prepare: (engine: FakeEngine) => void = () => {}) {
  const engine = engineWithACanvas();
  engine.publishedFiles.set(CANVAS_IN_ACME.id, CANVAS_IN_ACME);
  engine.seed(
    "acme",
    [
      ["rep", "Make me a pipeline dashboard"],
      ["atlas", "Here is your Q4 pipeline."],
    ],
    "Acme",
  );
  prepare(engine);
  const page = await openMainWindow({ engine });
  await openFromRail("Acme");
  await page.user.click(await screen.findByRole("button", { name: "Open preview" }));
  const pane = await screen.findByRole("complementary", { name: "Preview" });
  const frame = await within(pane).findByTitle("Q4 pipeline");
  const frameSays = (said: object) =>
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: { atlasCanvas: said },
          source: frame instanceof HTMLIFrameElement ? frame.contentWindow : null,
        }),
      );
    });
  const clickInFrame = () =>
    act(() => {
      frame.focus();
      activated(true);
    });
  return { ...page, engine, frameSays, clickInFrame };
}

function activated(isActive: boolean) {
  Object.defineProperty(navigator, "userActivation", {
    configurable: true,
    value: { isActive, hasBeenActive: isActive },
  });
}

afterEach(() => {
  Reflect.deleteProperty(navigator, "userActivation");
});

const submitted = (engine: FakeEngine) =>
  engine.requests.flatMap((request) =>
    request.method === "prompt.submit" ? [request.params as PromptSubmitParams] : [],
  );

it("validates and parses run_routine, propose_action, and scroll host messages", () => {
  expect(
    frameSaid({
      atlasCanvas: { kind: "run_routine", routineId: " r-weekly ", label: " Run weekly " },
    }),
  ).toEqual({ kind: "run_routine", routineId: "r-weekly", label: "Run weekly" });
  expect(
    frameSaid({ atlasCanvas: { kind: "run_routine", routineId: " ", label: "Run" } }),
  ).toBeNull();
  expect(
    frameSaid({ atlasCanvas: { kind: "run_routine", routineId: "r-1", label: "" } }),
  ).toBeNull();

  expect(
    frameSaid({
      atlasCanvas: {
        kind: "propose_action",
        label: "Update deal stage",
        action: "crm.change",
        prompt: "Move Acme to Negotiation",
        summary: "Stage -> Negotiation",
      },
    }),
  ).toEqual({
    kind: "propose_action",
    label: "Update deal stage",
    action: "crm.change",
    prompt: "Move Acme to Negotiation",
    summary: "Stage -> Negotiation",
  });
  expect(
    frameSaid({
      atlasCanvas: {
        kind: "propose_action",
        label: "Send check-in",
        action: "email.send",
        prompt: "Draft an email to Dana",
      },
    }),
  ).toEqual({
    kind: "propose_action",
    label: "Send check-in",
    action: "email.send",
    prompt: "Draft an email to Dana",
  });
  expect(
    frameSaid({
      atlasCanvas: { kind: "propose_action", label: "", action: "a", prompt: "p" },
    }),
  ).toBeNull();

  expect(frameSaid({ atlasCanvas: { kind: "scroll", y: 245 } })).toEqual({
    kind: "scroll",
    y: 245,
  });
  expect(frameSaid({ atlasCanvas: { kind: "scroll", y: -1 } })).toBeNull();
  expect(frameSaid({ atlasCanvas: { kind: "scroll", y: Number.NaN } })).toBeNull();
});

it("detects Canvas routine metadata and newer routine-source or version updates", () => {
  const base = {
    canvas_id: "c1",
    title: "Q4 pipeline",
    version: 1,
    module: MODULE,
    file_id: "canvas-v1",
    updated_at: 1791696600,
    live_consent: "none" as const,
    sources: [
      { id: "slots", kind: "routine" as const, value: { total: 10 }, as_of: 100 },
      { id: "deals", kind: "connector" as const, value: { open: 1 }, as_of: 100 },
    ],
  };
  const routine = { id: "r-1", name: "Weekly pipeline", enabled: true };
  expect(
    canvasRoutineMeta({
      ...base,
      updated_by_routine: routine,
      linked_routines: [routine],
    } as never),
  ).toEqual({
    linkedRoutines: [routine],
    updatedByRoutine: routine,
  });

  expect(hasNewerUpdate(base, { ...base })).toBe(false);
  expect(
    hasNewerUpdate(base, {
      ...base,
      sources: [
        { id: "slots", kind: "routine", value: { total: 10 }, as_of: 100 },
        { id: "deals", kind: "connector", value: { open: 2 }, as_of: 200 },
      ],
    }),
  ).toBe(false);
  expect(
    hasNewerUpdate(base, {
      ...base,
      sources: [
        { id: "slots", kind: "routine", value: { total: 12 }, as_of: 200 },
        { id: "deals", kind: "connector", value: { open: 1 }, as_of: 100 },
      ],
    }),
  ).toBe(true);
  expect(hasNewerUpdate(base, { ...base, version: 2, file_id: "canvas-v2" })).toBe(true);
});

it("holds routine slot updates behind a dismissible New updates available banner and pushes them without reloading", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  focusManager.setFocused(true);
  try {
    const routine = { id: "r-kpis", name: "Weekly KPIs", enabled: true };
    const { user, engine, computer, frameSays } = await canvasBesideAcme((eng) => {
      eng.canvases = eng.canvases.map((canvas) => ({
        ...canvas,
        sources: [{ id: "metrics", kind: "routine", value: { mrr: 10 }, as_of: 100 }],
        updated_by_routine: routine,
        linked_routines: [routine],
      }));
    });
    const pane = screen.getByRole("complementary", { name: "Preview" });
    const frame = (await within(pane).findByTitle("Q4 pipeline")) as HTMLIFrameElement;
    const initialSrc = frame.getAttribute("src");
    const told = vi.spyOn(frame.contentWindow as Window, "postMessage");
    frameSays({ kind: "scroll", y: 420 });

    engine.canvases = engine.canvases.map((canvas) => ({
      ...canvas,
      sources: [{ id: "metrics", kind: "routine", value: { mrr: 15 }, as_of: 200 }],
      updated_by_routine: routine,
      linked_routines: [routine],
    }));
    await act(() => vi.advanceTimersByTimeAsync(FOLLOW_MS + 100));

    const banner = await within(pane).findByRole("status", { name: "New updates available" });
    expect(banner).toHaveTextContent("New updates available");
    expect(banner).toHaveTextContent("Weekly KPIs");
    expect(computer.sealedCanvases).toHaveLength(1);

    await user.click(within(banner).getByRole("button", { name: "Dismiss" }));
    expect(within(pane).queryByText("New updates available")).toBeNull();

    await act(() => vi.advanceTimersByTimeAsync(FOLLOW_MS + 100));
    expect(within(pane).queryByText("New updates available")).toBeNull();

    engine.canvases = engine.canvases.map((canvas) => ({
      ...canvas,
      sources: [{ id: "metrics", kind: "routine", value: { mrr: 20 }, as_of: 300 }],
      updated_by_routine: routine,
      linked_routines: [routine],
    }));
    await act(() => vi.advanceTimersByTimeAsync(FOLLOW_MS + 100));
    const reappeared = await within(pane).findByRole("status", { name: "New updates available" });
    await user.click(within(reappeared).getByRole("button", { name: "Apply latest" }));

    expect(computer.sealedCanvases).toHaveLength(1);
    expect(within(pane).getByTitle("Q4 pipeline").getAttribute("src")).toBe(initialSrc);
    await waitFor(() =>
      expect(told).toHaveBeenCalledWith(
        {
          atlasCanvas: {
            kind: "sources",
            sources: { metrics: { value: { mrr: 20 }, asOf: 300 } },
          },
        },
        "*",
      ),
    );
  } finally {
    focusManager.setFocused(undefined);
    vi.useRealTimers();
  }
});

it("restores scroll position via scroll_to once a newer Canvas version loads after Apply latest", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  focusManager.setFocused(true);
  try {
    const { user, engine, frameSays } = await canvasBesideAcme();
    const pane = screen.getByRole("complementary", { name: "Preview" });
    frameSays({ kind: "scroll", y: 380 });

    const rewritten = 'const canvas_1 = require("atlas/canvas"); // v2';
    engine.canvasFiles.set("canvas-v1", "c1");
    engine.canvases = engine.canvases.map((canvas) => ({
      ...canvas,
      version: 2,
      module: rewritten,
      file_id: "canvas-v2",
    }));
    await act(() => vi.advanceTimersByTimeAsync(FOLLOW_MS + 100));

    const banner = await within(pane).findByRole("status", { name: "New updates available" });
    await user.click(within(banner).getByRole("button", { name: "Apply latest" }));

    await waitFor(() =>
      expect(within(pane).getByTitle("Q4 pipeline").getAttribute("src")).toBe(
        "atlas-page://canvas-2/",
      ),
    );
    const v2Frame = within(pane).getByTitle("Q4 pipeline") as HTMLIFrameElement;
    const told = vi.spyOn(v2Frame.contentWindow as Window, "postMessage");
    act(() => {
      v2Frame.dispatchEvent(new Event("load"));
    });

    await waitFor(() =>
      expect(told).toHaveBeenCalledWith({ atlasCanvas: { kind: "scroll_to", y: 380 } }, "*"),
    );
  } finally {
    focusManager.setFocused(undefined);
    vi.useRealTimers();
  }
});

it("shows the linked routine strip with Run routine working state and View routine navigation", async () => {
  const routine = { id: "r-pipe", name: "Pipeline digest", enabled: true };
  let finishRun: () => void = () => {};
  const { user, engine } = await canvasBesideAcme((eng) => {
    eng.routines.set("r-pipe", {
      id: "r-pipe",
      name: "Pipeline digest",
      instruction: "Digest pipeline",
      trigger: { kind: "schedule", cron: "0 9 * * 1" },
      timezone: "UTC",
      enabled: true,
      next_at: null,
      runs: [],
      skipped: [],
    });
    eng.canvases = eng.canvases.map((canvas) => ({
      ...canvas,
      updated_by_routine: routine,
      linked_routines: [routine],
    }));
    const originalRun = eng.handlers["routine.run"];
    eng.handlers["routine.run"] = (params, exchange) => {
      finishRun = () => originalRun(params, exchange);
    };
  });

  const pane = screen.getByRole("complementary", { name: "Preview" });
  expect(within(pane).getByText("Updated by Pipeline digest")).toBeInTheDocument();
  const runBtn = within(pane).getByRole("button", { name: "Run routine" });
  await user.click(runBtn);

  await waitFor(() => expect(runBtn).toHaveAttribute("data-working"));
  expect(runBtn).toBeDisabled();
  await act(async () => {
    finishRun();
  });

  await waitFor(() => expect(runBtn).not.toHaveAttribute("data-working"));
  expect(engine.paramsSent("routine.run")).toEqual([{ routine_id: "r-pipe", dry_run: false }]);

  await user.click(within(pane).getByRole("button", { name: "View routine" }));
  expect(await screen.findByRole("dialog", { name: "Pipeline digest" })).toBeVisible();
  expect(
    screen.getByRole("heading", { level: 1, name: "Routines", hidden: true }),
  ).toBeInTheDocument();
});

it("handles RoutineButton messages directly when linked and with RoutineGuard when unlinked", async () => {
  const linked = { id: "r-linked", name: "Linked refresh", enabled: true };
  const { user, engine, frameSays, clickInFrame } = await canvasBesideAcme((eng) => {
    eng.canvases = eng.canvases.map((canvas) => ({
      ...canvas,
      linked_routines: [linked],
    }));
  });

  frameSays({ kind: "run_routine", routineId: "r-linked", label: "Refresh now" });
  expect(engine.paramsSent("routine.run")).toEqual([]);

  await clickInFrame();
  frameSays({ kind: "run_routine", routineId: "r-linked", label: "Refresh now" });
  await waitFor(() =>
    expect(engine.paramsSent("routine.run")).toEqual([{ routine_id: "r-linked", dry_run: false }]),
  );
  expect(
    screen.queryByRole("alertdialog", { name: "This page wants to run a routine" }),
  ).toBeNull();

  const now = performance.now.bind(performance);
  const clock = vi.spyOn(performance, "now").mockImplementation(() => now() + 7_000);
  await clickInFrame();
  frameSays({ kind: "run_routine", routineId: "r-unlinked", label: "Sync external CRM" });
  const guard = await screen.findByRole("alertdialog", {
    name: "This page wants to run a routine",
  });
  expect(within(guard).getByText("Sync external CRM")).toBeInTheDocument();
  await user.click(within(guard).getByRole("button", { name: "Cancel" }));
  expect(engine.paramsSent("routine.run")).toHaveLength(1);

  clock.mockImplementation(() => now() + 14_000);
  await clickInFrame();
  frameSays({ kind: "run_routine", routineId: "r-unlinked", label: "Sync external CRM" });
  const reopened = await screen.findByRole("alertdialog", {
    name: "This page wants to run a routine",
  });
  await user.click(within(reopened).getByRole("button", { name: "Run routine" }));
  await waitFor(() =>
    expect(engine.paramsSent("routine.run")).toEqual([
      { routine_id: "r-linked", dry_run: false },
      { routine_id: "r-unlinked", dry_run: false },
    ]),
  );
  clock.mockRestore();
});

it("confirms ActionButton proposals through ActionGuard and routes Propose in Atlas via host.reply", async () => {
  const { user, engine, frameSays, clickInFrame } = await canvasBesideAcme();

  frameSays({
    kind: "propose_action",
    label: "Send follow-up",
    action: "email.send",
    prompt: "Draft a follow-up email to Dana at Acme",
    summary: "To dana@acme.com",
  });
  expect(
    screen.queryByRole("alertdialog", { name: "This page wants to propose an action" }),
  ).toBeNull();

  await clickInFrame();
  frameSays({
    kind: "propose_action",
    label: "Send follow-up",
    action: "email.send",
    prompt: "Draft a follow-up email to Dana at Acme",
    summary: "To dana@acme.com",
  });
  const dialog = await screen.findByRole("alertdialog", {
    name: "This page wants to propose an action",
  });
  expect(within(dialog).getByText(/Send follow-up/)).toBeInTheDocument();
  expect(within(dialog).getByText(/email\.send/)).toBeInTheDocument();
  expect(within(dialog).getByText("To dana@acme.com")).toBeInTheDocument();
  expect(within(dialog).getByText("Draft a follow-up email to Dana at Acme")).toBeInTheDocument();

  await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(submitted(engine)).toEqual([]);

  const now = performance.now.bind(performance);
  const clock = vi.spyOn(performance, "now").mockImplementation(() => now() + 7_000);
  await clickInFrame();
  frameSays({
    kind: "propose_action",
    label: "Send follow-up",
    action: "email.send",
    prompt: "Draft a follow-up email to Dana at Acme",
    summary: "To dana@acme.com",
  });
  const reopened = await screen.findByRole("alertdialog", {
    name: "This page wants to propose an action",
  });
  await user.click(within(reopened).getByRole("button", { name: "Propose in Atlas" }));
  await waitFor(() => expect(submitted(engine)).toHaveLength(1));
  expect(submitted(engine)[0]?.text).toBe("Draft a follow-up email to Dana at Acme");
  clock.mockRestore();
});

it("offers Open in Make on a Canvas file in Trail and opens that Canvas piece in Make", async () => {
  const engine = engineWithACanvas();
  const v1 = engine.publishedFiles.get("canvas-v1");
  if (v1) engine.publishedFiles.set("canvas-v1", { ...v1, version_of: "c1" });
  const { user } = await openMainWindow({ engine });
  await searchTo(user, "Activity");
  await user.click(await screen.findByRole("button", { name: /Q4 pipeline/ }));

  const file = await screen.findByRole("article", { name: "Q4 pipeline.canvas.tsx" });
  await user.click(within(file).getByRole("button", { name: "Open in Make" }));
  await screen.findByRole("heading", { level: 1, name: "Q4 pipeline" });
  expect(document.querySelector('[data-piece-open="of:c1"]')).not.toBeNull();
});
