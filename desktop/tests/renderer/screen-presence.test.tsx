// The desktop tells the engine when the user is about to need a chat's cloud computer (typing in
// the chat, never clearing the box), once a minute at most; the engine decides whether to wake it.
// Opening a chat, focusing the window and opening the Screen only watch, so they tell nothing.
import { screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openFromRail, openSessionPage } from "./open-session";

const PRICING = "https://acme.com/pricing";

const presence = (engine: FakeEngine) =>
  engine.requests
    .filter((request) => request.method === "computer.presence")
    .map((request) => request.params);

/** A chat whose cloud computer has worked for it, open on its page. */
async function browsing(engine: FakeEngine) {
  const { user, messageBox } = await openSessionPage(engine);
  await user.type(messageBox(), "Open Acme's pricing{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() =>
    engine.publish(run.sessionId, "computer.update", {
      state: "ready",
      text: "Using the cloud computer",
      page_title: "Acme pricing",
      page_url: PRICING,
      route: "cloud",
      held_by: "atlas",
      lifecycle: "ready",
    }),
  );
  return { user, messageBox, run };
}

it("typing in a chat whose cloud computer worked tells the engine once", async () => {
  const engine = new FakeEngine();
  const { user, messageBox, run } = await browsing(engine);

  await user.type(messageBox(), "And the plans");

  expect(presence(engine)).toEqual([{ session_id: run.sessionId, intent: "typing" }]);
});

it("clearing the message box is not typing and tells the engine nothing", async () => {
  const engine = new FakeEngine();
  const { user, messageBox } = await browsing(engine);
  await user.type(messageBox(), "And the plans");
  const reported = presence(engine).length;
  // A minute on, the next real typing would tell the engine again.
  vi.setSystemTime(Date.now() + 61_000);

  try {
    await user.clear(messageBox());
    await user.type(messageBox(), "   ");
  } finally {
    vi.useRealTimers();
  }

  expect(presence(engine)).toHaveLength(reported);
});

it("opening a chat, focusing the window or the message box, and opening the Screen tell the engine nothing", async () => {
  const engine = new FakeEngine();
  const { user, messageBox, run } = await browsing(engine);
  engine.title(run.sessionId, "Acme pricing");
  await engineDoes(() => run.toolStart("nav", "OpenUrl", { url: PRICING }));

  await user.click(
    within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", {
      name: "Home",
    }),
  );
  await openFromRail("Acme pricing");
  await engineDoes(() => {
    window.dispatchEvent(new FocusEvent("blur"));
    window.dispatchEvent(new FocusEvent("focus"));
  });
  await user.click(messageBox());
  await user.click(screen.getByRole("button", { name: "Close" }));
  await user.click(screen.getByRole("button", { name: "Cloud computer" }));

  expect(presence(engine)).toEqual([]);
  // Still a chat whose computer worked: typing in it tells the engine.
  await user.type(messageBox(), "And the plans");
  expect(presence(engine)).toEqual([{ session_id: run.sessionId, intent: "typing" }]);
});

it("typing in a chat that never used the cloud computer tells the engine nothing", async () => {
  const engine = new FakeEngine();
  const { user, messageBox } = await openSessionPage(engine);

  await user.type(messageBox(), "Hello");

  expect(presence(engine)).toEqual([]);
});
