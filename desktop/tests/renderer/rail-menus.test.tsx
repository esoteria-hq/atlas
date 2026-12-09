import { cleanup, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { McpConnectionView } from "../../src/contract/generated";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

const rail = () => screen.getByRole("navigation", { name: "Atlas" });
const workRow = () => within(rail()).getByRole("button", { name: /^Work/ });
const chevron = () => within(rail()).getByRole("button", { name: "Show or hide the areas" });
const areas = () => within(rail()).queryByRole("group", { name: "Work areas" });
const areaRow = (name: string) =>
  within(rail()).getByRole("button", { name: new RegExp(`^${name}(,|$)`) });
const accountRow = () => within(rail()).getByRole("button", { name: /account and settings/ });
const menu = (name: string) => screen.findByRole("menu", { name });
const FIVE = ["Sales", "Marketing", "Finance", "Operations", "Make"];

function lostSlack() {
  const engine = new FakeEngine();
  const slack = engine.connectSlack("dana@northwind.io", "Dana", {
    name: "Northwind",
    address: "northwind.slack.com",
  });
  engine.lose(slack.id, "Slack no longer accepts Atlas's sign-in.");
  return engine;
}

function stoppedInSales(engine: FakeEngine) {
  // Stopped on HubSpot, which the engine places in Sales.
  atlasWork(
    engine,
    "hubspot-lost",
    {
      title: "HubSpot stopped letting Atlas in",
      needs_you: true,
      stuck_reason: "HubSpot no longer accepts Atlas's sign-in.",
      stuck_fix: "connect",
      stuck_connector: "hubspot",
      area: "sales",
    },
    { status: "waiting", wait_reason: "connect" },
  );
  return engine;
}

describe("the Work row", () => {
  it("stands between Needs you and Calendar with the areas shown under it", async () => {
    await openMainWindow({ engine: new FakeEngine() });
    const rows = [...rail().querySelectorAll("[data-rail-pages] button")].map(
      (row) => row.getAttribute("aria-label") ?? row.textContent,
    );
    expect(rows).toEqual([
      "Home",
      "Needs you",
      "Work",
      "Show or hide the areas",
      ...FIVE,
      "Calendar",
      "Rolodex",
      "Routines",
    ]);
    expect(workRow()).not.toHaveAttribute("aria-haspopup");
    expect(chevron()).toHaveAttribute("aria-expanded", "true");
    const group = areas();
    if (!group) throw new Error("no areas");
    expect(
      within(group)
        .getAllByRole("button")
        .map((row) => row.textContent),
    ).toEqual(FIVE);
  });

  it("opens the Work page, and reads as current there", async () => {
    const { user } = await openMainWindow({ engine: new FakeEngine() });
    expect(workRow()).not.toHaveAttribute("aria-current");
    await user.click(workRow());
    expect(await screen.findByRole("heading", { level: 1, name: "Work" })).toBeVisible();
    expect(workRow()).toHaveAttribute("aria-current", "page");
    expect(screen.queryByRole("menu")).toBeNull();
  });

  it("opens each area's page from its row, which reads as current there", async () => {
    const { user } = await openMainWindow({ engine: new FakeEngine() });
    for (const area of FIVE) {
      await user.click(areaRow(area));
      expect(await screen.findByRole("heading", { level: 1, name: area })).toBeVisible();
      expect(areaRow(area)).toHaveAttribute("aria-current", "page");
      expect(workRow()).not.toHaveAttribute("aria-current");
    }
  });

  it("hides the areas by its chevron and shows them again, and keeps the choice", async () => {
    const { user } = await openMainWindow({ engine: new FakeEngine() });
    await user.click(chevron());
    expect(chevron()).toHaveAttribute("aria-expanded", "false");
    expect(areas()).toBeNull();
    for (const area of FIVE)
      expect(within(rail()).queryByRole("button", { name: area })).toBeNull();
    cleanup();
    const again = await openMainWindow({ engine: new FakeEngine() });
    expect(chevron()).toHaveAttribute("aria-expanded", "false");
    await again.user.click(chevron());
    expect(chevron()).toHaveAttribute("aria-expanded", "true");
    expect(areas()).not.toBeNull();
  });

  it("with the areas hidden, reads as current on an area's page", async () => {
    const { user } = await openMainWindow({ engine: new FakeEngine() });
    await user.click(areaRow("Finance"));
    await screen.findByRole("heading", { level: 1, name: "Finance" });
    await user.click(chevron());
    expect(workRow()).toHaveAttribute("aria-current", "page");
  });

  it("reaches the areas by the keyboard: Right arrow shows them and goes to the first, Left comes back", async () => {
    const { user } = await openMainWindow({ engine: new FakeEngine() });
    await user.click(chevron());
    workRow().focus();
    await user.keyboard("{ArrowRight}");
    expect(chevron()).toHaveAttribute("aria-expanded", "true");
    expect(areaRow("Sales")).toHaveFocus();
    await user.keyboard("{ArrowLeft}");
    expect(workRow()).toHaveFocus();
    await user.keyboard("{ArrowRight}{Enter}");
    expect(await screen.findByRole("heading", { level: 1, name: "Sales" })).toBeVisible();
    workRow().focus();
    await user.keyboard("{Enter}");
    expect(await screen.findByRole("heading", { level: 1, name: "Work" })).toBeVisible();
  });

  it("counts what needs the user in each area, and says when Atlas is stopped there with no pause mark", async () => {
    const { user } = await openMainWindow({ engine: stoppedInSales(new FakeEngine()) });
    const sales = await within(rail()).findByRole("button", {
      name: "Sales, 1 needs you",
      description: "Atlas is stopped on something here",
    });
    expect(sales.querySelector("[data-icon='pause']")).toBeNull();
    expect(sales.querySelector("[data-rail-badge]")).toHaveTextContent(/^1$/);
    const finance = areaRow("Finance");
    expect(finance).toHaveAccessibleName("Finance");
    expect(finance.querySelector("[data-icon='pause']")).toBeNull();
    // Shown, the area says it; the Work row says it only while the areas are hidden.
    expect(workRow().querySelector("[data-icon='pause']")).toBeNull();
    await user.click(chevron());
    await waitFor(() =>
      expect(workRow()).toHaveAccessibleDescription("Atlas is stopped on something here"),
    );
    expect(workRow().querySelector("[data-icon='pause']")).toBeNull();
  });
});

describe("the account row", () => {
  it("leaves no foot rows: What Atlas did, Connectors and Settings open from its menu", async () => {
    const { user } = await openMainWindow({ engine: new FakeEngine() });
    for (const name of [/^What Atlas did/, /^Connectors/, /^Settings/])
      expect(within(rail()).queryByRole("button", { name })).toBeNull();
    for (const [item, heading] of [
      [/^What Atlas did/, /^What Atlas did/],
      [/^Connectors/, /^Connectors/],
      [/^Settings/, /^Settings/],
    ] as const) {
      await user.click(accountRow());
      const open = await menu("Account and settings");
      await user.click(within(open).getByRole("menuitem", { name: item }));
      expect(await screen.findByRole("heading", { level: 1, name: heading })).toBeVisible();
    }
  });

  it("a page picked from its menu takes focus as it arrives, as from a rail row", async () => {
    const { user } = await openMainWindow({ engine: new FakeEngine() });
    await user.click(accountRow());
    await user.click(
      within(await menu("Account and settings")).getByRole("menuitem", { name: /^Connectors/ }),
    );

    await screen.findByRole("heading", { level: 1, name: /^Connectors/ });
    const page = document.querySelector("main");
    await waitFor(() => expect(page?.contains(document.activeElement)).toBe(true));
  });

  it("opens upward with the account line first, which opens Settings' Account", async () => {
    const engine = new FakeEngine();
    engine.rep = { ...engine.rep, name: "Dana Reyes" }; // allow-word: rep - the fake engine names it so
    const { user } = await openMainWindow({ engine });
    const row = await within(rail()).findByRole("button", {
      name: "Dana Reyes, account and settings",
    });
    expect(row.firstElementChild).toHaveTextContent("DR");
    expect(row).toHaveAttribute("aria-haspopup", "menu");
    expect(row.querySelector("[data-icon='chevu']")).not.toBeNull();
    await user.click(row);
    const open = await menu("Account and settings");
    expect(open).toHaveAttribute("data-side", "top");
    const [account, ...pages] = within(open).getAllByRole("menuitem");
    if (!account) throw new Error("no account line");
    expect(account).toHaveAccessibleName(/^Account/);
    expect(pages.map((item) => item.textContent)).toEqual([
      "What Atlas did",
      "Connectors",
      "Settings",
    ]);
    await user.click(account);
    const sections = await screen.findByRole("navigation", { name: "Settings" });
    expect(within(sections).getByRole("button", { name: "Account" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("fills the avatar with first and last name initials, falling back to email or Y so it is never empty", async () => {
    const threeWords = new FakeEngine();
    threeWords.rep = { ...threeWords.rep, name: "Vivek V Kashyap" }; // allow-word: rep
    await openMainWindow({ engine: threeWords });
    const named = await within(rail()).findByRole("button", {
      name: "Vivek V Kashyap, account and settings",
    });
    expect(named.firstElementChild).toHaveTextContent("VK");
    cleanup();

    const dottedMail = new FakeEngine();
    dottedMail.rep = {
      ...dottedMail.rep, // allow-word: rep
      name: null,
      mailbox: { provider: "google", address: "vivek.kashyap@gmail.com" },
    };
    await openMainWindow({ engine: dottedMail });
    await waitFor(() => expect(accountRow().firstElementChild).toHaveTextContent("VK"));
    cleanup();

    const singleMail = new FakeEngine();
    singleMail.rep = {
      ...singleMail.rep, // allow-word: rep
      name: null,
      mailbox: { provider: "google", address: "vivekvkashyap10@gmail.com" },
    };
    await openMainWindow({ engine: singleMail });
    await waitFor(() => expect(accountRow().firstElementChild).toHaveTextContent("V"));
    cleanup();

    await openMainWindow({ engine: new FakeEngine() });
    expect(accountRow().firstElementChild).toHaveTextContent("Y");
  });

  it("puts an ink dot on the avatar and says Connectors need a look while a connector is lost", async () => {
    const { user } = await openMainWindow({ engine: lostSlack() });
    const row = await within(rail()).findByRole("button", {
      name: "You, account and settings, connectors need a look",
    });
    expect(row.querySelector("[data-rail-lost-dot]")).not.toBeNull();
    expect(row).toHaveTextContent(/Connectors need a look$/);
    await user.click(row);
    const connectors = within(await menu("Account and settings")).getByRole("menuitem", {
      name: "Connectors, 1 needs you",
    });
    expect(connectors.querySelector("[data-rail-badge]")).toHaveTextContent(/^1$/);
  });

  it("says two lost connectors need you, as the Connectors page's line does", async () => {
    const engine = lostSlack();
    const hubspot = engine.connectApp("hubspot", "dana@northwind.io", "Northwind HubSpot");
    engine.lose(hubspot.id, "HubSpot no longer accepts Atlas's sign-in.");
    const { user } = await openMainWindow({ engine });
    await user.click(
      await within(rail()).findByRole("button", { name: /connectors need a look$/ }),
    );
    expect(
      within(await menu("Account and settings")).getByRole("menuitem", {
        name: "Connectors, 2 need you",
      }),
    ).toBeVisible();
  });

  it("draws no number for a lost custom connection whose card is on Needs you", async () => {
    const engine = new FakeEngine();
    engine.handlers["mcp.list"] = (_, { answer }) =>
      answer({
        connections: [
          {
            id: "conn-crm",
            name: "Company CRM",
            url: "https://tools.example/mcp",
            auth: "oauth",
            state: "needs_reconnect",
            problem: "Sign in again from Connectors.",
            generation: 1,
            revision: 1,
            checked_at: 0,
            tools: [],
          },
        ],
      });
    atlasWork(
      engine,
      "crm-lost",
      {
        title: "Custom MCP stopped letting Atlas in",
        origin: { kind: "connection", id: "conn-crm" },
        stuck_reason: "Custom MCP no longer accepts Atlas's sign-in.",
        stuck_fix: "connect",
        stuck_connector: "custom_mcp",
      },
      { status: "waiting", wait_reason: "connect" },
    );
    const { user } = await openMainWindow({ engine });
    expect(
      await within(rail()).findByRole("button", { name: /^Needs you, 1 stopping Atlas/ }),
    ).toBeVisible();
    await user.click(
      await within(rail()).findByRole("button", { name: /connectors need a look$/ }),
    );
    const connectors = within(await menu("Account and settings")).getByRole("menuitem", {
      name: "Connectors, 1 needs you",
    });
    expect(connectors.querySelector("[data-rail-badge]")).toBeNull();
  });

  it("takes a custom connection lost while the window is open, as the Connectors page does", async () => {
    const engine = new FakeEngine();
    const custom = (id: string, name: string, state: McpConnectionView["state"]) => ({
      id,
      name,
      url: `https://${id}.example/mcp`,
      auth: "oauth" as const,
      state,
      problem: state === "connected" ? null : "Sign in again from Connectors.",
      generation: 1,
      revision: 1,
      checked_at: 0,
      tools: [],
    });
    let erp: McpConnectionView["state"] = "connected";
    engine.handlers["mcp.list"] = (_, { answer }) =>
      answer({
        connections: [custom("tools", "Sales Tools", "connected"), custom("erp", "Acme ERP", erp)],
      });
    const { user } = await openMainWindow({ engine });
    expect(accountRow()).toHaveAccessibleName("You, account and settings");

    erp = "needs_reconnect";
    for (const socket of engine.sockets)
      socket.deliver({
        jsonrpc: "2.0",
        method: "event",
        params: { type: "connections.changed", payload: {} },
      });

    await user.click(
      await within(rail()).findByRole("button", { name: /connectors need a look$/ }),
    );
    const connectors = within(await menu("Account and settings")).getByRole("menuitem", {
      name: "Connectors, 1 needs you",
    });
    expect(connectors.querySelector("[data-rail-badge]")).toHaveTextContent(/^1$/);
    await user.click(connectors);
    expect(await screen.findByText("2 connected, and 1 needs you.")).toBeInTheDocument();
  });

  it("draws no dot while every connector is well", async () => {
    await openMainWindow({ engine: new FakeEngine() });
    expect(accountRow().querySelector("[data-rail-lost-dot]")).toBeNull();
    expect(accountRow()).not.toHaveTextContent("Connectors need a look");
    expect(accountRow()).toHaveAccessibleName("You, account and settings");
  });

  it("opens its menu upward on the Up arrow", async () => {
    const { user } = await openMainWindow({ engine: new FakeEngine() });
    accountRow().focus();
    await user.keyboard("{ArrowUp}");
    const open = await menu("Account and settings");
    expect(open).toHaveAttribute("data-side", "top");
    expect(within(open).getByRole("menuitem", { name: /^Account/ })).toHaveFocus();
    await user.keyboard("{ArrowDown}");
    expect(within(open).getByRole("menuitem", { name: "What Atlas did" })).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("menu", { name: "Account and settings" })).toBeNull();
    expect(accountRow()).toHaveFocus();
  });
});

describe("the folded rail", () => {
  it("reaches the areas by their icons under the Work icon and the foot's pages from the account mark", async () => {
    const { user } = await openMainWindow({ engine: lostSlack() });
    await user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));
    for (const name of [/^What Atlas did/, /^Connectors/, /^Settings$/])
      expect(within(rail()).queryByRole("button", { name })).toBeNull();
    expect(workRow()).toHaveAttribute("title", "Work");
    expect(workRow().textContent).toBe("");
    // Folded, the areas are icons under Work, as they were left, with no chevron.
    expect(within(rail()).queryByRole("button", { name: "Show or hide the areas" })).toBeNull();
    expect(areaRow("Operations")).toHaveAttribute("title", "Operations");
    await user.click(areaRow("Operations"));
    expect(await screen.findByRole("heading", { level: 1, name: "Operations" })).toBeVisible();

    const mark = await within(rail()).findByRole("button", {
      name: "You, account and settings, connectors need a look",
    });
    expect(mark.querySelector("[data-rail-lost-dot]")).not.toBeNull();
    await user.click(mark);
    const account = await menu("Account and settings");
    expect(account).toHaveAttribute("data-side", "right");
    await user.click(within(account).getByRole("menuitem", { name: /^Connectors/ }));
    expect(await screen.findByRole("heading", { level: 1, name: /^Connectors/ })).toBeVisible();
    await user.click(mark);
    await user.click(
      within(await menu("Account and settings")).getByRole("menuitem", { name: "What Atlas did" }),
    );
    expect(await screen.findByRole("heading", { level: 1, name: /^What Atlas did/ })).toBeVisible();
  });
});
