// Public research sources and feeds are tiles on Research: no account sign-in or key, each turned
// on or off in its Manage panel through the engine, and feeds added and removed in theirs.
import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, pickKind } from "./open-main-window";

async function openResearch(engine: FakeEngine) {
  engine.servePublicResearch();
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Connectors/);
  await pickKind(page.user, /^Research/);
  return page;
}

it("turns Hacker News on and off from its tile, with no sign-in", async () => {
  const engine = new FakeEngine();
  const { user, openSignIn } = await openResearch(engine);

  await user.click(await screen.findByRole("button", { name: "Connect Hacker News" }));
  const drawer = await screen.findByRole("dialog", { name: "Hacker News" });
  await user.click(within(drawer).getByRole("button", { name: "Turn on Hacker News" }));

  const tile = within(screen.getByRole("region", { name: "Connected" })).getByRole("article", {
    name: "Hacker News",
  });
  await user.click(within(tile).getByRole("button", { name: "Manage Hacker News" }));
  await user.click(
    within(await screen.findByRole("dialog", { name: "Hacker News" })).getByRole("button", {
      name: "Turn off Hacker News",
    }),
  );
  expect(openSignIn).not.toHaveBeenCalled();
  expect(
    engine.requests
      .filter((request) => request.method === "research.enable")
      .map((request) => request.params),
  ).toEqual([
    { source: "hacker_news", enabled: true },
    { source: "hacker_news", enabled: false },
  ]);
});

it("adds a named public feed, says where it is read, and removes it", async () => {
  const engine = new FakeEngine();
  const { user, openSignIn } = await openResearch(engine);

  await user.click(await screen.findByRole("button", { name: "Connect RSS and Atom feeds" }));
  const drawer = await screen.findByRole("dialog", { name: "RSS and Atom feeds" });
  expect(within(drawer).getByText(/runtime allowance applies/i)).toBeVisible();
  await user.type(within(drawer).getByLabelText("Feed name"), "Launches");
  await user.type(
    within(drawer).getByLabelText("Public HTTPS feed address"),
    "https://publisher.example/feed",
  );
  await user.click(within(drawer).getByRole("button", { name: "Add feed" }));

  expect(await within(drawer).findByText("Launches")).toBeInTheDocument();
  expect(engine.requests.some((r) => r.method === "research.feed_add")).toBe(true);
  expect(openSignIn).not.toHaveBeenCalled();
  await user.click(within(drawer).getByRole("button", { name: "Remove Launches feed" }));
  expect(engine.requests.some((r) => r.method === "research.feed_remove")).toBe(true);
});

it("feeds with no cloud computer to read them never say Working", async () => {
  // Live 2026-11-03 the drawer said Status Working above "Set up the cloud computer before Atlas
  // reads or watches these feeds."
  const engine = new FakeEngine();
  engine.feedsAvailable = false;
  engine.publicFeeds = [
    { id: "feed-1", name: "Launches", url: "https://publisher.example/feed", observed_at: null },
  ];
  const { user } = await openResearch(engine);
  await user.click(await screen.findByRole("button", { name: /RSS and Atom feeds/ }));
  const drawer = await screen.findByRole("dialog", { name: "RSS and Atom feeds" });
  expect(within(drawer).queryByText("Working")).toBeNull();
  expect(within(drawer).getAllByText("Waits for the cloud computer")[0]).toBeVisible();
});
