// Connectors from the engine (connector.list): the tiles are what this Atlas really offers, on their
// shelves; Connect and Reconnect sign in through the engine and the sign-in bridge, the Connected
// tab shows each real connection as whom it reads and when it needs reconnecting, and Remove
// reaches the engine.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import {
  APOLLO,
  ASANA,
  BREX,
  COPPER,
  FIGMA,
  HUNTER,
  LINEAR,
  N8N,
  STORE_LEADS,
} from "./fake-catalogue";
import type { ServerConnection } from "../../src/preload/bridge";
import {
  DEV_SERVER,
  openMainWindow,
  openAccountMenu,
  railTo,
  statuses,
  pickKind,
  shownKind,
} from "./open-main-window";

async function openConnectors(engine: FakeEngine) {
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Connectors/);
  await screen.findByRole("heading", { level: 1, name: "Connectors" });
  return page;
}

const addMore = () => screen.getByRole("region", { name: "Add an app" });
const connected = () => screen.getByRole("region", { name: "Connected" });
const tilesIn = (region: HTMLElement) =>
  within(region)
    .queryAllByRole("article")
    .map((tile) => tile.getAttribute("aria-label"));
const engineRequests = (engine: FakeEngine, method: string) =>
  engine.requests.filter((request) => request.method === method).map((request) => request.params);

afterEach(() => vi.useRealTimers());

describe("Connectors from the engine", () => {
  it("Add an app lists only what this Atlas offers, on its shelves", async () => {
    const engine = new FakeEngine();
    engine.providers = ["google", "slack"];
    const { user } = await openConnectors(engine);

    // The section keys list All and the kinds with something to add: Pipedrive, Notion and GitHub
    // take a pasted key where this Atlas can't sign in to them.
    expect(await shownKind()).toBe("All");
    expect(
      within(screen.getByRole("tablist", { name: "Sections" }))
        .getAllByRole("tab")
        .map((key) => key.textContent),
    ).toEqual(["All", "Communication 2", "Sales 1", "Productivity 1", "Engineering 1"]);
    expect(tilesIn(addMore())).toEqual(["Google", "Slack", "Pipedrive", "Notion", "GitHub"]);
    expect(screen.queryByRole("article", { name: "Microsoft 365" })).toBeNull();
    expect(
      within(within(addMore()).getByRole("article", { name: "Google" })).getByText(
        "Gmail, Calendar, Drive, Docs, Sheets, Contacts",
      ),
    ).toBeInTheDocument();

    await pickKind(user, /^Communication/);
    expect(tilesIn(addMore())).toEqual(["Google", "Slack"]);
  });

  it("Connect signs in through the engine and the rep's browser, and the tile turns connected once it lands", async () => {
    const engine = new FakeEngine();
    const { user, openSignIn } = await openConnectors(engine);

    await shownKind();
    await user.click(within(addMore()).getByRole("button", { name: "Connect Google" }));
    const drawer = screen.getByRole("dialog", { name: "Connect Google" });
    await user.click(within(drawer).getByRole("button", { name: "Connect Google" }));

    await waitFor(() =>
      expect(openSignIn).toHaveBeenCalledWith(
        "https://accounts.google.com/o/oauth2/v2/auth?state=1",
      ),
    );
    expect(engineRequests(engine, "connection.start")).toEqual([{ provider: "google" }]);
    expect(within(drawer).getByText(/Finish signing in in your browser/)).toBeInTheDocument();

    engine.connect("priya@acme.com");
    await act(async () => {
      fireEvent.focus(window);
    });

    await waitFor(() => expect(statuses()).toContain("Connected as priya@acme.com."));
    expect(screen.queryByRole("dialog", { name: "Connect Google" })).toBeNull();
    const google = within(connected()).getByRole("article", { name: "Google" });
    expect(google).toHaveAccessibleDescription(/priya@acme\.com/);
  });

  it("Apollo sits in Sales and signs in at Apollo's page through the engine", async () => {
    const engine = new FakeEngine();
    engine.providers = ["google", "microsoft", "slack", "apollo"];
    engine.connectorEntries = [APOLLO, ...engine.connectorEntries];
    const { user, openSignIn } = await openConnectors(engine);

    await pickKind(user, /^Sales/);
    expect(tilesIn(addMore())).toEqual(["Apollo", "Pipedrive"]);
    await user.click(within(addMore()).getByRole("button", { name: "Connect Apollo" }));
    const drawer = screen.getByRole("dialog", { name: "Connect Apollo" });
    await user.click(within(drawer).getByRole("button", { name: "Connect Apollo" }));

    await waitFor(() =>
      expect(openSignIn).toHaveBeenCalledWith(
        "https://mcp.apollo.io/mcp/oauth_metadata/redirect_to_authorize?state=1",
      ),
    );
    expect(engineRequests(engine, "connection.start")).toEqual([{ provider: "apollo" }]);

    engine.connectApp("apollo", "priya@acme.com", "Priya Rao");
    await act(async () => {
      fireEvent.focus(window);
    });

    await waitFor(() => expect(statuses()).toContain("Connected as priya@acme.com."));
    const apollo = within(connected()).getByRole("article", { name: "Apollo" });
    expect(apollo).toHaveAccessibleDescription(/priya@acme\.com/);
  });

  it("Hunter sits in Sales beside Apollo and signs in at Hunter's page through the engine", async () => {
    const engine = new FakeEngine();
    engine.providers = ["google", "apollo", "hunter"];
    engine.connectorEntries = [APOLLO, HUNTER, ...engine.connectorEntries];
    const { user, openSignIn } = await openConnectors(engine);

    await pickKind(user, /^Sales/);
    expect(tilesIn(addMore())).toEqual(["Apollo", "Hunter", "Pipedrive"]);
    await user.click(within(addMore()).getByRole("button", { name: "Connect Hunter" }));
    const drawer = screen.getByRole("dialog", { name: "Connect Hunter" });
    expect(
      within(drawer).getByText(/Changes to your leads and lists you ask for/),
    ).toBeInTheDocument();
    await user.click(within(drawer).getByRole("button", { name: "Connect Hunter" }));

    await waitFor(() =>
      expect(openSignIn).toHaveBeenCalledWith("https://hunter.io/oauth/authorize?state=1"),
    );
    expect(engineRequests(engine, "connection.start")).toEqual([{ provider: "hunter" }]);
    expect(
      within(drawer).getByText(/Sign in to Hunter if it asks, then allow Atlas\./),
    ).toBeInTheDocument();

    engine.connectApp("hunter", "priya@acme.com", "Priya Rao");
    await act(async () => {
      fireEvent.focus(window);
    });

    await waitFor(() => expect(statuses()).toContain("Connected as priya@acme.com."));
    const hunter = within(connected()).getByRole("article", { name: "Hunter" });
    expect(hunter).toHaveAccessibleDescription(/priya@acme\.com/);
  });

  it("Store Leads sits in Sales saying it needs the Pro plan and signs in at its page", async () => {
    const engine = new FakeEngine();
    engine.providers = ["google", "storeleads"];
    engine.connectorEntries = [STORE_LEADS, ...engine.connectorEntries];
    const { user, openSignIn } = await openConnectors(engine);

    await pickKind(user, /^Sales/);
    expect(tilesIn(addMore())).toContain("Store Leads");
    await user.click(within(addMore()).getByRole("button", { name: "Connect Store Leads" }));
    const drawer = screen.getByRole("dialog", { name: "Connect Store Leads" });
    expect(within(drawer).getAllByText(/needs a Store Leads Pro plan or above/)).not.toHaveLength(
      0,
    );
    await user.click(within(drawer).getByRole("button", { name: "Connect Store Leads" }));

    await waitFor(() =>
      expect(openSignIn).toHaveBeenCalledWith("https://storeleads.app/oauth2/authorize?state=1"),
    );
    expect(
      within(drawer).getByText(/Sign in to Store Leads if it asks, then allow Atlas\./),
    ).toBeInTheDocument();
  });

  it("Copper sits in Sales and signs in at Copper's own page", async () => {
    const engine = new FakeEngine();
    engine.providers = ["google", "copper"];
    engine.connectorEntries = [COPPER, ...engine.connectorEntries];
    const { user, openSignIn } = await openConnectors(engine);

    await pickKind(user, /^Sales/);
    expect(tilesIn(addMore())).toContain("Copper");
    await user.click(within(addMore()).getByRole("button", { name: "Connect Copper" }));
    const drawer = screen.getByRole("dialog", { name: "Connect Copper" });
    await user.click(within(drawer).getByRole("button", { name: "Connect Copper" }));

    await waitFor(() =>
      expect(openSignIn).toHaveBeenCalledWith("https://app.copper.com/oauth/authorize?state=1"),
    );
    expect(
      within(drawer).getByText(/Log in to Copper if it asks, then authorize Atlas\./),
    ).toBeInTheDocument();
  });

  it("Asana sits in Productivity and signs in at Asana's own page", async () => {
    const engine = new FakeEngine();
    engine.providers = ["google", "asana"];
    engine.connectorEntries = [...engine.connectorEntries, ASANA];
    const { user, openSignIn } = await openConnectors(engine);

    await pickKind(user, /^Productivity/);
    expect(tilesIn(addMore())).toEqual(["Asana", "Notion"]);
    await user.click(within(addMore()).getByRole("button", { name: "Connect Asana" }));
    const drawer = screen.getByRole("dialog", { name: "Connect Asana" });
    await user.click(within(drawer).getByRole("button", { name: "Connect Asana" }));

    await waitFor(() =>
      expect(openSignIn).toHaveBeenCalledWith("https://app.asana.com/-/oauth_authorize?state=1"),
    );
  });

  it("n8n sits on Automation, asks the rep's own n8n address before the sign-in and opens its page there", async () => {
    const engine = new FakeEngine();
    engine.providers = ["google", "n8n"];
    engine.connectorEntries = [N8N, ...engine.connectorEntries];
    const { user, openSignIn } = await openConnectors(engine);

    await pickKind(user, /^Automation/);
    expect(tilesIn(addMore())).toEqual(["n8n"]);
    expect(
      within(within(addMore()).getByRole("article", { name: "n8n" })).getByText(
        "Your own workflows, run when you ask",
      ),
    ).toBeInTheDocument();
    await user.click(within(addMore()).getByRole("button", { name: "Connect n8n" }));
    const drawer = screen.getByRole("dialog", { name: "Connect n8n" });
    expect(drawer).toHaveTextContent(
      /an n8n admin must switch on MCP access, then make each workflow available in MCP/,
    );
    const address = () => within(drawer).getByRole("textbox", { name: "Your n8n address" });
    const signIn = () => within(drawer).getByRole("button", { name: "Connect n8n" });
    expect(within(drawer).getByText(/such as https:\/\/acme\.app\.n8n\.cloud/)).toBeInTheDocument();
    expect(signIn()).toBeDisabled();

    // The engine refuses an address it won't reach, in its words, and nothing opens; what was
    // typed stays to fix.
    engine.startRefusal =
      "Atlas can't sign in to n8n at http://acme.app.n8n.cloud: it must start with https://.";
    await user.type(address(), "http://acme.app.n8n.cloud");
    await user.click(signIn());
    expect(await within(drawer).findByRole("alert")).toHaveTextContent(
      "Atlas can't sign in to n8n at http://acme.app.n8n.cloud: it must start with https://.",
    );
    expect(address()).toHaveValue("http://acme.app.n8n.cloud");
    expect(openSignIn).not.toHaveBeenCalled();

    engine.startRefusal = null;
    await user.clear(address());
    await user.type(address(), "https://acme.app.n8n.cloud");
    await user.click(signIn());

    await waitFor(() =>
      expect(openSignIn).toHaveBeenCalledWith(
        "https://acme.app.n8n.cloud/mcp-oauth/authorize?state=1",
        { provider: "n8n", host: "acme.app.n8n.cloud" },
      ),
    );
    expect(engineRequests(engine, "connection.start")).toEqual([
      { provider: "n8n", settings: { address: "http://acme.app.n8n.cloud" } },
      { provider: "n8n", settings: { address: "https://acme.app.n8n.cloud" } },
    ]);
    expect(
      within(drawer).getByText(/Sign in to your n8n if it asks, then allow Atlas\./),
    ).toBeInTheDocument();
  });

  it("Brex sits on Finance and signs in at Brex's page through the engine", async () => {
    const engine = new FakeEngine();
    engine.providers = ["google", "brex"];
    engine.connectorEntries = [BREX, ...engine.connectorEntries];
    const { user, openSignIn } = await openConnectors(engine);

    await pickKind(user, /^Finance/);
    expect(tilesIn(addMore())).toEqual(["Brex"]);
    await user.click(within(addMore()).getByRole("button", { name: "Connect Brex" }));
    const drawer = screen.getByRole("dialog", { name: "Connect Brex" });
    await user.click(within(drawer).getByRole("button", { name: "Connect Brex" }));

    await waitFor(() =>
      expect(openSignIn).toHaveBeenCalledWith(
        "https://accounts-api.brex.com/oauth2/default/v1/authorize?state=1",
      ),
    );
    expect(engineRequests(engine, "connection.start")).toEqual([{ provider: "brex" }]);
  });

  it("A workspace connection with no address, an integration's key, reads as its name there", async () => {
    const engine = new FakeEngine();
    engine.connectSlack("", "Atlas", { name: "Acme", address: "" });
    await openConnectors(engine);

    expect(
      await within(await screen.findByRole("region", { name: "Connected" })).findByRole("article", {
        name: "Slack",
      }),
    ).toHaveAccessibleDescription(/Atlas in Acme/);
  });

  it("Connected shows each real connection as whom it reads, what needs reconnecting first", async () => {
    const engine = new FakeEngine();
    engine.connect("priya@acme.com");
    engine.connect("priya@example.com");
    engine.signedOut(
      "priya@example.com",
      "Google no longer accepts Atlas's sign-in. Press Reconnect.",
    );
    engine.connectSlack("priya@acme.com", "Priya", { name: "Acme", address: "acme.slack.com" });
    const { user } = await openConnectors(engine);

    expect(
      await within(await screen.findByRole("region", { name: "Connected" })).findByRole("heading", {
        name: "Connected 3",
      }),
    ).toBeInTheDocument();
    expect(screen.getByText("3 connected, and 1 needs you.")).toBeInTheDocument();

    expect(tilesIn(connected())).toEqual([
      "Google, priya@example.com, needs you",
      "Google, priya@acme.com",
      "Slack",
    ]);
    const lost = within(connected()).getByRole("article", {
      name: "Google, priya@example.com, needs you",
    });
    expect(within(lost).getByText("Needs reconnecting")).toBeInTheDocument();
    expect(within(connected()).getByRole("article", { name: "Slack" })).toHaveAccessibleDescription(
      /priya@acme\.com in Acme/,
    );

    await user.click(
      within(screen.getByRole("region", { name: "Google stopped working" })).getByRole("button", {
        name: "Reconnect Google",
      }),
    );
    const drawer = screen.getByRole("dialog", { name: "Reconnect Google" });
    await user.click(within(drawer).getByRole("button", { name: "Connect Google" }));
    await waitFor(() =>
      expect(engineRequests(engine, "connection.start")).toEqual([{ provider: "google" }]),
    );
  });

  it("Remove reaches the engine once its thirty seconds are up, and the connector is there to add again", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const engine = new FakeEngine();
    engine.connectSlack("priya@acme.com", "Priya", { name: "Acme", address: "acme.slack.com" });
    const { user } = await openConnectors(engine);

    await user.click(within(connected()).getByRole("button", { name: "Manage Slack" }));
    await user.click(
      within(screen.getByRole("dialog", { name: "Slack" })).getByRole("button", {
        name: "Disconnect",
      }),
    );
    await user.click(
      within(screen.getByRole("dialog", { name: "Disconnect Slack?" })).getByRole("button", {
        name: "Disconnect",
      }),
    );
    expect(engineRequests(engine, "connection.remove")).toEqual([]);
    await act(() => vi.advanceTimersByTimeAsync(31_000));

    expect(engineRequests(engine, "connection.remove")).toEqual([
      { connection_id: "connection-1" },
    ]);
    expect(engine.connections).toEqual([]);
    await waitFor(() => expect(screen.queryByRole("region", { name: "Connected" })).toBeNull());
    await user.click(
      await screen.findByRole("button", {
        name: "Connect again: Slack disconnected. Nothing it already read is deleted",
      }),
    );
    expect(screen.getByRole("dialog", { name: "Connect Slack" })).toBeInTheDocument();
  });

  it("the rail counts what needs reconnecting from the engine, once it answers as the window opens", async () => {
    const engine = new FakeEngine();
    engine.connect("priya@acme.com");
    engine.signedOut(
      "priya@acme.com",
      "Google no longer accepts Atlas's sign-in. Press Reconnect.",
    );
    const reach: { server?: (server: ServerConnection) => void } = {};
    const server = new Promise<ServerConnection>((resolve) => (reach.server = resolve));

    const { user } = await openMainWindow({ engine, bridge: { connection: () => server } });
    await act(async () => reach.server?.(DEV_SERVER));

    const rail = screen.getByRole("navigation", { name: "Atlas" });
    await within(rail).findByRole("button", {
      name: /account and settings, connectors need a look$/,
    });
    const menu = await openAccountMenu(user);
    expect(
      within(menu).getByRole("menuitem", { name: "Connectors, 1 needs you" }),
    ).toBeInTheDocument();
  });
});

describe("Linear and Figma connections", () => {
  it.each([
    [
      LINEAR,
      "Productivity",
      "Choose your Linear organization, then allow Atlas.",
      "https://linear.app/oauth/authorize?state=1",
    ],
    [
      FIGMA,
      "Design and media",
      "Allow Figma REST access. Native editing needs separate approved access.",
      "https://www.figma.com/oauth?state=1",
    ],
  ] as const)(
    "connects %s through the browser and explains its access",
    async (entry, shelf, hint, url) => {
      const engine = new FakeEngine();
      engine.providers = [entry.id as "linear" | "figma"];
      engine.connectorEntries = [entry];
      const { user, openSignIn } = await openConnectors(engine);
      expect(
        await within(await screen.findByRole("region", { name: "Add an app" })).findByRole(
          "heading",
          { level: 3, name: shelf },
        ),
      ).toBeInTheDocument();
      await user.click(within(addMore()).getByRole("button", { name: `Connect ${entry.name}` }));
      await user.click(screen.getByRole("button", { name: `Connect ${entry.name}` }));
      await waitFor(() => expect(openSignIn).toHaveBeenCalledWith(url));
      expect(document.body).toHaveTextContent(hint);
      expect(engineRequests(engine, "connection.start")).toEqual([{ provider: entry.id }]);
    },
  );
});

describe("The rep's mailbox", () => {
  it("Add an app opens on All, Communication first, where the user starts", async () => {
    const engine = new FakeEngine();
    engine.connectorEntries = [APOLLO, ...engine.connectorEntries];
    engine.providers = ["google", "microsoft", "slack", "apollo"];
    await openConnectors(engine);

    expect(await shownKind()).toBe("All");
    expect(
      within(screen.getByRole("tablist", { name: "Sections" })).getAllByRole("tab")[1]?.textContent,
    ).toMatch(/^Communication/);
    expect(within(addMore()).getAllByRole("heading", { level: 3 })[0]).toHaveTextContent(
      "Communication",
    );
  });

  it("a connected mailbox leads to the Calendar from its panel", async () => {
    const engine = new FakeEngine();
    engine.connect("priya@acme.com");
    const { user } = await openConnectors(engine);

    const google = within(connected()).getByRole("article", { name: "Google" });
    await user.click(within(google).getByRole("button", { name: "Manage Google" }));
    await user.click(
      within(screen.getByRole("dialog", { name: "Google" })).getByRole("button", {
        name: /Open the Calendar/,
      }),
    );
    expect(await screen.findByRole("heading", { level: 1, name: /^Calendar/ })).toBeInTheDocument();
  });

  it("the one mailbox disconnects like any app; Switch account signs in another, then lets the old go", async () => {
    const engine = new FakeEngine();
    const old = engine.connect("priya@acme.com");
    const { user, openSignIn } = await openConnectors(engine);

    await user.click(screen.getByRole("button", { name: "Manage Google" }));
    const drawer = screen.getByRole("dialog", { name: "Google" });
    expect(drawer).not.toHaveTextContent("can't be disconnected");
    expect(within(drawer).getByRole("button", { name: "Disconnect" })).toBeEnabled();
    await user.click(within(drawer).getByRole("button", { name: "Switch account" }));

    await waitFor(() => expect(openSignIn).toHaveBeenCalled());
    expect(engineRequests(engine, "connection.remove")).toEqual([]);
    engine.connect("sam@acme.com");
    await act(async () => {
      fireEvent.focus(window);
    });

    await waitFor(() => expect(statuses()).toContain("Connected as sam@acme.com."));
    expect(engineRequests(engine, "connection.remove")).toEqual([{ connection_id: old.id }]);
  });

  it("with two mailboxes connected, either can be disconnected", async () => {
    const engine = new FakeEngine();
    engine.connect("priya@acme.com");
    engine.connectMicrosoft("priya@acme.onmicrosoft.com");
    const { user } = await openConnectors(engine);

    await user.click(screen.getByRole("button", { name: "Manage Google" }));
    expect(
      within(screen.getByRole("dialog", { name: "Google" })).getByRole("button", {
        name: "Disconnect",
      }),
    ).toBeInTheDocument();
  });
});

// Live 2026-10-25 a missing model key failed ~1,450 runs, each its own stuck card, with nothing to
// say why: the engine now holds the work and says so once.
describe("the health line when Atlas's AI model can't be called", () => {
  it("says so once, over any connection, with the engine's reason", async () => {
    const engine = new FakeEngine();
    engine.modelProblem = {
      problem:
        "Atlas's model isn't set up on its server yet. That's on our side, not something you did.",
      since: Date.UTC(2026, 9, 25, 15, 12) / 1000,
      fix: "ours",
    };

    await openMainWindow({ engine });

    // One line in the top bar (R29), its reason said with it.
    const line = (await screen.findByText("Atlas can't reach its AI model.")).closest(
      "[data-bar-line]",
    ) as HTMLElement;
    expect(line).toHaveAttribute("role", "status");
    expect(line).toHaveTextContent("Atlas can't reach its AI model");
    expect(line).toHaveTextContent("That's on our side, not something you did.");
    // The engine says it in the user's words: no key names (developer, 2026-11-04).
    expect(line).not.toHaveTextContent(/_API_KEY/);
    expect(line).toHaveTextContent("carries on by itself once it's fixed");
  });

  it("shows nothing while the model works", async () => {
    const engine = new FakeEngine();

    await openMainWindow({ engine });
    await waitFor(() =>
      expect(engine.requests.some((r) => r.method === "model.health")).toBe(true),
    );

    expect(screen.queryByRole("status", { name: "Atlas's health" })).toBeNull();
    expect(document.querySelector("[data-bar-line]")).toBeNull();
  });
});
