// A connected account's Manage page lists its actions, each with its toggle and level, saved by the
// engine.
import { screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { connector, FakeConnectors } from "./fake-connectors";
import { FakeEngine } from "./fake-engine";
import { action } from "./fake-permission-levels";
import { openMainWindow, railTo, statuses } from "./open-main-window";

const GMAIL = connector({
  id: "conn-gmail",
  connector: "google",
  name: "Google",
  shelf: "mail_and_calendar",
  reads: "Gmail, Calendar, Drive",
  status: "on",
  account: "dana@whitfieldfreight.com",
});

function gmailEngine() {
  const engine = new FakeEngine();
  engine.permissionLevels.accounts.set("conn-gmail", [
    action("email_search", "Search email", { effect: "reads" }),
    action("SendEmail", "Send email", { effect: "sends", makes_drafts: true }),
    action("calendar_change", "Change your calendar"),
  ]);
  return engine;
}

async function openManage(engine: FakeEngine) {
  const page = await openMainWindow({ engine, sources: new FakeConnectors([GMAIL]).sources });
  await railTo(page.user, /^Connectors/);
  await page.user.click(await screen.findByRole("button", { name: "Manage Google" }));
  const drawer = screen.getByRole("dialog", { name: "Google" });
  const list = await within(drawer).findByRole("list", { name: "Actions" });
  return { ...page, drawer, list };
}

const row = (list: HTMLElement, name: string) => within(list).getByRole("listitem", { name });

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 9, 29, 9, 30));
});
afterEach(() => vi.useRealTimers());

describe("A connector's actions", () => {
  it("lists each of Gmail's actions with its toggle and level, all on Auto-review at first", async () => {
    const { list } = await openManage(gmailEngine());

    for (const name of ["Search email", "Send email", "Change your calendar"]) {
      expect(within(row(list, name)).getByRole("switch", { name })).toBeChecked();
    }
    for (const name of ["Send email", "Change your calendar"]) {
      expect(within(row(list, name)).getByRole("combobox", { name: `${name}: level` })).toHaveValue(
        "auto_review",
      );
    }
    expect(within(row(list, "Search email")).queryByRole("combobox")).toBeNull();
    expect(within(row(list, "Search email")).getByText("Only reads")).toBeInTheDocument();
    expect(
      within(row(list, "Send email")).getByRole("checkbox", { name: /Drafts off/ }),
    ).not.toBeChecked();
    expect(within(row(list, "Change your calendar")).queryByRole("checkbox")).toBeNull();
  });

  it("says Auto Review still checks an Always allow send in a routine, a Wake-up or a chat that read outside content", async () => {
    const { drawer, list } = await openManage(gmailEngine());

    expect(
      within(row(list, "Send email")).getByRole("checkbox", {
        name: "Drafts off: send without showing you a draft first. Auto Review still checks each send; on Always allow, only one in a routine, a Wake-up or a chat where Atlas has read what others wrote.",
      }),
    ).toBeInTheDocument();
    expect(drawer).toHaveTextContent(
      "Switch off what Atlas shouldn't do here. Auto-review lets a check look at each change first. Always allow skips it, except a send in a routine, a Wake-up or a chat where Atlas has read what others wrote, such as an email, a web page or a Slack message. Needs approval always brings it to you on a card. Payments, deletes, access changes and sends to many people always come to you.",
    );
  });

  it("says Save drafts keeps private drafts, never that it only reads", async () => {
    const engine = gmailEngine();
    engine.permissionLevels.accounts.set("conn-gmail", [
      action("SaveEmailDraft", "Save drafts", { effect: "drafts" }),
    ]);
    const { list } = await openManage(engine);

    expect(within(row(list, "Save drafts")).queryByRole("combobox")).toBeNull();
    expect(within(row(list, "Save drafts")).getByText("Only private drafts")).toBeInTheDocument();
    expect(within(row(list, "Save drafts")).queryByText("Only reads")).toBeNull();
  });

  it("offers a purchase and a money app's changes only On and Off, saying they always ask", async () => {
    const engine = gmailEngine();
    engine.permissionLevels.accounts.set("conn-gmail", [
      action("ProposeFinanceChange", "Make changes", { always_asks: true }),
      action("RequestCardPurchase", "Buy and pay", { effect: "spends", always_asks: true }),
    ]);
    const { user, list } = await openManage(engine);

    for (const name of ["Make changes", "Buy and pay"]) {
      expect(within(row(list, name)).queryByRole("combobox")).toBeNull();
      expect(within(row(list, name)).getByText("Always asks you")).toBeInTheDocument();
      expect(within(row(list, name)).getByRole("switch", { name })).toBeChecked();
    }
    await user.click(within(row(list, "Buy and pay")).getByRole("switch", { name: "Buy and pay" }));

    expect(within(row(list, "Buy and pay")).getByRole("switch")).not.toBeChecked();
  });

  it("saves a level, a switch off and Drafts off as the engine keeps them", async () => {
    const engine = gmailEngine();
    const { user, list } = await openManage(engine);

    await user.selectOptions(
      within(row(list, "Change your calendar")).getByRole("combobox"),
      "needs_approval",
    );
    await user.click(within(row(list, "Send email")).getByRole("checkbox", { name: /Drafts off/ }));
    await user.click(
      within(row(list, "Search email")).getByRole("switch", { name: "Search email" }),
    );

    const kept = engine.permissionLevels.accounts.get("conn-gmail") ?? [];
    expect(kept.map((a) => [a.id, a.enabled, a.level, a.drafts_off])).toEqual([
      ["email_search", false, "auto_review", false],
      ["SendEmail", true, "auto_review", true],
      ["calendar_change", true, "needs_approval", false],
    ]);
    expect(within(row(list, "Search email")).getByRole("switch")).not.toBeChecked();
    expect(within(row(list, "Change your calendar")).getByRole("combobox")).toHaveValue(
      "needs_approval",
    );
  });

  it("says when a change wasn't saved and keeps the row as it was", async () => {
    const engine = gmailEngine();
    engine.handlers["permission_levels.set"] = (_, { refuse }) =>
      refuse({ code: -32602, message: "No." });
    const { user, list } = await openManage(engine);

    await user.click(within(row(list, "Send email")).getByRole("switch", { name: "Send email" }));

    expect(statuses()).toContain("Atlas could not save that. Nothing changed.");
    expect(within(row(list, "Send email")).getByRole("switch")).toBeChecked();
  });

  it("lists a custom MCP server's tools as rows and switches one on at the revision shown", async () => {
    const engine = new FakeEngine();
    const saved = {
      id: "conn-1",
      name: "Company CRM",
      url: "https://tools.example/mcp",
      auth: "anonymous" as const,
      state: "connected",
      problem: null,
      generation: 1,
      revision: 4,
      checked_at: 0,
      tools: [
        {
          name: "find_contact",
          description: "Find contacts",
          input_schema: {},
          digest: "a",
          enabled: true,
        },
        {
          name: "close_deal",
          description: "Close a deal",
          input_schema: {},
          digest: "b",
          enabled: false,
        },
      ],
    };
    engine.handlers["mcp.list"] = (_, { answer }) => answer({ connections: [saved] });
    engine.permissionLevels.revisions.set("conn-1", 4);
    engine.permissionLevels.accounts.set("conn-1", [
      action("find_contact", "Find contact", { about: "Find contacts" }),
      action("close_deal", "Close deal", { about: "Close a deal", enabled: false }),
    ]);
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Connectors/);
    await user.click(await screen.findByRole("button", { name: "Manage Company CRM" }));
    const drawer = screen.getByRole("dialog", { name: "Company CRM" });
    const list = await within(drawer).findByRole("list", { name: "Actions" });

    expect(within(drawer).queryByRole("checkbox")).toBeNull();
    await user.click(within(row(list, "Close deal")).getByRole("switch", { name: "Close deal" }));

    expect(engine.permissionLevels.accounts.get("conn-1")?.map((a) => a.enabled)).toEqual([
      true,
      true,
    ]);
  });

  it("syncs across sibling accounts by default and lets the user override a single account", async () => {
    const gmailTwo = connector({
      id: "conn-gmail-2",
      connector: "google",
      name: "Google",
      shelf: "mail_and_calendar",
      reads: "Gmail, Calendar, Drive",
      status: "on",
      account: "personal@whitfieldfreight.com",
    });
    const engine = gmailEngine();
    engine.permissionLevels.accounts.set("conn-gmail-2", [
      action("email_search", "Search email", { effect: "reads" }),
      action("SendEmail", "Send email", { effect: "sends", makes_drafts: true }),
      action("calendar_change", "Change your calendar"),
    ]);
    engine.permissionLevels.siblings.set("conn-gmail", ["conn-gmail-2"]);
    engine.permissionLevels.siblings.set("conn-gmail-2", ["conn-gmail"]);

    const { user } = await openMainWindow({
      engine,
      sources: new FakeConnectors([GMAIL, gmailTwo]).sources,
    });
    await railTo(user, /^Connectors/);

    await user.click(
      await screen.findByRole("button", { name: /Manage Google.*personal@whitfieldfreight\.com/i }),
    );
    const secondDrawerInitial = screen.getByRole("dialog", { name: "Google" });
    const secondListInitial = await within(secondDrawerInitial).findByRole("list", {
      name: "Actions",
    });
    expect(
      within(row(secondListInitial, "Change your calendar")).getByRole("combobox"),
    ).toHaveValue("auto_review");
    await user.keyboard("{Escape}");

    await user.click(
      await screen.findByRole("button", { name: /Manage Google.*dana@whitfieldfreight\.com/i }),
    );
    const firstDrawer = screen.getByRole("dialog", { name: "Google" });
    const firstList = await within(firstDrawer).findByRole("list", { name: "Actions" });

    const syncBox = within(firstDrawer).getByRole("checkbox", {
      name: "Apply changes to all 2 accounts of this app",
    });
    expect(syncBox).toBeChecked();

    await user.selectOptions(
      within(row(firstList, "Change your calendar")).getByRole("combobox"),
      "needs_approval",
    );
    expect(
      engine.permissionLevels.accounts.get("conn-gmail-2")?.find((a) => a.id === "calendar_change")
        ?.level,
    ).toBe("needs_approval");

    await user.keyboard("{Escape}");
    await user.click(
      await screen.findByRole("button", { name: /Manage Google.*personal@whitfieldfreight\.com/i }),
    );
    const secondDrawerAfter = screen.getByRole("dialog", { name: "Google" });
    const secondListAfter = await within(secondDrawerAfter).findByRole("list", {
      name: "Actions",
    });
    expect(within(row(secondListAfter, "Change your calendar")).getByRole("combobox")).toHaveValue(
      "needs_approval",
    );
    await user.keyboard("{Escape}");

    await user.click(
      await screen.findByRole("button", { name: /Manage Google.*dana@whitfieldfreight\.com/i }),
    );
    const firstDrawerAgain = screen.getByRole("dialog", { name: "Google" });
    const firstListAgain = await within(firstDrawerAgain).findByRole("list", { name: "Actions" });
    const syncBoxAgain = within(firstDrawerAgain).getByRole("checkbox", {
      name: "Apply changes to all 2 accounts of this app",
    });
    await user.click(syncBoxAgain);
    expect(syncBoxAgain).not.toBeChecked();

    await user.selectOptions(
      within(row(firstListAgain, "Change your calendar")).getByRole("combobox"),
      "always_allow",
    );
    expect(
      engine.permissionLevels.accounts.get("conn-gmail")?.find((a) => a.id === "calendar_change")
        ?.level,
    ).toBe("always_allow");
    expect(
      engine.permissionLevels.accounts.get("conn-gmail-2")?.find((a) => a.id === "calendar_change")
        ?.level,
    ).toBe("needs_approval");
  });
});
