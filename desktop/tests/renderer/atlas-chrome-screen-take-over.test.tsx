// Guarding Atlas's browser against accidental click-to-take-over while Atlas works or watches.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { drawn } from "./fake-screen-view";
import { engineDoes, openSessionPage } from "./open-session";

const PRICING = "https://acme.com/pricing";
const WATCHING =
  "Atlas's browser is open in its own window for you to watch, and Atlas keeps working in it. To click or type there yourself, press Take over first. The window closes once Atlas is done with it.";
const SHOW = "Open in a window";
const BROWSING = "Atlas is browsing. Press Take over to use the page.";
const PAGE = "Atlas's browser's page";

const sidePane = () => screen.getByRole("complementary", { name: "Atlas's browser" });

async function openBrowserPane(engine: FakeEngine) {
  const { user, messageBox } = await openSessionPage(engine);
  await user.type(messageBox(), "Check flights{Enter}");
  const run = await engine.nextRun();
  engine.cloud.browser = "atlas_chrome";
  await engineDoes(() =>
    engine.publish(run.sessionId, "computer.update", {
      state: "ready",
      text: "Using the browser",
      page_title: "Google Flights",
      page_url: PRICING,
      held_by: "atlas",
      route: "cloud",
      lifecycle: "ready",
    }),
  );
  await waitFor(() => expect(drawn).toHaveLength(1));
  return { user, run };
}

describe("click-to-take-over guards on Atlas's browser", () => {
  it("says to press Take over while Atlas is actively browsing in the chat, even without a running task row", async () => {
    const engine = new FakeEngine();
    const { user, run } = await openBrowserPane(engine);
    await engineDoes(() => run.status("Checking fares on Google Flights", true));

    await user.click(within(sidePane()).getByLabelText(PAGE));

    await waitFor(() => expect(within(sidePane()).getByText(BROWSING)).toBeVisible());
    expect(engine.screenControl).toEqual([]);
    expect(drawn[0]?.viewOnly).toBe(true);
  });

  it("never takes over on a click while the external window is shown for watching", async () => {
    const engine = new FakeEngine();
    const { user, run } = await openBrowserPane(engine);
    await user.click(within(sidePane()).getByRole("button", { name: SHOW }));
    await waitFor(() => expect(within(sidePane()).getByText(WATCHING)).toBeVisible());

    await user.click(within(sidePane()).getByLabelText(PAGE));

    expect(engine.screenControl).toEqual([{ asked: "show", session: run.sessionId }]);
    expect(within(sidePane()).getByText(WATCHING)).toBeVisible();
    expect(drawn[0]?.viewOnly).toBe(true);
  });
});
