// What Make opens in its place (a piece, a project's site view) carries a Close key that does what
// Escape does: back on the gallery with focus on the tile that opened it (ESO-164: the open picture
// had no visible way back).
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it } from "vitest";
import type { CodingJobCard } from "../../src/contract/generated";
import { SiteView } from "../../src/renderer/app/make/sites";
import { FakeEngine } from "./fake-engine";
import { openMake, publish, tiles } from "./make-world";
import { acrossChats, drawSites } from "./make-sites-fixtures";

afterEach(() => acrossChats(null));

it("closes an open picture back to the gallery, focus on its tile", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "Santa.png" });
  publish(engine, { name: "Tree.png" });
  const { user } = await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(2));
  const tile = tiles()[1] as HTMLElement;
  const id = tile.getAttribute("data-piece");
  await user.click(tile);
  await waitFor(() => expect(document.querySelector("[data-piece-open]")).not.toBeNull());
  await user.click(screen.getByRole("button", { name: "Close" }));
  await waitFor(() => expect(document.querySelector("[data-piece-open]")).toBeNull());
  await waitFor(() => expect(document.activeElement?.getAttribute("data-piece")).toBe(id));
});

it("closes a project's site view", async () => {
  const user = userEvent.setup();
  const job: CodingJobCard = {
    id: "one",
    session_id: "chat-one",
    title: "Asked one",
    agent: "atlas",
    where: "cloud_computer",
    project: "Quote builder",
    state: "done",
    started_at: Date.now() / 1000 - 600,
  };
  acrossChats([job]);
  let closed = 0;
  drawSites(<SiteView site="Quote builder" onClose={() => (closed += 1)} />);
  await user.click(await screen.findByRole("button", { name: "Close" }));
  expect(closed).toBe(1);
});
