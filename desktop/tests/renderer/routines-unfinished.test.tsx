// Routines' unfinished work: setup words kept per Profile and reopened, template access missing,
// an older app's saved setup dropped, and a routine's unfinished work and quiet checks as rows.
import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FakeRoutines } from "./fake-routines";
import { openMainWindow, railTo } from "./open-main-window";
import {
  NOW,
  MEETING_PREP,
  TEMPLATES,
  at,
  routine,
  openRoutines,
  rowOf,
  sayRoutine,
} from "./routines-world";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

it("keeps missing template access in setup and retains unfinished words when reopened", async () => {
  const routines = new FakeRoutines([], [], TEMPLATES);
  routines.read = () => ({
    name: "Meeting prep",
    description: "Prepare today's meetings",
    task: "Prepare meetings",
    trigger: { kind: "schedule", cron: "0 8 * * 1-5" },
    scheduleSaid: "Every weekday at 8 am",
    timezone: "UTC",
    problem: "Choose which connected calendar to use.",
  });
  const { user, engine } = await openRoutines(routines);
  // With no routine of the user's, templates are the say box's second tab (REDESIGN-R5 09).
  await user.click(await screen.findByRole("button", { name: "Make the routine" }));
  let sheet = await screen.findByRole("dialog", { name: "New routine" });
  await user.click(within(sheet).getByRole("tab", { name: "Templates" }));
  await user.click(within(sheet).getByRole("button", { name: /^Meeting prep/ }));
  expect(
    await within(sheet).findByText("Choose which connected calendar to use."),
  ).toBeInTheDocument();
  expect(within(sheet).getByRole("button", { name: "Create routine" })).toBeDisabled();
  expect(engine.calls).not.toContain("routine.save");
  await user.click(within(sheet).getByRole("button", { name: "Close" }));
  await user.click(screen.getByRole("button", { name: "Make the routine" }));
  sheet = await screen.findByRole("dialog", { name: "New routine" });
  expect(
    within(sheet).getByRole("textbox", { name: "What should Atlas do, and when?" }),
  ).toHaveValue(MEETING_PREP);
  expect(routines.calls).toEqual([]);
});

it("keeps unfinished routine setup private to its configured Profile", async () => {
  const first = await openRoutines();
  await first.user.click(sayRoutine());
  let drawer = await screen.findByRole("dialog", { name: "New routine" });
  await first.user.type(
    within(drawer).getByRole("textbox", { name: "What should Atlas do, and when?" }),
    "Private pipeline reminder",
  );
  await first.user.click(within(drawer).getByRole("button", { name: "Cancel" }));
  cleanup();
  const other = await openMainWindow({
    sources: new FakeRoutines([]).sources,
    server: { serverUrl: "http://127.0.0.1:8701", token: "other-profile" },
  });
  await railTo(other.user, "Routines");
  await other.user.click(await screen.findByRole("button", { name: "Make the routine" }));
  drawer = await screen.findByRole("dialog", { name: "New routine" });
  expect(
    within(drawer).getByRole("textbox", { name: "What should Atlas do, and when?" }),
  ).toHaveValue("");
  cleanup();
  const restored = await openRoutines();
  await restored.user.click(sayRoutine());
  drawer = await screen.findByRole("dialog", { name: "New routine" });
  expect(
    within(drawer).getByRole("textbox", { name: "What should Atlas do, and when?" }),
  ).toHaveValue("Private pipeline reminder");
});

it("shows a routine's unfinished work and its quiet checks as rows that say nothing new", async () => {
  const routines = new FakeRoutines([
    routine({
      id: "watch-acme",
      name: "Acme watch",
      does: "Report Funding news about Acme.",
      memory: {
        previous_result: "Acme raised $20m",
        progress: { pending_items: ["Verify announcement"] },
        unfinished: [{ task_id: "failed-check", status: "failed" }],
      },
      runs: [
        { at: at(9, 9), status: "ran", quiet: true, said: "Nothing relevant changed" },
        { at: at(8, 9), status: "ran", taskId: "t-raised", said: "Acme raised $20m" },
      ],
    }),
  ]);
  const { user } = await openRoutines(routines);
  await user.click(within(rowOf("Acme watch")).getByText("Acme watch"));
  const detail = await screen.findByRole("dialog", { name: "Acme watch" });
  expect(within(detail).getByText("Report Funding news about Acme.")).toBeInTheDocument();
  expect(within(detail).getByText("Unfinished work: Verify announcement")).toBeInTheDocument();
  const runs = within(within(detail).getByRole("list", { name: "Recent runs" }));
  expect(runs.getByText("· Nothing new")).toBeInTheDocument();
  expect(runs.getByText("Nothing relevant changed")).toBeInTheDocument();
  expect(runs.getByText("Acme raised $20m")).toBeInTheDocument();
  // Plum marks a run that found something; grey, one that found nothing new.
  const dots = [...detail.querySelectorAll("[data-dot]")].map((dot) =>
    dot.getAttribute("data-dot"),
  );
  expect(dots).toEqual(["quiet", "found"]);
});

it("drops unfinished routine setup an older app saved in a shape it no longer reads", async () => {
  const { user } = await openRoutines();
  const reopen = async (saved: string) => {
    const key = Object.keys(localStorage).find((k) => k.startsWith("routine-setup:"));
    if (!key) throw new Error("No routine setup was retained.");
    localStorage.setItem(key, saved);
    await user.click(sayRoutine());
    return screen.findByRole("dialog", { name: "New routine" });
  };
  await user.click(sayRoutine());
  let drawer = await screen.findByRole("dialog", { name: "New routine" });
  await user.type(
    within(drawer).getByRole("textbox", { name: "What should Atlas do, and when?" }),
    "Weekly pipeline recap",
  );
  await user.click(within(drawer).getByRole("button", { name: "Cancel" }));
  const sentence = () =>
    within(drawer).getByRole("textbox", { name: "What should Atlas do, and when?" });
  const close = () => user.click(within(drawer).getByRole("button", { name: "Cancel" }));

  drawer = await reopen("not json");
  expect(sentence()).toHaveValue("");
  await close();

  drawer = await reopen(JSON.stringify({ text: 42, name: null, projectIds: [], proposal: null }));
  expect(sentence()).toHaveValue("");
  await close();

  drawer = await reopen(
    JSON.stringify({
      text: "Weekly pipeline recap",
      name: null,
      projectIds: [],
      proposal: { id: "p1" },
    }),
  );
  expect(sentence()).toHaveValue("Weekly pipeline recap");
});
