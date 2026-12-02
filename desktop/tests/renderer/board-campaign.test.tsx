// A campaign tile (FIX-SPEC-AREAS 4.2): its funnel's three bars from the engine's own counts, a
// field it does not send drops its row, the paused and stopped marks, and the words exact.
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import {
  CampaignTile,
  campaignsUnderWay,
  funnelOf,
} from "../../src/renderer/app/work/board/CampaignTile";
import { agoOf } from "../../src/renderer/lib/time";
import { campaign, draw, must, NOW } from "./board-fixtures";

const widths = (container: HTMLElement) =>
  [...container.querySelectorAll<HTMLElement>("[data-funnel]")].map((row) => [
    row.getAttribute("data-funnel"),
    row.querySelector<HTMLElement>("[data-bar]")?.getAttribute("data-share"),
    row.textContent,
  ]);

describe("a campaign tile", () => {
  it("draws people, sent and replied as shares of the people", () => {
    const { container } = draw(
      <CampaignTile campaign={campaign("a")} now={NOW} onOpen={() => {}} />,
    );
    expect(widths(container)).toEqual([
      ["track", "1", "People200"],
      ["sent", "0.6", "Sent120"],
      ["replied", "0.07", "Replied14"],
    ]);
  });

  it("drops a row the engine does not send; with no people, Sent is full width", () => {
    expect(funnelOf({ sent: 40, replied: 10 })).toEqual([
      { word: "Sent", share: 1, count: 40, tone: "sent" },
      { word: "Replied", share: 0.25, count: 10, tone: "replied" },
    ]);
    expect(funnelOf({ people: 30 })).toEqual([
      { word: "People", share: 1, count: 30, tone: "track" },
    ]);
  });

  it("says its age at rest, its counts raised, and opens its chat", async () => {
    const user = userEvent.setup();
    let opened = 0;
    draw(<CampaignTile campaign={campaign("a")} now={NOW} onOpen={() => (opened += 1)} />);
    const tile = screen.getByRole("button", { name: "Campaign a" });
    expect(tile).toHaveTextContent(agoOf((NOW / 1000 - 2 * 86_400) * 1000, new Date(NOW)));
    expect(screen.queryByText("120 sent · 14 replied")).toBeNull();
    expect(tile).toHaveAccessibleDescription("120 sent · 14 replied");
    await user.hover(tile);
    expect(screen.getByText("120 sent · 14 replied")).toBeVisible();
    await user.click(tile);
    expect(opened).toBe(1);
  });

  it("says Paused when paused, and wears the pause mark while Atlas is stopped on it", () => {
    const { container } = draw(
      <>
        <CampaignTile campaign={campaign("p", { status: "paused" })} now={NOW} onOpen={() => {}} />
        <CampaignTile
          campaign={campaign("s", { blockers: ["needs a yes"] })}
          now={NOW}
          onOpen={() => {}}
        />
      </>,
    );
    const states = [...container.querySelectorAll("[data-campaign-state]")].map((s) =>
      s.getAttribute("data-campaign-state"),
    );
    expect(states).toEqual(["paused", "stopped"]);
    expect(screen.getByRole("button", { name: "Campaign p" })).toHaveTextContent("Paused");
    expect(screen.getByRole("button", { name: "Campaign s" })).toHaveAccessibleDescription(
      "120 sent · 14 replied, Atlas is stopped on this campaign",
    );
  });

  it("lists only campaigns under way, newest change first", () => {
    const list = campaignsUnderWay([
      campaign("old", { updated_at: 10 }),
      campaign("draft", { status: "draft" }),
      campaign("done", { status: "completed" }),
      campaign("new", { updated_at: 20 }),
    ]);
    expect(list.map((c) => c.id)).toEqual(["new", "old"]);
  });

  it("draws a stopped campaign's pause mark at 14 px with its age, in a 20 px meta row (E-4)", () => {
    const c = campaign("s", { blockers: ["needs a yes"] });
    const { container } = draw(<CampaignTile campaign={c} now={NOW} onOpen={() => {}} />);
    expect(container.querySelector("[data-campaign-state=stopped] svg")).toHaveClass("size-3.5");
    const meta = container.querySelector("[data-meta]");
    expect(meta).toHaveClass("h-5");
    expect(meta).toHaveTextContent(agoOf(c.updated_at * 1000, new Date(NOW)));
  });

  it("says its age in Make's one wording, as Make's tile says a piece's (fix round 18)", () => {
    for (const hours of [0.5, 5, 30, 24 * 9]) {
      const updated = NOW / 1000 - hours * 3600;
      const { container, unmount } = draw(
        <CampaignTile
          campaign={campaign("a", { updated_at: updated })}
          now={NOW}
          onOpen={() => {}}
        />,
      );
      expect(must(container.querySelector("[data-meta]"))).toHaveTextContent(
        agoOf(updated * 1000, new Date(NOW)),
      );
      unmount();
    }
  });
});
