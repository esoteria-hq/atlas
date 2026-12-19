// Atlas's browser entry in the chat header and its status pill in the side pane (Design 2).
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { drawn } from "./fake-screen-view";
import { engineDoes, openTeammateSession } from "./open-session";

const sidePane = () => screen.getByRole("complementary", { name: "Atlas's browser" });

describe("Atlas's browser entry and pane status pill", () => {
  it("collapses to an icon toggle when open, expands to Browser + status when closed, and tracks live states", async () => {
    const engine = new FakeEngine();
    engine.cloud.browser = "atlas_chrome";
    const { user, messageBox } = await openTeammateSession(engine);
    await user.type(messageBox(), "Open Acme's pricing{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() =>
      engine.publish(run.sessionId, "computer.update", {
        state: "ready",
        text: "Using the browser",
        page_title: "Acme pricing",
        page_url: "https://acme.com/pricing",
        held_by: "atlas",
        route: "cloud",
        lifecycle: "ready",
      }),
    );

    const entry = screen.getByRole("button", { name: "Atlas's browser" });
    await waitFor(() => expect(drawn.map((view) => view.picture)).toEqual(["page"]));
    expect(entry).not.toHaveTextContent("Atlas's browser");
    expect(entry).not.toHaveTextContent("Browser");
    expect(within(sidePane()).getByText("Awake")).toBeVisible();

    await engineDoes(() => run.status("is browsing", true));
    await waitFor(() => expect(within(sidePane()).getByText("Browsing")).toBeVisible());
    expect(entry.querySelector("[data-browser-dot='browsing']")).not.toBeNull();

    await engineDoes(() => run.status("is browsing", false));
    await engineDoes(() => run.complete());
    await waitFor(() => expect(within(sidePane()).getByText("Awake")).toBeVisible());

    await user.click(within(sidePane()).getByRole("button", { name: "Take over" }));
    await waitFor(() => expect(within(sidePane()).getByText("Yours")).toBeVisible());
    await user.click(within(sidePane()).getByRole("button", { name: "Hand back" }));
    await waitFor(() => expect(within(sidePane()).getByText("Awake")).toBeVisible());

    await engineDoes(() => drawn[0]?.status({ chrome: "closed", window: false }));
    await waitFor(() => expect(within(sidePane()).getByText("Sleeping")).toBeVisible());

    await user.click(entry);
    expect(screen.queryByRole("complementary", { name: "Atlas's browser" })).toBeNull();
    expect(entry).toHaveTextContent("Browser");
    expect(entry).toHaveTextContent("Sleeping");

    await user.click(entry);
    expect(screen.getByRole("complementary", { name: "Atlas's browser" })).toBeVisible();
    expect(entry).not.toHaveTextContent("Browser");
  });
});
