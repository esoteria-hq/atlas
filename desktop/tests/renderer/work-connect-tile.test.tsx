// Connect tiles (FIX-SPEC-AREAS 4.3): one for each app of the area's kinds the user has not connected
// that a listed starter needs, three at most, the most unlocked first; `Connect` and the app's own
// line of what it is (ESO-170); no key inside: the press opens the app's connect steps, which hold
// the one Connect key.
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { areaById, type ListedStarter } from "../../src/renderer/app/work/areas";
import { ConnectTile, connectTilesFor } from "../../src/renderer/app/work/ConnectTile";
import { StarterTile } from "../../src/renderer/app/work/StarterTile";
import { createNavigator, NavigatorContext } from "../../src/renderer/store/nav";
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

  it("leaves out an app the board already invites the user to connect (ESO-170)", () => {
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
    const seen = { ...stripe, why: "You had Stripe open on 6 days in the past month." };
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
  it("invites the user to connect in the app's own words, holds no key and opens the connect steps (ESO-170)", async () => {
    const onOpen = vi.fn();
    const app = { ...connector("ramp", "Ramp", "finance", "off"), what: "Your card spend." };
    render(
      <ul>
        <ConnectTile app={app} onOpen={onOpen} />
      </ul>,
    );
    const tile = screen.getByRole("button", { name: "Ramp" });
    expect(tile).toHaveTextContent("Connect");
    expect(tile).toHaveTextContent("Your card spend.");
    expect(tile.textContent).not.toMatch(/Unlocks/);
    // The tile is the one key: the word invites, the press opens the connect steps.
    expect(tile.querySelector("button")).toBeNull();
    expect(screen.getAllByRole("button")).toHaveLength(1);
    await userEvent.setup().click(tile);
    expect(onOpen).toHaveBeenCalledOnce();
  });

  it("says why in place of its fixed line when the engine sends one", () => {
    const why = "You had Ramp open on 6 days in the past month.";
    render(
      <ul>
        <ConnectTile
          app={{ ...connector("ramp", "Ramp", "finance", "off"), what: "Your card spend.", why }}
          onOpen={vi.fn()}
        />
      </ul>,
    );
    const tile = screen.getByRole("button", { name: "Ramp" });
    expect(tile.querySelector("[data-connect-line]")).toHaveTextContent(why);
    expect(tile.textContent).not.toContain("Your card spend.");
  });
});

describe("an app's mark on the start tiles (the end review, Marketing 1 and 2)", () => {
  it("wears the app's logo where it has one, else its monogram, never the plug", () => {
    render(
      <ul>
        <ConnectTile
          app={{ ...connector("instantly", "Instantly", "outreach", "off"), monogram: "In" }}
          onOpen={vi.fn()}
        />
        <ConnectTile app={connector("hubspot", "HubSpot", "crm", "off")} onOpen={vi.fn()} />
      </ul>,
    );
    const instantly = screen.getByRole("button", { name: "Instantly" });
    expect(instantly.querySelector("[data-app-monogram]")).toHaveTextContent("In");
    const hubspot = screen.getByRole("button", { name: "HubSpot" });
    expect(hubspot.querySelector("[data-app-monogram]")).toBeNull();
    expect(hubspot.querySelector("svg path")).not.toBeNull();
    expect(document.querySelector('[data-icon="plug"]')).toBeNull();
  });

  it("wraps an app's name to two lines before it is cut", () => {
    render(
      <ul>
        <ConnectTile app={connector("ramp", "Ramp", "finance", "off")} onOpen={vi.fn()} />
      </ul>,
    );
    expect(screen.getByText("Ramp")).toHaveClass("line-clamp-2");
  });

  it("marks a start that waits on an app with that app's monogram, never the plug", () => {
    const starter = waiting("using-instantly", {
      title: "A campaign to many people",
      say: "Set up a new Instantly campaign for ",
      whole: false,
      app: "instantly",
      needsName: "Instantly",
    });
    render(
      <NavigatorContext value={createNavigator()}>
        <ul>
          <StarterTile
            starter={starter}
            mark="mail"
            pinned={false}
            isNew={false}
            app={{ ...connector("instantly", "Instantly", "outreach", "off"), monogram: "In" }}
            made={null}
            waits={false}
            onStart={vi.fn()}
            onConnect={vi.fn()}
            onPin={vi.fn()}
          />
        </ul>
      </NavigatorContext>,
    );
    const tile = screen.getByRole("button", { name: "A campaign to many people" });
    expect(tile.querySelector("[data-app-monogram]")).toHaveTextContent("In");
    expect(tile.querySelector('[data-icon="plug"]')).toBeNull();
    // Restated (7.1): a start key's title is never clamped; it was `line-clamp-2`.
    expect(screen.getByText("A campaign to many people").className).not.toMatch(/line-clamp/);
  });
});

describe("the gallery's connect key, shaped as a start key (V-R30; DESIGN-ROUND-START-TILES 2.1)", () => {
  it("draws the app's 24 px seat, Connect at the top right, its name and line at the foot", () => {
    render(
      <ul>
        <ConnectTile
          app={{
            ...connector("instantly", "Instantly", "outreach", "off"),
            monogram: "In",
            what: "Your cold email campaigns.",
          }}
          onOpen={vi.fn()}
        />
      </ul>,
    );
    const tile = screen.getByRole("button", { name: "Instantly" });
    // C5, restated: was `min-h-[120px]` on the card's shadow and a 28 px seat (`size-7`); now a
    // 144 px chalk key and a 24 px seat.
    expect(tile).toHaveClass("h-36", "bg-paper");
    expect(tile).not.toHaveClass("min-h-[120px]");
    expect(tile.className).not.toMatch(/aspect-|shadow-\(--shadow-card\)/);
    const mark = tile.querySelector("[data-connect-app]");
    expect(mark).toHaveClass("[&>span]:size-6", "[&>span]:rounded-[6px]");
    expect(mark).toHaveClass(
      "[&>span]:bg-paper-2",
      "[&>span]:shadow-[inset_0_0_0_1px_var(--color-hair-2)]",
    );
    expect(mark?.querySelector("[data-app-monogram]")).toHaveTextContent("In");
    expect(mark?.parentElement).toHaveTextContent("Connect");
    const line = tile.querySelector("[data-connect-line]");
    expect(line).toHaveTextContent("Your cold email campaigns.");
    expect(line?.className).not.toMatch(/line-clamp|truncate|text-ellipsis/);
    expect(line).toHaveAttribute("data-line-form", "whole");
    // Nothing waits for hover: there is no caption under the tile.
    expect(tile.closest("li")?.querySelector("[data-tile-caption]")).toBeNull();
  });

  it("sets its name and line together at the key's foot, as a start key's words (2.1)", () => {
    render(
      <ul>
        <ConnectTile
          app={connector("instantly", "Instantly", "outreach", "off")}
          onOpen={vi.fn()}
        />
      </ul>,
    );
    const name = screen.getByText("Instantly");
    // Restated (M-9): the name was anchored to the top (`pt-3`); now it sits with its line at the
    // foot.
    expect(name).not.toHaveClass("pt-3");
    expect(name.closest("[data-key-words]")).toHaveClass("mt-auto");
  });

  it("raises on hover and focus as a start key does (7.2)", () => {
    render(
      <ul>
        <ConnectTile
          app={connector("instantly", "Instantly", "outreach", "off")}
          onOpen={vi.fn()}
        />
      </ul>,
    );
    const tile = screen.getByRole("button", { name: "Instantly" });
    expect(tile).not.toHaveClass("raise");
    // Keyboard focus lights it (8.3 H14: keyboard-led, the tile holding focus).
    document.documentElement.dataset.keyboard = "";
    fireEvent.focus(tile);
    expect(tile).toHaveClass("raise", "active:shadow-(--shadow-edge)");
    expect(tile).not.toHaveClass("bg-paper");
    delete document.documentElement.dataset.keyboard;
  });
});
