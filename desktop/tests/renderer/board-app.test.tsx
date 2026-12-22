// An area's apps, rows of the area page's right column: a connected app says its state in the
// Connectors page's own words, wears the pause mark when it needs the user and opens Connectors on
// that app; with no money app connected, Finance's `Money apps` is led by the not-connected ones,
// each inviting the user to connect it. And an unread read is marked unread (as round 6's Marketing
// rows did).
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { statusOf } from "../../src/renderer/app/connectors";
import type { Connector } from "../../src/renderer/api/connectors";
import { AppsSide, boardShelves } from "../../src/renderer/app/work/board";
import { ReadTile } from "../../src/renderer/app/work/board/ReadTile";
import { createNavigator } from "../../src/renderer/store/nav";
import { doc, draw, emptyReads, NOW } from "./board-fixtures";
import { connector } from "./work-fixtures";

const STRIPE: Connector = {
  ...connector("stripe", "Stripe", "finance"),
  access: {
    read: {
      found: "38 subscriptions",
      at: new Date(NOW - 20 * 60_000).toISOString(),
    },
  },
};
const QUICKBOOKS: Connector = {
  ...connector("quickbooks", "QuickBooks", "finance", "need"),
  issue: { note: "stopped accepting Atlas's sign-in" },
};

const side = (apps: readonly Connector[]) => (
  <AppsSide id="moneyApps" label="Money apps" apps={apps} offline={false} now={NOW} />
);

describe("an area's apps", () => {
  it("says each app's state in the Connectors page's words, with what Atlas found there", () => {
    draw(side([STRIPE]));
    const row = screen.getByRole("button", { name: "Stripe" });
    expect(row).toHaveTextContent(statusOf(STRIPE, false, new Date(NOW)));
    expect(row).toHaveTextContent("38 subscriptions");
    expect(row.querySelector('[data-icon="pause"]')).toBeNull();
  });

  it("wears the pause mark when it needs the user, with its state in the page's words", () => {
    draw(side([QUICKBOOKS]));
    const row = screen.getByRole("button", { name: "QuickBooks" });
    expect(row.querySelector('[data-icon="pause"]')).not.toBeNull();
    expect(row).toHaveTextContent(statusOf(QUICKBOOKS, false, new Date(NOW)));
  });

  it("opens Connectors on that app", async () => {
    const user = userEvent.setup();
    const navigator = createNavigator();
    draw(side([STRIPE]), { navigator });
    const card = screen.getByRole("region", { name: /^Money apps/ });
    await user.click(within(card).getByRole("button", { name: "Stripe" }));
    expect(navigator.$nav.get()).toMatchObject({ section: "connectors", id: "stripe" });
  });

  it("draws nothing with no app", () => {
    const { container } = draw(side([]));
    expect(container).toBeEmptyDOMElement();
  });

  it("leads Money apps with the not-connected finance apps when none is connected", () => {
    const off = [
      connector("ramp", "Ramp", "finance", "off"),
      connector("mercury", "Mercury", "finance", "off"),
      connector("hubspot", "HubSpot", "crm", "off"),
    ];
    const reads = emptyReads("finance", { notConnected: off });
    expect(boardShelves(reads).moneyApps.map((a) => a.id)).toEqual(["ramp", "mercury"]);
  });

  it("invites the user to connect an app, in the app's own words", () => {
    const mercury = {
      ...connector("mercury", "Mercury", "finance", "off"),
      what: "Bank accounts, balances and transactions, read-only",
    };
    draw(side([mercury]));
    const row = screen.getByRole("button", { name: "Mercury" });
    expect(row).toHaveTextContent("Connect");
    expect(row).toHaveTextContent("Bank accounts, balances and transactions, read-only");
    // The row is the one key: the word invites, the press opens the connect steps.
    expect(screen.queryByRole("button", { name: "Connect" })).toBeNull();
  });

  it("leads with a money app the engine says why to connect, saying it in place of its line", () => {
    const why = "You had Mercury open on 6 days in the past month.";
    const off: Connector[] = [
      { ...connector("ramp", "Ramp", "finance", "off"), what: "Card spend" },
      {
        ...connector("mercury", "Mercury", "finance", "off"),
        what: "Bank accounts",
        copy: { why },
      },
    ];
    const reads = emptyReads("finance", { notConnected: off });
    const shelves = boardShelves(reads);
    expect(shelves.moneyApps.map((a) => a.id)).toEqual(["mercury", "ramp"]);
    draw(side(shelves.moneyApps));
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
  it("wears the app's logo, else its monogram, and never the plug", () => {
    const apps: Connector[] = [
      connector("instantly", "Instantly", "outreach", "off"),
      connector("agentmail", "AgentMail", "outreach", "off"),
      { ...connector("stripe", "Stripe", "finance"), monogram: "St" },
      {
        ...connector("apple_mail", "Mail", "mail_and_calendar", "off"),
        copy: { glyph: "mail" },
      },
    ];
    apps.push(connector("a_new_app", "A new app", "outreach", "off"));
    const { container } = draw(side(apps));
    expect(container.querySelector('[data-icon="plug"]')).toBeNull();
    const monograms = [...container.querySelectorAll("[data-app-monogram]")].map(
      (m) => m.textContent,
    );
    expect(monograms).toEqual(["A "]);
    const stripe = screen.getByRole("button", { name: "Stripe" });
    expect(stripe.querySelector("svg path")).not.toBeNull();
    expect(stripe.querySelector("[data-app-monogram]")).toBeNull();
    const mail = screen.getByRole("button", { name: "Mail" });
    expect(mail.querySelector('[data-icon="mail"]')).not.toBeNull();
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
