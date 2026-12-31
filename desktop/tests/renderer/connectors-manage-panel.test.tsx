// A custom connector's and a Mac app's card open the same Manage panel a built-in app's does.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { McpConnectionView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { FakeComputer } from "./fake-grants";
import { action } from "./fake-permission-levels";
import { openMainWindow, railTo } from "./open-main-window";

const TOOL = {
  name: "find_contact",
  description: "Find contacts",
  input_schema: {},
  digest: "one",
  enabled: true,
};

const CRM: McpConnectionView = {
  id: "conn-1",
  name: "Company CRM",
  url: "https://tools.example/mcp",
  auth: "oauth",
  state: "connected",
  problem: null,
  generation: 1,
  revision: 1,
  checked_at: 0,
  tools: [TOOL],
};

function customEngine(connection: McpConnectionView = CRM) {
  const engine = new FakeEngine();
  let saved: McpConnectionView | null = connection;
  const calls: string[] = [];
  engine.handlers["mcp.list"] = (_, { answer }) => answer({ connections: saved ? [saved] : [] });
  engine.handlers["mcp.update"] = ({ name }, { answer }) => {
    calls.push(`update ${name}`);
    saved = { ...connection, name: name ?? connection.name };
    answer({ connection: saved });
  };
  engine.handlers["mcp.refresh"] = ({ connection_id }, { answer }) => {
    calls.push(`refresh ${connection_id}`);
    answer({ connection: { ...connection, revision: connection.revision + 1 } });
  };
  engine.handlers["mcp.remove"] = ({ connection_id }, { answer }) => {
    calls.push(`remove ${connection_id}`);
    saved = null;
    answer({});
  };
  engine.permissionLevels.accounts.set(connection.id, [
    action("find_contact", "Find contact", { about: "Find contacts" }),
  ]);
  return { engine, calls };
}

async function openCustom(connection: McpConnectionView = CRM) {
  const { engine, calls } = customEngine(connection);
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Connectors/);
  const connected = await screen.findByRole("region", { name: /^(Connected|Needs you)$/ });
  const card = within(connected).getByRole("article", { name: /^Company CRM/ });
  await page.user.click(within(card).getByRole("button", { name: "Manage Company CRM" }));
  return {
    ...page,
    engine,
    calls,
    panel: () => screen.getByRole("dialog", { name: "Company CRM" }),
  };
}

const group = (panel: HTMLElement, name: string) => within(panel).getByRole("region", { name });

describe("a custom connector's Manage panel", () => {
  it("is the built-in panel: its head, What Atlas can do, Account, and a foot with a red Disconnect", async () => {
    const { panel } = await openCustom();
    const it = panel();
    expect(within(it).getByText("Connected · 1 tool on")).toBeInTheDocument();
    expect(
      within(group(it, "What Atlas can do")).getByRole("list", { name: "Actions" }),
    ).toBeInTheDocument();
    const account = group(it, "Account");
    expect(account).toHaveTextContent("https://tools.example/mcp");
    expect(account).toHaveTextContent("OAuth sign-in");
    expect(account).toHaveTextContent("Off");
    expect(within(it).getByRole("button", { name: "Reconnect" })).toBeEnabled();
    expect(within(it).getByRole("button", { name: "Add account" })).toBeEnabled();
    expect(within(it).getByRole("button", { name: "Disconnect" })).toHaveAttribute(
      "data-variant",
      "sever",
    );
  });

  it("a lost one says it needs reconnecting, and why, in the panel", async () => {
    const { panel } = await openCustom({
      ...CRM,
      state: "needs_reconnect",
      problem: "Sign in again from Connectors.",
    });
    expect(within(panel()).getByText("Needs reconnecting · 1 tool on")).toBeInTheDocument();
    expect(within(panel()).getByRole("alert")).toHaveTextContent("Sign in again from Connectors.");
  });

  it("Disconnect asks first, Keep it connected returns, and Disconnect removes it", async () => {
    const { user, panel, calls } = await openCustom();
    await user.click(within(panel()).getByRole("button", { name: "Disconnect" }));
    let confirm = screen.getByRole("dialog", { name: "Disconnect Company CRM?" });
    expect(confirm).toHaveTextContent("Atlas stops using Company CRM's tools");
    await user.click(within(confirm).getByRole("button", { name: "Keep it connected" }));
    expect(calls).toEqual([]);

    await user.click(within(panel()).getByRole("button", { name: "Disconnect" }));
    confirm = screen.getByRole("dialog", { name: "Disconnect Company CRM?" });
    await user.click(within(confirm).getByRole("button", { name: "Disconnect" }));
    await waitFor(() => expect(calls).toEqual(["remove conn-1"]));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("Reconnect and Add another account open their setup", async () => {
    const { user, panel } = await openCustom();
    await user.click(within(panel()).getByRole("button", { name: "Reconnect" }));
    expect(
      await screen.findByRole("dialog", { name: "Reconnect custom connector" }),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Close" }));
    await user.click(await screen.findByRole("button", { name: "Manage Company CRM" }));
    await user.click(within(panel()).getByRole("button", { name: "Add account" }));
    expect(await screen.findByRole("dialog", { name: "Add another account" })).toBeInTheDocument();
  });

  it("renames it, refreshes its tools and switches its views from the panel", async () => {
    const { user, panel, calls } = await openCustom();
    await user.click(
      within(group(panel(), "What Atlas can do")).getByRole("button", { name: "Refresh tools" }),
    );
    await waitFor(() => expect(calls).toEqual(["refresh conn-1"]));
    const views = within(panel()).getByRole("switch", { name: "Show its views in Atlas" });
    expect(views).toHaveAttribute("aria-checked", "true");
    await user.click(views);
    expect(views).toHaveAttribute("aria-checked", "false");
    await user.click(views);

    const name = within(group(panel(), "Account")).getByLabelText("Connection name");
    await user.clear(name);
    await user.type(name, "Sandbox CRM");
    await user.click(within(panel()).getByRole("button", { name: "Save name" }));
    await waitFor(() => expect(calls).toEqual(["refresh conn-1", "update Sandbox CRM"]));
  });

  it("stays open on Save name, under the new name, and a name ending in s reads right", async () => {
    const { user, panel, calls } = await openCustom();
    const name = within(group(panel(), "Account")).getByLabelText("Connection name");
    await user.clear(name);
    await user.type(name, "Sales Tools");
    await user.click(within(panel()).getByRole("button", { name: "Save name" }));
    await waitFor(() => expect(calls).toEqual(["update Sales Tools"]));

    const renamed = await screen.findByRole("dialog", { name: "Sales Tools" });
    expect(within(renamed).getByLabelText("Connection name")).toHaveValue("Sales Tools");
    expect(within(renamed).queryByRole("button", { name: "Save name" })).toBeNull();

    await user.click(within(renamed).getByRole("button", { name: "Disconnect" }));
    const confirm = screen.getByRole("dialog", { name: "Disconnect Sales Tools?" });
    expect(confirm).toHaveTextContent("Atlas stops using Sales Tools' tools.");
  });

  it("keeps Refresh tools on screen when its tools can't be read, and refreshing reads them again", async () => {
    const { engine, calls } = customEngine();
    const reads = engine.handlers["permission_levels.read"];
    let failing = true;
    engine.handlers["permission_levels.read"] = (params, exchange) =>
      failing ? exchange.refuse({ code: -32603, message: "No tools" }) : reads(params, exchange);
    const page = await openMainWindow({ engine });
    await railTo(page.user, /^Connectors/);
    await page.user.click(await screen.findByRole("button", { name: "Manage Company CRM" }));
    const panel = screen.getByRole("dialog", { name: "Company CRM" });

    const tools = await within(panel).findByRole("region", { name: "What Atlas can do" });
    expect(await within(tools).findByText("Atlas couldn't read its tools.")).toBeInTheDocument();
    failing = false;
    await page.user.click(within(tools).getByRole("button", { name: "Refresh tools" }));
    await waitFor(() => expect(calls).toEqual(["refresh conn-1"]));
    expect(await within(tools).findByRole("list", { name: "Actions" })).toBeInTheDocument();
  });

  it("Keep it connected waits while Disconnect is removing it", async () => {
    const { engine, calls } = customEngine();
    let answerRemove = () => {};
    engine.handlers["mcp.remove"] = ({ connection_id }, { answer }) => {
      calls.push(`remove ${connection_id}`);
      answerRemove = () => answer({});
    };
    const page = await openMainWindow({ engine });
    await railTo(page.user, /^Connectors/);
    await page.user.click(await screen.findByRole("button", { name: "Manage Company CRM" }));
    await page.user.click(
      within(screen.getByRole("dialog", { name: "Company CRM" })).getByRole("button", {
        name: "Disconnect",
      }),
    );
    const confirm = screen.getByRole("dialog", { name: "Disconnect Company CRM?" });
    await page.user.click(within(confirm).getByRole("button", { name: "Disconnect" }));
    await waitFor(() => expect(calls).toEqual(["remove conn-1"]));

    expect(within(confirm).getByRole("button", { name: "Keep it connected" })).toBeDisabled();
    expect(within(confirm).getByRole("button", { name: "Disconnect" })).toBeDisabled();
    answerRemove();
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });
});

function aMac(
  connector: "apple_notes" | "imessage" | "mac_commands" | "mac_apps",
  refused = false,
) {
  const computer = new FakeComputer();
  computer.macApps = [{ connector, on: true, needsPermission: refused }];
  if (refused) computer.macRefuses.add(connector);
  computer.allowAll();
  return computer;
}

async function openMac(computer: FakeComputer, name: string, platform = "darwin") {
  const page = await openMainWindow({ computer, platform, engine: new FakeEngine() });
  await railTo(page.user, /^Connectors/);
  const connected = await screen.findByRole("region", { name: /^(Connected|Needs you)$/ });
  const card = within(connected).getByRole("article", { name: new RegExp(`^${name}`) });
  await page.user.click(within(card).getByRole("button", { name: `Manage ${name}` }));
  return { ...page, panel: () => screen.getByRole("dialog", { name }) };
}

describe("a Mac app's Manage panel", () => {
  it("is the built-in panel: its head, What Atlas reads, and Turn off as an ordinary key", async () => {
    const computer = aMac("apple_notes");
    const { user, panel } = await openMac(computer, "Apple Notes");
    const it = panel();
    expect(within(it).getByText("Connected")).toBeInTheDocument();
    const here = group(it, "What Atlas reads");
    expect(here).toHaveTextContent("StatusWorking");
    expect(here).toHaveTextContent("Your notes on this Mac");
    expect(here).toHaveTextContent("Allowed");
    const off = within(it).getByRole("button", { name: "Turn off Apple Notes" });
    expect(off).toHaveAttribute("data-variant", "quiet");
    await user.click(off);
    await waitFor(() => expect(computer.macApps[0]?.on).toBe(false));
  });

  it("one macOS keeps out says so, with Open settings, then Check again", async () => {
    const computer = aMac("apple_notes", true);
    const { user, panel } = await openMac(computer, "Apple Notes");
    expect(within(panel()).getByText("Needs Notes access")).toBeInTheDocument();
    expect(group(panel(), "What Atlas reads")).toHaveTextContent("StatusWaiting for macOS");
    const access = group(panel(), "macOS access");
    expect(within(access).queryByRole("button", { name: "Reopen Atlas" })).toBeNull();
    expect(within(access).getByRole("alert")).toHaveTextContent(
      "Your Mac doesn't let Atlas into Notes yet",
    );
    await user.click(
      within(access).getByRole("button", { name: "Open System Settings for Apple Notes" }),
    );
    expect(computer.macSettingsOpened).toEqual(["apple_notes"]);
    computer.allowMac("apple_notes");
    await user.click(within(access).getByRole("button", { name: "Check again" }));
    await waitFor(() =>
      expect(within(panel()).queryByRole("region", { name: "macOS access" })).toBeNull(),
    );
    expect(group(panel(), "What Atlas reads")).toHaveTextContent("Allowed");
  });

  it("an app that takes hold only once Atlas reopens offers Reopen Atlas beside its settings", async () => {
    const computer = aMac("mac_commands", true);
    const { user, panel } = await openMac(computer, "Commands");
    const access = group(panel(), "macOS access");
    expect(
      within(access).getByRole("button", { name: "Open System Settings for Commands" }),
    ).toBeInTheDocument();
    await user.click(within(access).getByRole("button", { name: "Reopen Atlas" }));
    expect(computer.reopened).toBe(1);
  });

  it("on Windows, Commands' panel names this PC and no macOS", async () => {
    const computer = aMac("mac_commands");
    const { panel } = await openMac(computer, "Commands", "win32");
    expect(group(panel(), "What Atlas reads")).toHaveTextContent("StatusWorking");
    expect(within(panel()).queryByRole("region", { name: "macOS access" })).toBeNull();
    expect(within(panel()).queryByText("macOS access")).toBeNull();
    expect(panel()).toHaveTextContent("Atlas runs commands on this PC as you");
    expect(panel()).toHaveTextContent("under Execution on this computer below");
    expect(panel()).not.toHaveTextContent(/macOS|Mac\b|sealed|WhatsApp/);
  });

  it("on Windows, Apps' panel names this PC and its apps, and no Mac", async () => {
    const computer = aMac("mac_apps");
    const { panel } = await openMac(computer, "Apps", "win32");
    expect(group(panel(), "What Atlas reads")).toHaveTextContent("StatusWorking");
    expect(panel()).toHaveTextContent("works in an app on this PC for you, such as Notepad");
    expect(panel()).toHaveTextContent("running as administrator");
    expect(panel()).not.toHaveTextContent(/Mac|Finder|Keynote/);
  });
});

describe("engine-backed OAuth sign-out reasons and blocked scopes in Manage", () => {
  it("maps sign_out_reason, sign_out_help_url and blocked_products from connection.list", async () => {
    const engine = new FakeEngine();
    const checkup = "https://myaccount.google.com/security-checkup";
    const google = engine.connect("dana@acme.com", ["Gmail"]);
    google.state = "needs_reconnect";
    google.problem = "Google revoked Atlas's sign-in.";
    google.sign_out_reason = "mfa_required";
    google.sign_out_help_url = checkup;
    google.blocked_products = ["Calendar"];

    const { user, computer } = await openMainWindow({ engine });
    await railTo(user, /^Connectors/);
    const banner = await screen.findByRole("article", { name: "Google, needs you" });
    expect(banner).toHaveTextContent(
      "Requires multi-factor verification again. Reconnect and complete verification.",
    );
    await user.click(within(banner).getByRole("button", { name: "Open Google Security Checkup" }));
    expect(computer.linksOpened).toEqual([checkup]);

    const connected = screen.getByRole("region", { name: /^(Connected|Needs you)$/ });
    const card = within(connected).getByRole("article", { name: /^Google/ });
    await user.click(within(card).getByRole("button", { name: "Manage Google" }));
    const drawer = screen.getByRole("dialog", { name: "Google" });
    expect(within(drawer).getByRole("alert")).toHaveTextContent(
      "Google requires multi-factor verification again. Reconnect and complete verification.",
    );
    expect(within(drawer).getByRole("status")).toHaveTextContent(
      "Not granted on last sign-in: Calendar.",
    );
  });

  it("explains client_invalid in plain language in both banner and Manage", async () => {
    const engine = new FakeEngine();
    const google = engine.connect("dana@acme.com", ["Gmail"]);
    google.state = "needs_reconnect";
    google.sign_out_reason = "client_invalid";

    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Connectors/);
    const expected =
      "Google needs a fresh sign-in because Atlas's app connection changed. Reconnect to restore access.";
    const banner = await screen.findByRole("article", { name: "Google, needs you" });
    expect(banner).toHaveTextContent(expected.replace("Google needs", "Needs"));

    const connected = screen.getByRole("region", { name: /^(Connected|Needs you)$/ });
    const card = within(connected).getByRole("article", { name: /^Google/ });
    await user.click(within(card).getByRole("button", { name: "Manage Google" }));
    const drawer = screen.getByRole("dialog", { name: "Google" });
    expect(within(drawer).getByRole("alert")).toHaveTextContent(expected);
  });
});
