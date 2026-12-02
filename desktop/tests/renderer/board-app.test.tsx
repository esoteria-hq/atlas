// App tiles (FIX-SPEC-AREAS 4.2, 6; round 6's money app rows, carried over, A-R22, S-18): a connected
// app says its state in the Connectors page's own words, `Atlas reads this` when raised, wears the
// pause mark when it needs the user and opens Connectors on that app; with no money app connected,
// Finance's `Money apps` is led by the not-connected ones as connect tiles. And an unread read is
// marked unread (as round 6's Marketing rows did).
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { statusOf } from "../../src/renderer/app/connectors";
import { boardShelves, BoardView } from "../../src/renderer/app/work/board";
import { AppTile } from "../../src/renderer/app/work/board/AppTile";
import { ReadTile } from "../../src/renderer/app/work/board/ReadTile";
import { createNavigator } from "../../src/renderer/store/nav";
import { doc, draw, emptyReads, must, NOW } from "./board-fixtures";
import { connector } from "./work-fixtures";

const STRIPE = {
  ...connector("stripe", "Stripe", "finance"),
  found: "38 subscriptions",
  readAt: new Date(NOW - 20 * 60_000).toISOString(),
};
const QUICKBOOKS = {
  ...connector("quickbooks", "QuickBooks", "finance", "need"),
  note: "stopped accepting Atlas's sign-in",
};

describe("an app tile", () => {
  it("says its state in the Connectors page's words, and Atlas reads this when raised", async () => {
    const user = userEvent.setup();
    draw(<AppTile app={STRIPE} offline={false} now={NOW} onOpen={() => {}} />);
    const tile = screen.getByRole("button", { name: "Stripe" });
    const state = statusOf(STRIPE, false, new Date(NOW));
    expect(tile).toHaveTextContent(state);
    expect(tile).toHaveTextContent("38 subscriptions");
    expect(screen.queryByText("Atlas reads this")).toBeNull();
    await user.hover(tile);
    expect(screen.getByText("Atlas reads this")).toBeVisible();
    expect(tile.querySelector('[data-icon="pause"]')).toBeNull();
  });

  it("wears the pause mark when it needs the user, with its state in the page's words", () => {
    draw(<AppTile app={QUICKBOOKS} offline={false} now={NOW} onOpen={() => {}} />);
    const tile = screen.getByRole("button", { name: "QuickBooks" });
    expect(tile.querySelector('[data-icon="pause"]')).not.toBeNull();
    expect(tile).toHaveTextContent(statusOf(QUICKBOOKS, false, new Date(NOW)));
  });

  it("opens Connectors on that app from Finance's Money apps", async () => {
    const user = userEvent.setup();
    const navigator = createNavigator();
    const reads = emptyReads("finance", { connected: [STRIPE] });
    draw(
      <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={new Set()} />,
      { navigator },
    );
    const shelf = screen.getByRole("region", { name: "Money apps" });
    await user.click(within(shelf).getByRole("button", { name: "Stripe" }));
    expect(navigator.$nav.get()).toMatchObject({ section: "connectors", id: "stripe" });
  });

  it("leads Money apps with the not-connected finance apps when none is connected", () => {
    const off = [
      connector("ramp", "Ramp", "finance", "off"),
      connector("mercury", "Mercury", "finance", "off"),
      connector("hubspot", "HubSpot", "crm", "off"),
    ];
    const reads = emptyReads("finance", { notConnected: off });
    expect(boardShelves(reads).moneyApps.map((a) => a.id)).toEqual(["ramp", "mercury"]);
    const { container } = draw(
      <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={new Set()} />,
    );
    const tiles = container.querySelectorAll("[data-shelf=moneyApps] [data-board-tile]");
    expect([...tiles].map((t) => t.getAttribute("data-board-tile"))).toEqual([
      "connect",
      "connect",
    ]);
    // A connect tile carries no Connect key: its press opens the connect steps.
    expect(screen.queryByRole("button", { name: "Connect" })).toBeNull();
  });

  it("invites the user to connect each money app, in the app's own words (ESO-170)", () => {
    const mercury = {
      ...connector("mercury", "Mercury", "finance", "off"),
      what: "Bank accounts, balances and transactions, read-only",
    };
    const reads = emptyReads("finance", { notConnected: [mercury] });
    draw(
      <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={new Set()} />,
    );
    const tile = screen.getByRole("button", { name: "Mercury" });
    expect(tile).toHaveTextContent("Connect");
    expect(tile).toHaveTextContent("Bank accounts, balances and transactions, read-only");
    expect(tile.textContent).not.toMatch(/Unlocks/);
    // The tile is the one key: the word invites, the press opens the connect steps.
    expect(screen.queryByRole("button", { name: "Connect" })).toBeNull();
  });

  it("leads with a money app the engine says why to connect, saying it in place of its line", () => {
    const why = "You had Mercury open on 6 days in the past month.";
    const off = [
      { ...connector("ramp", "Ramp", "finance", "off"), what: "Card spend" },
      { ...connector("mercury", "Mercury", "finance", "off"), what: "Bank accounts", why },
    ];
    const reads = emptyReads("finance", { notConnected: off });
    expect(boardShelves(reads).moneyApps.map((a) => a.id)).toEqual(["mercury", "ramp"]);
    draw(
      <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={new Set()} />,
    );
    const mercury = screen.getByRole("button", { name: "Mercury" });
    expect(mercury).toHaveTextContent(why);
    expect(mercury.textContent).not.toContain("Bank accounts");
    expect(screen.getByRole("button", { name: "Ramp" })).toHaveTextContent("Card spend");
  });

  it("draws only connected apps once one is connected", () => {
    const reads = emptyReads("finance", {
      connected: [STRIPE],
      notConnected: [connector("ramp", "Ramp", "finance", "off")],
    });
    expect(boardShelves(reads).moneyApps.map((a) => a.id)).toEqual(["stripe"]);
  });
});

describe("an app's own mark (the end review)", () => {
  it("wears the app's logo, else its monogram, and never the plug, on connect and app tiles", () => {
    const apps = [
      connector("instantly", "Instantly", "outreach", "off"),
      connector("agentmail", "AgentMail", "outreach", "off"),
      { ...connector("stripe", "Stripe", "finance"), monogram: "St" },
      // An app on this Mac wears its glyph, as on the Connectors page (ESO-179).
      { ...connector("apple_mail", "Mail", "mail_and_calendar", "off"), glyph: "mail" as const },
    ];
    const { container } = draw(
      <>
        {apps.map((app) => (
          <AppTile key={app.id} app={app} offline={false} now={NOW} onOpen={() => {}} />
        ))}
      </>,
    );
    expect(container.querySelector('[data-icon="plug"]')).toBeNull();
    const monograms = [...container.querySelectorAll("[data-app-monogram]")].map(
      (m) => m.textContent,
    );
    expect(monograms).toEqual(["In", "Ag"]);
    const stripe = screen.getByRole("button", { name: "Stripe" });
    expect(stripe.querySelector("svg path")).not.toBeNull();
    expect(stripe.querySelector("[data-app-monogram]")).toBeNull();
    const mail = screen.getByRole("button", { name: "Mail" });
    expect(mail.querySelector('[data-icon="mail"]')).not.toBeNull();
    // At 40 px on the board, a mark has a size, not a share (V-R26, V-R28).
    for (const mark of container.querySelectorAll(
      "[data-app-monogram], [data-app-logo], [data-app-glyph]",
    ))
      expect(mark).toHaveClass("size-10");
  });

  it("wraps a tile's line to two lines before it is cut", () => {
    const app = {
      ...connector("instantly", "Instantly", "outreach", "off"),
      what: "Your campaigns, their numbers and the replies they bring in, read every hour",
    };
    const { container } = draw(<AppTile app={app} offline={false} now={NOW} onOpen={() => {}} />);
    const line = must(container.querySelector("[data-face-line]"));
    expect(line).toHaveClass("line-clamp-2");
    expect(line).not.toHaveClass("truncate");
  });
});

describe("a read tile", () => {
  it("marks an unread document: New, and `<title>, unread` as its name", () => {
    draw(<ReadTile doc={doc("d1", { title: "Cash for 13 weeks" })} now={NOW} onOpen={() => {}} />);
    const tile = screen.getByRole("button", { name: "Cash for 13 weeks, unread" });
    expect(tile).toHaveTextContent("New");
  });

  it("names a read one by its title alone, with no New", () => {
    draw(
      <ReadTile
        doc={doc("d2", { title: "Where the money went", readAt: new Date(NOW).toISOString() })}
        now={NOW}
        onOpen={() => {}}
      />,
    );
    const tile = screen.getByRole("button", { name: "Where the money went" });
    expect(tile).not.toHaveTextContent("New");
  });
});
