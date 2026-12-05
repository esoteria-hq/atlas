// `Under way` reads the engine's area (areas ticket 03): a chat the engine says is Sales' and that
// Atlas is on is drawn on Sales and on no other area, in a window that never started it, so the
// work shows on any Mac.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { railTo } from "./open-main-window";
import { engineWith, open } from "./work-fixtures";

function salesWorkUnderWay() {
  const engine = engineWith();
  engine.stored.startedFrom("chat-sales", "sales");
  engine.stored.store("chat-sales", "rep", "Find me VPs of finance at fintechs");
  engine.tasks.set("task-sales", {
    id: "task-sales",
    session_id: "chat-sales",
    area: "sales",
    instruction: "Find me VPs of finance at fintechs",
    parent_id: null,
    status: "running",
    wait_reason: null,
    result: "",
    stop_requested: false,
    iterations: 1,
    spent_usd: 0,
    created_at: 1800000000,
    updated_at: 1800000010,
  });
  return engine;
}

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
