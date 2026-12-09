// Expanding Atlas's browser keeps the live /screen stream open and paints no dotlight behind it.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { drawn } from "./fake-screen-view";
import { engineDoes, openSessionPage } from "./open-session";

const PRICING = "https://acme.com/pricing";
const sidePane = () => screen.getByRole("complementary", { name: "Atlas's browser" });
const ticketsAsked = (engine: FakeEngine) =>
  engine.requests.filter((request) => request.method === "screen.open");

describe("expanding Atlas's browser", () => {
  it("keeps the stream connected and adds no dotlight behind it", async () => {
    const engine = new FakeEngine();
    const { user, messageBox } = await openSessionPage(engine);
    await user.type(messageBox(), "Open Acme's pricing{Enter}");
    const run = await engine.nextRun();
    engine.cloud.browser = "atlas_chrome";
    await engineDoes(() =>
      engine.publish(run.sessionId, "computer.update", {
        state: "ready",
        text: "Using the browser",
        page_title: "Acme pricing",
        page_url: PRICING,
        held_by: "atlas",
        route: "cloud",
        lifecycle: "ready",
      }),
    );
    await waitFor(() => expect(drawn).toHaveLength(1));
    expect(ticketsAsked(engine)).toHaveLength(1);

    await user.click(within(sidePane()).getByRole("button", { name: "Expand" }));

    const expanded = sidePane();
    expect(within(expanded).getByRole("button", { name: "Show the chat" })).toBeVisible();
    expect(expanded.classList.contains("dotlight")).toBe(false);
    expect(expanded.classList.contains("dotlight-working")).toBe(false);
    expect(drawn).toHaveLength(1);
    expect(ticketsAsked(engine)).toHaveLength(1);

    await user.click(within(expanded).getByRole("button", { name: "Show the chat" }));

    expect(within(sidePane()).getByRole("button", { name: "Expand" })).toBeVisible();
    expect(drawn).toHaveLength(1);
    expect(ticketsAsked(engine)).toHaveLength(1);
  });
});
