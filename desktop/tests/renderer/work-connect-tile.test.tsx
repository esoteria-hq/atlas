// Connect tiles.
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Connector } from "../../src/renderer/api/connectors";
import { areaById, type ListedStarter } from "../../src/renderer/app/work/areas";
import { AppChip } from "../../src/renderer/app/work/board/AppChip";
import { AreaApps, connectTilesFor } from "../../src/renderer/app/work/ConnectTile";
import { connector } from "./work-fixtures";

const finance = areaById("finance");
if (!finance) throw new Error("table");

const waiting = (id: string, extra: Partial<ListedStarter>): ListedStarter => ({
  id,
  skill: id,
  kind: "books",
  title: id,
  say: `${id}.`,
  whole: true,
  acts: false,
  canRun: false,
  needsName: "x",
  ...extra,
});

describe("which connect tiles end the grid", () => {
  const ramp = connector("ramp", "Ramp", "finance", "off");
  const stripe = connector("stripe", "Stripe", "finance", "off");
  const mercury = connector("mercury", "Mercury", "finance", "off");
  const xero = connector("xero", "Xero", "finance", "off");
  const brex = connector("brex", "Brex", "finance", "on");

  it("counts what each unlocks, the most first, and draws none that unlocks nothing", () => {
    const starters = [
      waiting("cleanup", { app: "ramp" }),
      waiting("receipts", { app: "ramp" }),
      waiting("failed", { app: "stripe" }),
    ];
    const tiles = connectTilesFor(finance, starters, [stripe, ramp, xero, brex]);
    expect(tiles.map(({ app, unlocks }) => [app.id, unlocks])).toEqual([
      ["ramp", 2],
      ["stripe", 1],
    ]);
  });

  it("counts a starter that needs the kind for every app of it, and draws three at most", () => {
    const starters = [waiting("match", { needs: "finance" }), waiting("spend", { app: "mercury" })];
    const tiles = connectTilesFor(finance, starters, [ramp, stripe, mercury, xero]);
    expect(tiles).toHaveLength(3);
    expect(tiles[0]).toMatchObject({ unlocks: 2 });
    expect(tiles[0]?.app.id).toBe("mercury");
  });

  it("leaves out an app the board already invites the user to connect", () => {
    const starters = [waiting("cleanup", { app: "ramp" }), waiting("failed", { app: "stripe" })];
    const tiles = connectTilesFor(finance, starters, [stripe, ramp], new Set(["ramp"]));
    expect(tiles.map(({ app }) => app.id)).toEqual(["stripe"]);
  });

  it("puts an app with a why first, before one that unlocks more", () => {
    const starters = [
      waiting("cleanup", { app: "ramp" }),
      waiting("receipts", { app: "ramp" }),
      waiting("failed", { app: "stripe" }),
    ];
    const seen: Connector = {
      ...stripe,
      copy: { why: "You had Stripe open on 6 days in the past month." },
    };
    const tiles = connectTilesFor(finance, starters, [ramp, seen]);
    expect(tiles.map(({ app }) => app.id)).toEqual(["stripe", "ramp"]);
  });

  it("draws none for a connected app or a starter that can run", () => {
    expect(connectTilesFor(finance, [waiting("x", { app: "brex" })], [brex])).toEqual([]);
    expect(connectTilesFor(finance, [waiting("y", { app: "ramp", canRun: true })], [ramp])).toEqual(
      [],
    );
  });
});

describe("a connect tile", () => {
  it("invites the user to connect in the app's own words, holds no key and opens the connect steps", async () => {
    const onOpen = vi.fn();
    const app = { ...connector("ramp", "Ramp", "finance", "off"), what: "Your card spend." };
    render(
      <ul>
        <AppChip app={app} line={app.what} onOpen={onOpen} />
      </ul>,
    );
    const tile = screen.getByRole("button", { name: "Ramp" });
    expect(tile).toHaveAccessibleDescription("Connect. Your card spend.");
    expect(tile.querySelector("[data-icon=plus]")).not.toBeNull();
    expect(tile.textContent).not.toMatch(/Unlocks/);
    expect(tile.querySelector("button")).toBeNull();
    expect(screen.getAllByRole("button")).toHaveLength(1);
    await userEvent.setup().click(tile);
    expect(onOpen).toHaveBeenCalledOnce();
  });

  it("says why in place of its fixed line when the engine sends one", () => {
    const why = "You had Ramp open on 6 days in the past month.";
    render(
      <ul>
        <AreaApps
          area={{ label: "Finance" }}
          apps={[
            {
              app: {
                ...connector("ramp", "Ramp", "finance", "off"),
                what: "Your card spend.",
                copy: { why },
              },
              unlocks: 1,
            },
          ]}
          onOpen={vi.fn()}
        />
      </ul>,
    );
    const tile = screen.getByRole("button", { name: "Ramp" });
    expect(tile).toHaveAccessibleDescription(`Connect. ${why}`);
    expect(tile).toHaveAttribute("title", why);
  });
});

describe("an app's mark on the start tiles (the end review, Marketing 1 and 2)", () => {});

describe("an app on an area's page", () => {
  it("is one line: its mark, its name, and a plus while it waits to be connected", () => {
    render(
      <ul>
        <AppChip
          app={connector("instantly", "Instantly", "outreach", "off")}
          line="Your cold email campaigns."
          onOpen={vi.fn()}
        />
      </ul>,
    );
    const tile = screen.getByRole("button", { name: "Instantly" });
    expect(tile.textContent).toBe("Instantly");
    expect(tile.querySelector('[data-app-logo="instantly"]')).not.toBeNull();
    expect(tile.lastElementChild).toHaveAttribute("data-icon", "plus");
  });

  it("says how a connected one stands in the plus's place", () => {
    render(
      <ul>
        <AppChip
          app={connector("instantly", "Instantly", "outreach", "on")}
          line={null}
          state="Working"
          onOpen={vi.fn()}
        />
      </ul>,
    );
    const tile = screen.getByRole("button", { name: "Instantly" });
    expect(tile).toHaveTextContent("Working");
    expect(tile.querySelector("[data-icon=plus]")).toBeNull();
  });
});
