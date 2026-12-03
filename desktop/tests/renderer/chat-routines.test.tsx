// A routine Atlas saved in a chat shows no card there (the user, 2026-11-06,
// docs/adr/2026-11-06-cards-say-each-thing-once.md): Atlas's own words confirm it, and Routines
// shows it with its controls. Saving needs no yes (docs/adr/2026-10-29-routines-save-without-a-yes.md).
import { act, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { RoutineView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";
import { engineDoes, openSessionPage, sessionLog } from "./open-session";

function saved(routine: Partial<RoutineView> & Pick<RoutineView, "id" | "name">): RoutineView {
  return {
    instruction: "Review Rowan's pipeline and write Rowan a PDF of it.",
    description: "Reviews your pipeline and writes you a PDF of it.",
    trigger: { kind: "schedule", cron: "0 7 * * MON", timezone: "Asia/Kolkata" },
    enabled: true,
    next_at: 1800000000,
    timezone: "Asia/Kolkata",
    runs: [],
    skipped: [],
    ...routine,
  };
}

it("a routine saved in a chat shows no card there: Atlas's words confirm it, and Routines lists it", async () => {
  const engine = new FakeEngine();
  engine.seed(
    "setup-chat",
    [
      ["rep", "Review my pipeline every Monday"],
      ["atlas", "Saved: every Monday at 7 I review your pipeline and write a PDF."],
    ],
    "Pipeline setup",
  );
  engine.routineSavedIn("setup-chat", saved({ id: "pipeline", name: "Monday pipeline" }));
  const { user } = await openMainWindow({ engine });
  await user.click(await screen.findByRole("button", { name: "Pipeline setup" }));

  expect(
    await within(sessionLog()).findByText(
      "Saved: every Monday at 7 I review your pipeline and write a PDF.",
    ),
  ).toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "Monday pipeline" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Pause routine" })).toBeNull();
  expect(engine.requests.map((request) => request.method)).not.toContain("routine.cards");

  await railTo(user, "Routines");
  expect(
    await within(await screen.findByRole("region", { name: "Your routines" })).findByRole(
      "button",
      { name: "Monday pipeline" },
    ),
  ).toBeInTheDocument();
});

it("a routine a run saves in a chat adds no card once the run ends", async () => {
  const engine = new FakeEngine();
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Review my pipeline every Monday{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    engine.routineSavedIn(run.sessionId, saved({ id: "pipeline", name: "Monday pipeline" }));
    run.complete("Saved: every Monday at 7 I review your pipeline and write a PDF.");
  });
  expect(
    await within(sessionLog()).findByText(
      "Saved: every Monday at 7 I review your pipeline and write a PDF.",
    ),
  ).toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "Monday pipeline" })).toBeNull();
});

it("shows what a routine found in the chat it was asked in while that chat is open", async () => {
  const engine = new FakeEngine();
  engine.seed(
    "kofi-chat",
    [
      ["rep", "Tell me when Kofi replies"],
      ["atlas", "I'll tell you here when Kofi replies."],
    ],
    "Kofi watch",
  );
  const { user } = await openMainWindow({ engine });
  await user.click(await screen.findByRole("button", { name: "Kofi watch" }));
  await within(sessionLog()).findByText("I'll tell you here when Kofi replies.");
  await act(async () => {
    engine.atlasSaid("kofi-chat", "Kofi replied: he confirmed the 4-5 November visit.");
  });
  expect(
    await within(sessionLog()).findByText("Kofi replied: he confirmed the 4-5 November visit."),
  ).toBeInTheDocument();
});
