// A reload (⌘R, or a page process that died) opens the window where it was, not on Home: live
// 2026-11-03 a reload mid-task landed on Home and the user had to find their chat again.
import { cleanup, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";
import { openFromRail, sessionLog } from "./open-session";

function seeded() {
  const engine = new FakeEngine();
  engine.seed(
    "acme",
    [
      ["rep", "Draft the Acme renewal order form"],
      ["atlas", "Working on the order form now."],
    ],
    "Acme renewal",
  );
  return engine;
}

it("a reload opens the chat the user was in", async () => {
  const engine = seeded();
  await openMainWindow({ engine });
  await openFromRail("Acme renewal");
  await within(sessionLog()).findByText("Working on the order form now.");

  cleanup();
  await openMainWindow({ engine });

  expect(await within(sessionLog()).findByText("Working on the order form now.")).toBeVisible();
});

it("a reload opens the page the user was on", async () => {
  const { user } = await openMainWindow({ engine: seeded() });
  await railTo(user, /^Routines/);
  await screen.findByRole("heading", { level: 1, name: "Routines" });

  cleanup();
  await openMainWindow({ engine: seeded() });

  expect(await screen.findByRole("heading", { level: 1, name: "Routines" })).toBeVisible();
});
