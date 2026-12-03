// A reload (⌘R, or a page process that died) opens the window where it was, not on Home: live
// 2026-11-03 a reload mid-task landed on Home and the user had to find their chat again.
import { act, cleanup, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FakeDocuments } from "./fake-documents";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";
import { openFromRail, sessionLog } from "./open-session";

// A fixed clock: a document written three hours before now is today's at any hour the suite runs
// (ESO-920: at 00:00 to 03:00 UTC it was yesterday, so Home had nothing today and drew no Today).
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 11, 4, 12));
});
afterEach(() => vi.useRealTimers());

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

it("a reload keeps where a document was opened from, so its crumb and Escape still name Home", async () => {
  const fake = new FakeDocuments(
    [{ id: "brief-fri", kind: "morning", title: "Your Friday brief", hoursAgo: 3 }],
    new Date(),
  );
  const { user } = await openMainWindow({ sources: fake.sources });
  const written = await screen.findByRole("region", { name: "Today" });
  const brief = within(written).getByRole("button", { name: "Your Friday brief, unread" });
  act(() => brief.focus());
  await user.keyboard("{Enter}");
  expect(await screen.findByRole("article", { name: "Your Friday brief" })).toBeInTheDocument();

  cleanup();
  await openMainWindow({ sources: fake.sources });

  expect(await screen.findByRole("article", { name: "Your Friday brief" })).toBeInTheDocument();
  const breadcrumb = screen.getByRole("navigation", { name: "Breadcrumb" });
  expect(within(breadcrumb).getByRole("button", { name: "Home" })).toBeInTheDocument();
  expect(within(breadcrumb).queryByRole("button", { name: "Documents" })).toBeNull();
});
