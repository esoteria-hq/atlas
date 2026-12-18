// `Under way` reads the engine's area: a chat the engine says is Sales' and that Atlas is on is
// drawn on Sales and on no other area, in a window that never started it, so the work shows on any
// Mac.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { TaskProgressView, TrailListParams } from "../../src/contract/generated";
import { wireRecord } from "./fake-trail-engine";
import { railTo } from "./open-main-window";
import { engineWith, open } from "./work-fixtures";

function areaWorkUnderWay(
  area: "sales" | "finance",
  instruction: string,
  progress?: TaskProgressView,
) {
  const engine = engineWith();
  const chatId = `chat-${area}`;
  engine.stored.startedFrom(chatId, area);
  engine.stored.store(chatId, "rep", instruction);
  engine.tasks.set(`task-${area}`, {
    id: `task-${area}`,
    session_id: chatId,
    area,
    instruction,
    parent_id: null,
    status: "running",
    wait_reason: null,
    result: "",
    stop_requested: false,
    iterations: 1,
    spent_usd: 0,
    created_at: 1800000000,
    updated_at: 1800000010,
    ...(progress ? { progress } : {}),
  });
  return engine;
}

const salesWorkUnderWay = (progress?: TaskProgressView) =>
  areaWorkUnderWay("sales", "Find me VPs of finance at fintechs", progress);

const underWay = () => screen.getByRole("main").querySelector("[data-shelf=underWay]");

it("draws Sales' work under way on Sales and on no other area", async () => {
  const { user } = await open(salesWorkUnderWay(), "Sales");
  await waitFor(() => expect(underWay()).not.toBeNull());
  expect(
    within(underWay() as HTMLElement).getByText("Find me VPs of finance at fintechs"),
  ).toBeInTheDocument();
  for (const label of ["Finance", "Marketing", "Operations"]) {
    await railTo(user, label);
    await screen.findByRole("heading", { level: 1, name: label });
    expect(screen.queryByText("Find me VPs of finance at fintechs")).toBeNull();
  }
});

it("polls task.list only for chats session.marks reports as working, never idle chats", async () => {
  const engine = salesWorkUnderWay();
  for (const id of ["chat-idle-1", "chat-idle-2", "chat-idle-3"]) {
    engine.stored.startedFrom(id, "sales");
    engine.stored.store(id, "rep", `Idle prompt ${id}`);
  }
  await open(engine, "Sales");
  await waitFor(() => expect(underWay()).not.toBeNull());
  const polled = new Set(
    engine.requests
      .filter((r) => r.method === "task.list")
      .map((r) => (r.params as { session_id?: string }).session_id),
  );
  expect(polled.has("chat-sales")).toBe(true);
  expect(polled.has("chat-idle-1")).toBe(false);
  expect(polled.has("chat-idle-2")).toBe(false);
  expect(polled.has("chat-idle-3")).toBe(false);
});

it("renders connector chain chips, Grow tone bar, live step, orb footer, and metric label", async () => {
  const engine = salesWorkUnderWay({
    done: 12,
    total: 40,
    step: "Enriching buyer emails",
    connectors: ["LinkedIn", "HubSpot"],
    tone: "grow",
    metric_label: "12 of 40 enriched",
  });
  await open(engine, "Sales");
  await waitFor(() => expect(underWay()?.querySelector("[data-run-connectors]")).not.toBeNull());
  const card = underWay()?.querySelector("[data-work-running]") as HTMLElement;
  const connectors = card.querySelector("[data-run-connectors]") as HTMLElement;
  expect(connectors).toHaveTextContent("LinkedIn");
  expect(connectors).toHaveTextContent("→");
  expect(connectors).toHaveTextContent("HubSpot");
  expect(card.querySelector("[data-run-step]")).toHaveTextContent("Enriching buyer emails");
  const bar = card.querySelector("[data-run-bar]") as HTMLElement;
  expect(bar).toHaveAttribute("role", "progressbar");
  expect(bar).toHaveAttribute("aria-valuenow", "12");
  expect(bar).toHaveAttribute("aria-valuemax", "40");
  expect(bar.firstElementChild).toHaveClass("bg-grow");
  expect(card.querySelector("[data-run-count]")).toHaveTextContent("12 of 40 enriched");
  expect(within(card).getByText("Atlas is on it")).toBeInTheDocument();
  const orb = card.querySelector("canvas");
  expect(orb).not.toBeNull();
  expect(orb).toHaveAttribute("width", "14");
});

it("renders Save tone bar with breathing animation when counts are unknown", async () => {
  const engine = areaWorkUnderWay("finance", "Audit Q4 software renewals", {
    done: null,
    total: null,
    step: "Checking overdue invoices",
    connectors: ["Gmail", "Stripe"],
    tone: "save",
    metric_label: null,
  });
  await open(engine, "Finance");
  await waitFor(() => expect(underWay()?.querySelector("[data-run-bar]")).not.toBeNull());
  const card = underWay()?.querySelector("[data-work-running]") as HTMLElement;
  expect(card.querySelector("[data-run-connectors]")).toHaveTextContent("Gmail→Stripe");
  const bar = card.querySelector("[data-run-bar]") as HTMLElement;
  expect(bar).not.toHaveAttribute("aria-valuenow");
  expect(bar.firstElementChild).toHaveClass(
    "bg-save",
    "animate-skeleton",
    "motion-reduce:animate-none",
  );
  expect(card.querySelector("[data-run-count]")).toBeNull();
});

it("requests area-scoped trail.list on Sales while keeping Work overview unfiltered", async () => {
  const engine = engineWith();
  const now = Math.floor(Date.now() / 1000);
  engine.trail.records = [
    ...Array.from({ length: 60 }, (_, i) =>
      wireRecord({
        id: `ops-${i}`,
        kind: "did",
        at: now - i,
        text: `Operations act ${i}`,
        area: "operations",
      }),
    ),
    wireRecord({
      id: "sales-1",
      kind: "did",
      at: now - 1000,
      text: "Sent pricing recap to Acme",
      area: "sales",
    }),
  ];
  const baseTrailList = engine.handlers["trail.list"];
  engine.handlers["trail.list"] = (params, exchange) => {
    const saved = engine.trail.records;
    if (params.area) engine.trail.records = saved.filter((r) => r.area === params.area);
    try {
      baseTrailList(params, exchange);
    } finally {
      engine.trail.records = saved;
    }
  };

  const { user } = await open(engine, "Sales");
  expect(
    await within(screen.getByRole("main")).findByText("Sent pricing recap to Acme"),
  ).toBeVisible();
  const salesTrailCalls = engine.requests
    .filter((r) => r.method === "trail.list")
    .map((r) => r.params as TrailListParams);
  expect(salesTrailCalls.some((p) => p.area === "sales")).toBe(true);

  await railTo(user, "Work");
  await screen.findByRole("heading", { level: 1, name: "Work" });
  await waitFor(() => {
    const overviewCalls = engine.requests
      .filter((r) => r.method === "trail.list")
      .map((r) => r.params as TrailListParams);
    expect(overviewCalls.some((p) => p.area === undefined)).toBe(true);
  });
});
