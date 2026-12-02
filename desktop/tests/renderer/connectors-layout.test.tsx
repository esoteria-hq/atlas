// Connectors as ESO-429 lays it out: what is connected first, as cards with Manage in sight; a
// banner for each app that stopped working, with its Reconnect; Add an app with its section keys
// always in sight, All grouped by section, one section alone, a search across every section; each
// tile's Connect in sight with no hover, the whole tile connecting; a letter where there is no
// logo; and Manage's panel in its groups, with Disconnect behind its confirm and a level saved.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { McpConnectionView } from "../../src/contract/generated";
import { connector, FakeConnectors } from "./fake-connectors";
import { FakeEngine } from "./fake-engine";
import { action } from "./fake-permission-levels";
import {
  openAccountMenu,
  openMainWindow,
  pickKind,
  railTo,
  shownKind,
  statuses,
} from "./open-main-window";

const GOOGLE = connector({
  id: "conn-google",
  connector: "google",
  name: "Google",
  shelf: "mail_and_calendar",
  what: "Inbox triage, drafts, calendar prep.",
  reads: "Gmail, Calendar, Drive",
  status: "on",
  spine: true,
  account: "dana@whitfieldfreight.com",
});
const SLACK = connector({
  id: "slack",
  name: "Slack",
  shelf: "chat",
  reads: "the channels you pick",
  status: "need",
  note: "stopped accepting Atlas's sign-in on Oct 7",
});
const HUBSPOT = connector({
  id: "hubspot",
  name: "HubSpot",
  shelf: "crm",
  what: "Deals, contacts and notes",
  connect: { kind: "key", fields: [{ id: "token", label: "Private app token", secret: true }] },
});
const ATTIO = connector({ id: "attio", name: "Attio", shelf: "crm", what: "Records and lists" });
const NOTION = connector({ id: "notion", name: "Notion", shelf: "docs", what: "Pages you share" });
const ACME = connector({ id: "acmetool", name: "Acmetool", shelf: "docs", what: "No logo here" });

/** A custom MCP connection, connected unless `state` says otherwise. */
const custom = (name: string, state = "connected", problem: string | null = null) =>
  ({
    id: `conn-${name.toLowerCase().replace(/\W/g, "")}`,
    name,
    url: "https://tools.example/mcp",
    auth: "anonymous",
    state,
    problem,
    generation: 1,
    revision: 1,
    checked_at: 0,
    tools: [{ name: "find", description: "Find", input_schema: {}, digest: "a", enabled: true }],
  }) satisfies McpConnectionView;

/** An engine whose custom MCP connections are `connections`. */
function withCustom(...connections: McpConnectionView[]) {
  const engine = new FakeEngine();
  engine.handlers["mcp.list"] = (_, { answer }) => answer({ connections });
  return engine;
}

async function openConnectors(
  fake = new FakeConnectors([GOOGLE, SLACK, HUBSPOT, ATTIO, NOTION, ACME]),
  engine = new FakeEngine(),
) {
  const page = await openMainWindow({ engine, sources: fake.sources });
  await railTo(page.user, /^Connectors/);
  await screen.findByRole("heading", { level: 1, name: "Connectors" });
  return { ...page, fake };
}

const connected = () => screen.getByRole("region", { name: "Connected" });
const adding = () => screen.getByRole("region", { name: "Add an app" });
const tile = (name: string) => within(adding()).getByRole("article", { name });
const headings = () =>
  within(adding())
    .queryAllByRole("heading", { level: 3 })
    .map((h) => h.textContent);

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 9, 9, 9, 30));
});
afterEach(() => vi.useRealTimers());

describe("Connectors: what is connected first", () => {
  it("shows Connected before Add an app, each connected app a card with Manage in sight", async () => {
    await openConnectors();
    const region = await screen.findByRole("region", { name: "Connected" });
    expect(
      region.compareDocumentPosition(adding()) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(within(region).getByRole("heading", { name: "Connected 2" })).toBeInTheDocument();
    expect(
      within(region)
        .getAllByRole("article")
        .map((a) => a.getAttribute("aria-label")),
    ).toEqual(["Slack, needs you", "Google"]);
    const google = within(region).getByRole("article", { name: "Google" });
    expect(within(google).getByText("Reading")).toBeInTheDocument();
    expect(within(google).getByRole("button", { name: "Manage Google" })).toBeVisible();
    const slack = within(region).getByRole("article", { name: "Slack, needs you" });
    expect(within(slack).getByText("Needs reconnecting")).toBeInTheDocument();
    // No tab switches between what is connected and what to add.
    expect(screen.queryByRole("tab", { name: /^Add more/ })).toBeNull();
    expect(screen.getByText("2 connected, and 1 needs you.")).toBeInTheDocument();
  });

  it("counts a lost app among the connected ones, on the line as under Connected", async () => {
    await openConnectors(new FakeConnectors([GOOGLE, SLACK, { ...NOTION, status: "on" }, ACME]));
    const heading = within(await screen.findByRole("region", { name: "Connected" })).getByRole(
      "heading",
      { name: /^Connected \d+$/ },
    );
    const line = screen.getByText(/ connected, and 1 needs you\.$/);
    expect(line.textContent).toBe("3 connected, and 1 needs you.");
    expect(heading.textContent).toBe("Connected 3");
  });

  it("gives both counts when nothing needs the user, with a custom connection among them", async () => {
    await openConnectors(
      new FakeConnectors([GOOGLE, { ...NOTION, status: "on" }, ACME]),
      withCustom(custom("Company CRM")),
    );
    expect(await screen.findByText("3 connected. Nothing needs you.")).toBeInTheDocument();
    expect(within(connected()).getByRole("heading", { name: "Connected 3" })).toBeInTheDocument();
  });

  it("counts a lost custom connection as needing the user, with its banner and card", async () => {
    const { user } = await openConnectors(
      new FakeConnectors([GOOGLE, HUBSPOT]),
      withCustom(custom("Company CRM", "needs_reconnect", "The server refused Atlas's sign-in.")),
    );
    expect(await screen.findByText("2 connected, and 1 needs you.")).toBeInTheDocument();
    const banner = screen.getByRole("region", { name: "Company CRM stopped working" });
    expect(banner).toHaveTextContent(
      "Company CRM stopped working. Atlas can't use its tools until you reconnect it.",
    );
    const card = within(connected()).getByRole("article", { name: "Company CRM, needs you" });
    expect(within(card).getByText(/^Needs reconnecting/)).toBeInTheDocument();
    await user.click(within(banner).getByRole("button", { name: "Reconnect Company CRM" }));
    expect(await screen.findByRole("dialog", { name: "Reconnect custom MCP" })).toBeInTheDocument();
  });

  it("the rail's account menu counts a lost custom connection as the page does", async () => {
    const { user } = await openConnectors(
      new FakeConnectors([GOOGLE, HUBSPOT]),
      withCustom(custom("Company CRM", "needs_reconnect", "The server refused Atlas's sign-in.")),
    );
    expect(await screen.findByText("2 connected, and 1 needs you.")).toBeInTheDocument();
    const rail = screen.getByRole("navigation", { name: "Atlas" });
    expect(
      await within(rail).findByRole("button", {
        name: /account and settings, connectors need a look$/,
      }),
    ).toHaveTextContent("Connectors need a look");
    const menu = await openAccountMenu(user);
    expect(
      within(menu).getByRole("menuitem", { name: "Connectors, 1 needs you" }),
    ).toHaveTextContent(/1$/);
  });

  it("walks every connected card with the arrows, a custom connection's included", async () => {
    const { user } = await openConnectors(
      new FakeConnectors([GOOGLE, HUBSPOT]),
      withCustom(custom("Company CRM")),
    );
    const crm = await within(await screen.findByRole("region", { name: "Connected" })).findByRole(
      "article",
      { name: "Company CRM" },
    );
    const google = within(connected()).getByRole("article", { name: "Google" });
    act(() => google.focus());
    await user.keyboard("{ArrowRight}");
    expect(crm).toHaveFocus();
    await user.keyboard("{ArrowLeft}");
    expect(google).toHaveFocus();
  });

  it("says custom connections couldn't be read even when nothing else is connected", async () => {
    const engine = new FakeEngine();
    engine.handlers["mcp.list"] = (_, { refuse }) =>
      refuse({ code: -32603, message: "Atlas couldn't read them." });
    await openConnectors(new FakeConnectors([HUBSPOT, NOTION]), engine);
    expect(await screen.findByText("Custom connections could not be read.")).toBeVisible();
  });

  it("puts a banner for a lost app above everything, whose Reconnect signs in again", async () => {
    const { user, fake } = await openConnectors();
    const banner = await screen.findByRole("region", { name: "Slack stopped working" });
    expect(banner).toHaveTextContent(
      "Slack stopped working. Atlas can't read the channels you pick until you reconnect it.",
    );
    expect(
      banner.compareDocumentPosition(connected()) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    const reconnect = within(banner).getByRole("button", { name: "Reconnect Slack" });
    // The page's one black key.
    expect(document.querySelectorAll('main [data-variant="primary"]')).toHaveLength(1);
    expect(reconnect).toHaveAttribute("data-variant", "primary");
    await user.click(reconnect);
    const drawer = screen.getByRole("dialog", { name: "Reconnect Slack" });
    await user.click(within(drawer).getByRole("button", { name: "Connect Slack" }));
    fake.land();
    await waitFor(() => expect(statuses()).toContain("Connected."));
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "Slack stopped working" })).toBeNull(),
    );
  });
});

describe("Connectors: adding an app", () => {
  it("keeps the section keys in sight, groups All by section, and shows one section alone", async () => {
    const { user } = await openConnectors();
    const keys = await screen.findByRole("tablist", { name: "Sections" });
    expect(
      within(keys)
        .getAllByRole("tab")
        .map((t) => t.textContent),
    ).toEqual(["All", "Sales 2", "Productivity 2"]);
    expect(await shownKind()).toBe("All");
    expect(headings()).toEqual(["Sales", "Productivity"]);
    expect(tile("HubSpot")).toBeInTheDocument();
    expect(tile("Notion")).toBeInTheDocument();

    await pickKind(user, "Productivity 2");
    expect(await shownKind()).toBe("Productivity 2");
    // The section picked keeps its heading.
    expect(headings()).toEqual(["Productivity"]);
    expect(within(adding()).queryByRole("article", { name: "HubSpot" })).toBeNull();
    expect(tile("Notion")).toBeInTheDocument();
    expect(tile("Acmetool")).toBeInTheDocument();
  });

  it("moves along the section keys with the arrows, Home and End", async () => {
    const { user } = await openConnectors();
    const keys = await screen.findByRole("tablist", { name: "Sections" });
    act(() => within(keys).getByRole("tab", { name: "All" }).focus());
    await user.keyboard("{End}");
    expect(await shownKind()).toBe("Productivity 2");
    await waitFor(() => expect(within(keys).getByRole("tab", { selected: true })).toHaveFocus());
    await user.keyboard("{Home}");
    expect(await shownKind()).toBe("All");
    await user.keyboard("{ArrowRight}");
    expect(await shownKind()).toBe("Sales 2");
  });

  it("a search finds apps across every section, and marks All while it does", async () => {
    const { user } = await openConnectors();
    await pickKind(user, "Productivity 2");
    const find = screen.getByRole("searchbox", { name: "Search connectors" });
    expect(find).toHaveAttribute("placeholder", "Find an app");
    await user.type(find, "o");
    // HubSpot and Notion both hold an "o", on two sections, and every section shows: All is the
    // key marked, not Productivity.
    expect(headings()).toEqual(["Sales", "Productivity"]);
    expect(await shownKind()).toBe("All");
    expect(tile("HubSpot")).toBeInTheDocument();
    expect(tile("Notion")).toBeInTheDocument();
    await user.clear(find);
    await user.type(find, "hub");
    expect(screen.getByText("1 app to add matches “hub”, across every section.")).toBeVisible();
    expect(
      within(adding())
        .getAllByRole("article")
        .map((a) => a.getAttribute("aria-label")),
    ).toEqual(["HubSpot"]);
    // A section picked during a search shows that section, the search cleared.
    await pickKind(user, "Sales 2");
    expect(find).toHaveValue("");
    expect(await shownKind()).toBe("Sales 2");
    expect(headings()).toEqual(["Sales"]);
  });

  it("a search for an app already connected points to its card in Connected", async () => {
    const { user } = await openConnectors(
      new FakeConnectors([GOOGLE, HUBSPOT]),
      withCustom(custom("Company CRM")),
    );
    const find = await screen.findByRole("searchbox", { name: "Search connectors" });
    await user.type(find, "goog");
    expect(within(adding()).queryByText(/^No app called/)).toBeNull();
    expect(within(adding()).getByText("Google is already connected.")).toBeVisible();
    await user.click(within(adding()).getByRole("button", { name: "Show Google in Connected" }));
    expect(within(connected()).getByRole("article", { name: "Google" })).toHaveFocus();

    await user.clear(find);
    await user.type(find, "company");
    await user.click(
      within(adding()).getByRole("button", { name: "Show Company CRM in Connected" }),
    );
    expect(within(connected()).getByRole("article", { name: "Company CRM" })).toHaveFocus();
  });

  it("each tile shows its line and Connect with no hover, and the whole tile connects", async () => {
    const { user } = await openConnectors();
    const hubspot = await screen.findByRole("article", { name: "HubSpot" });
    expect(within(hubspot).getByText("Deals, contacts and notes")).toBeVisible();
    const connect = within(hubspot).getByRole("button", { name: "Connect HubSpot" });
    expect(connect).toHaveTextContent("Connect");
    expect(connect).toBeVisible();
    await user.click(within(hubspot).getByText("Deals, contacts and notes"));
    expect(screen.getByRole("dialog", { name: "Connect HubSpot" })).toBeInTheDocument();
  });

  it("a tile says its whole line in sight, and again under the pointer", async () => {
    const what = "Email for your selected agents' inboxes, threads and replies";
    const long = connector({ id: "agentmail", name: "AgentMail", shelf: "chat", what });
    await openConnectors(new FakeConnectors([GOOGLE, long]));
    // Two lines at most is the layout's, proven in the real app at three, two and one columns.
    const agentmail = await screen.findByRole("article", { name: "AgentMail" });
    expect(agentmail).toHaveAccessibleDescription(what);
    expect(within(agentmail).getByText(what)).toBeVisible();
    expect(within(agentmail).getByTitle(what)).toBeInTheDocument();
  });

  it("an app Atlas can't connect here says why, with no key", async () => {
    const off = connector({
      id: "microsoft",
      name: "Microsoft 365",
      shelf: "mail_and_calendar",
      status: "unavailable",
      note: "Not switched on for this Atlas yet.",
    });
    const { user } = await openConnectors(new FakeConnectors([GOOGLE, off]));
    // A switched-off app shows only to a search (ESO-530).
    await user.type(await screen.findByRole("searchbox", { name: "Search connectors" }), "micro");
    const ms = await screen.findByRole("article", { name: "Microsoft 365" });
    expect(within(ms).getByText("Not switched on for this Atlas yet.")).toBeVisible();
    expect(within(ms).queryByRole("button")).toBeNull();
  });

  it("an app with no logo wears its first letter in the grey square; one with a logo keeps it", async () => {
    await openConnectors();
    const acme = await screen.findByRole("article", { name: "Acmetool" });
    const letter = acme.querySelector("[data-letter-mark]");
    expect(letter).toHaveTextContent(/^A$/);
    expect(acme.querySelector('[data-icon="plug"]')).toBeNull();
    expect(tile("HubSpot").querySelector("[data-letter-mark]")).toBeNull();
    expect(tile("HubSpot").querySelector("svg path")).not.toBeNull();
  });
});

describe("Connectors: Manage's panel", () => {
  function gmailEngine() {
    const engine = new FakeEngine();
    engine.permissionLevels.accounts.set("conn-google", [
      action("email_search", "Search email", { effect: "reads" }),
      action("calendar_change", "Change your calendar"),
    ]);
    return engine;
  }

  it("holds what Atlas can do and the account in their groups, with the way out at its foot", async () => {
    const { user } = await openConnectors(undefined, gmailEngine());
    await user.click(await screen.findByRole("button", { name: "Manage Google" }));
    const drawer = screen.getByRole("dialog", { name: "Google" });
    expect(within(drawer).getByText("Reading dana@whitfieldfreight.com")).toBeInTheDocument();
    const can = await within(drawer).findByRole("region", { name: "What Atlas can do" });
    expect(within(can).getByText("Only reads")).toBeInTheDocument();
    const account = within(drawer).getByRole("region", { name: "Account" });
    expect(within(account).getByText("dana@whitfieldfreight.com")).toBeInTheDocument();
    expect(within(drawer).getByRole("button", { name: "Switch account" })).toBeInTheDocument();
    expect(within(drawer).getByRole("button", { name: /Add another account/ })).toBeInTheDocument();
    expect(within(drawer).getByRole("button", { name: /Open the Calendar/ })).toBeInTheDocument();

    await user.selectOptions(
      within(can).getByRole("combobox", { name: "Change your calendar: level" }),
      "needs_approval",
    );
    await waitFor(() =>
      expect(
        within(can).getByRole("combobox", { name: "Change your calendar: level" }),
      ).toHaveValue("needs_approval"),
    );

    await user.click(within(drawer).getByRole("button", { name: "Disconnect" }));
    const confirm = screen.getByRole("dialog", { name: "Disconnect Google?" });
    expect(within(confirm).getByText(/It's your only email/)).toBeInTheDocument();
    await user.click(within(confirm).getByRole("button", { name: "Keep it connected" }));
    expect(screen.getByRole("dialog", { name: "Google" })).toBeInTheDocument();
  });
});
