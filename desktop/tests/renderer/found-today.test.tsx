// A Finding Home showed today stays in Today for the rest of the day once opened, drawn from the
// copy.
import { act, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { routineRun } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, actOf } from "./open-main-window";
import { atMidday } from "./midday";

atMidday();

it("an opened Finding stays in Today, counted, at the read weight, after the engine drops it", async () => {
  const engine = new FakeEngine();
  routineRun(engine, "wingtip-run", "Hiring signals", {
    title: "Wingtip is hiring 40 sales reps", // allow-word: rep
    communication: "Wingtip's careers page lists 40 sales roles.",
    scheduled_at: Date.now() / 1000 - 120,
  });
  routineRun(engine, "globex-run", "Deal watch", {
    title: "Globex opened the pricing page",
    communication: "Twice this morning.",
    scheduled_at: Date.now() / 1000 - 240,
  });
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  const today = await screen.findByRole("region", { name: /^Updates/ });
  await waitFor(() => expect(today).toHaveTextContent(/Updates\s*·?\s*2/));
  const row = within(today).getByRole("button", { name: actOf("Wingtip is hiring 40 sales reps") }); // allow-word: rep
  await user.click(row);
  await user.keyboard("{Escape}");
  act(() => {
    engine.executions.delete("wingtip-run");
  });
  await new Promise((resolve) => setTimeout(resolve, 1500));
  const still = within(today).getByRole("button", {
    name: actOf("Wingtip is hiring 40 sales reps"), // allow-word: rep
  });
  expect(today).toHaveTextContent(/Updates\s*·?\s*2/);
  expect(still.querySelector(".font-normal.text-ink-2")).not.toBeNull();
});
