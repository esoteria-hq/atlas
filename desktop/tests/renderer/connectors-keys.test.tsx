// Connecting with a key through the engine: the key drawer, refused words, the connector's
// questions.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { KeyProvider } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { CLAY, CORESIGNAL, ICYPEAS, INSTANTLY, NUTSHELL, STRIPE } from "./fake-catalogue";
import { openMainWindow, railTo, statuses, pickKind } from "./open-main-window";

const KEY = "inst-key-acme";
const REFUSED = "Instantly didn't accept that key. Check you copied all of it, then try again.";
const BECAUSE = "Your Instantly sends its emails to OutboundSync, which records them in a CRM.";

function withInstantly(): FakeEngine {
  const engine = new FakeEngine();
  engine.connectorEntries = [INSTANTLY, ...engine.connectorEntries];
  return engine;
}

async function openConnectors(engine: FakeEngine) {
  const links = vi.fn<(url: string) => void>();
  const page = await openMainWindow({
    engine,
    bridge: { links: { open: links, openDriveFile: () => undefined } },
  });
  await railTo(page.user, /^Connectors/);
  await screen.findByRole("heading", { level: 1, name: "Connectors" });
  return { ...page, links };
}

async function openOutreach(page: Awaited<ReturnType<typeof openConnectors>>) {
  await pickKind(page.user, /^Marketing/);
  const region = screen.getByRole("region", { name: "Add an app" });
  await page.user.click(within(region).getByRole("button", { name: "Connect Instantly" }));
  return screen.getByRole("dialog", { name: "Connect Instantly" });
}

const engineRequests = (engine: FakeEngine, method: string) =>
  engine.requests.filter((request) => request.method === method).map((request) => request.params);

describe("Connecting with a key", () => {
  it("the drawer says where the key is in Instantly and opens that page", async () => {
    const page = await openConnectors(withInstantly());

    const drawer = await openOutreach(page);

    expect(
      within(drawer).getByText(
        "In Instantly, open Settings, then Integrations, then API Keys. Press Create API Key, give it all scopes, and paste it here.",
      ),
    ).toBeInTheDocument();
    await page.user.click(
      within(drawer).getByRole("button", { name: "Open Instantly's settings" }),
    );
    expect(page.links).toHaveBeenCalledWith("https://app.instantly.ai/app/settings/integrations");
  });

  it("a refused key shows the engine's words in the drawer, and nothing connects", async () => {
    const engine = withInstantly();
    const page = await openConnectors(engine);
    const drawer = await openOutreach(page);

    await page.user.type(within(drawer).getByLabelText("Instantly key"), "inst-key-typo");
    await page.user.click(within(drawer).getByRole("button", { name: /^Connect .* with key$/ }));

    expect(await within(drawer).findByRole("alert")).toHaveTextContent(REFUSED);
    expect(engineRequests(engine, "connection.add_key")).toEqual([
      { connector: "instantly", key: "inst-key-typo", settings: {} },
    ]);
    expect(engine.connections).toEqual([]);
  });

  it("a key connector a newer Atlas lists, which this app doesn't name, still sends its key for the engine to decide", async () => {
    const engine = new FakeEngine();
    const lemlist = { ...INSTANTLY, id: "lemlist", name: "Lemlist" } as unknown as typeof INSTANTLY;
    engine.connectorEntries = [lemlist, ...engine.connectorEntries];
    const page = await openConnectors(engine);
    await pickKind(page.user, /^Marketing/);
    const region = screen.getByRole("region", { name: "Add an app" });
    await page.user.click(within(region).getByRole("button", { name: "Connect Lemlist" }));
    const drawer = screen.getByRole("dialog", { name: "Connect Lemlist" });

    await page.user.type(within(drawer).getByLabelText("Lemlist key"), "lem-key");
    await page.user.click(within(drawer).getByRole("button", { name: /^Connect .* with key$/ }));

    expect(await within(drawer).findByRole("alert")).toHaveTextContent(
      "Lemlist didn't accept that key.",
    );
    expect(engineRequests(engine, "connection.add_key")).toEqual([
      { connector: "lemlist", key: "lem-key", settings: {} },
    ]);
  });

  it("a good key asks the CRM question pre-filled with Atlas's guess, and saves the answer", async () => {
    const engine = withInstantly();
    engine.instantlyKey(KEY, "Acme Outbound", {
      crm_recording: { value: "yes", because: BECAUSE },
    });
    const page = await openConnectors(engine);
    const drawer = await openOutreach(page);

    await page.user.type(within(drawer).getByLabelText("Instantly key"), KEY);
    await page.user.click(within(drawer).getByRole("button", { name: /^Connect .* with key$/ }));

    const question = await within(drawer).findByRole("radiogroup", {
      name: "Does something already record your Instantly emails in your CRM?",
    });
    expect(within(question).getByRole("radio", { name: "Yes" })).toBeChecked();
    expect(within(drawer).getByText(BECAUSE)).toBeInTheDocument();
    await page.user.click(within(question).getByRole("radio", { name: "Not sure" }));
    await page.user.click(within(drawer).getByRole("button", { name: "Save" }));

    await waitFor(() => expect(statuses()).toContain("Instantly connected as Acme Outbound."));
    expect(engineRequests(engine, "connection.update")).toEqual([
      { connection_id: "connection-1", settings: { crm_recording: "not_sure" } },
    ]);
    expect(engine.connections[0]?.settings).toEqual({ crm_recording: "not_sure" });
    const tile = within(screen.getByRole("region", { name: "Connected" })).getByRole("article", {
      name: "Instantly",
    });
    expect(tile.getAttribute("title")).toContain("Acme Outbound");
  });

  it("Manage shows the answer and changes it", async () => {
    const engine = withInstantly();
    engine.connectInstantly("Acme Outbound", { crm_recording: "no" });
    const page = await openConnectors(engine);

    await page.user.click(
      within(screen.getByRole("region", { name: "Connected" })).getByRole("button", {
        name: "Manage Instantly",
      }),
    );
    const drawer = screen.getByRole("dialog", { name: "Instantly" });
    const question = within(drawer).getByRole("radiogroup", {
      name: "Does something already record your Instantly emails in your CRM?",
    });
    expect(within(question).getByRole("radio", { name: "No" })).toBeChecked();
    await page.user.click(within(question).getByRole("radio", { name: "Yes" }));
    await page.user.click(within(drawer).getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(engineRequests(engine, "connection.update")).toEqual([
        { connection_id: "connection-1", settings: { crm_recording: "yes" } },
      ]),
    );
    await waitFor(() => expect(statuses()).toContain("Saved."));
  });

  it("a key connection that stopped working is named on the health line, whose Reconnect opens its key drawer", async () => {
    const engine = withInstantly();
    const lost = engine.connectInstantly("Acme Outbound");
    engine.lose(
      lost.id,
      "Instantly no longer accepts Atlas's key: Invalid API key. Press Reconnect.",
    );
    const page = await openMainWindow({ engine });

    const line = await screen.findByRole("status", { name: "Atlas's health" });
    expect(line).toHaveTextContent(
      "Atlas lost access to Instantly. Acme Outbound. Instantly no longer accepts Atlas's key: Invalid API key. Press Reconnect.",
    );
    await page.user.click(within(line).getByRole("button", { name: "Reconnect Instantly" }));

    const drawer = await screen.findByRole("dialog", { name: "Reconnect Instantly" });
    expect(within(drawer).getByLabelText("Instantly key")).toBeInTheDocument();
  });
});

const CLAY_KEY = "clay-key-acme";
const NOT_FOUND =
  "Clay can't find that research function, or its API access is off. Check its id and that API access is on in its Details, then connect again with it.";

async function openClay(page: Awaited<ReturnType<typeof openConnectors>>) {
  await pickKind(page.user, /^Sales/);
  const region = screen.getByRole("region", { name: "Add an app" });
  await page.user.click(within(region).getByRole("button", { name: "Connect Clay" }));
  return screen.getByRole("dialog", { name: "Connect Clay" });
}

function withClay(): FakeEngine {
  const engine = new FakeEngine();
  engine.connectorEntries = [CLAY, ...engine.connectorEntries];
  return engine;
}

describe("Connecting Clay", () => {
  it("asks for the research function beside the key, says how to build it, and fills in credits per company", async () => {
    const engine = withClay();
    engine.clayKey(CLAY_KEY, "Acme Research");
    const page = await openConnectors(engine);
    const drawer = await openClay(page);

    expect(within(drawer).getByLabelText("Credits it costs per company")).toHaveValue("1");
    expect(within(drawer).getByText(/turn on API access and copy its id/)).toBeInTheDocument();
    await page.user.type(within(drawer).getByLabelText("Clay key"), CLAY_KEY);
    await page.user.type(
      within(drawer).getByLabelText("Your Atlas research function's id"),
      "t_research",
    );
    await page.user.click(within(drawer).getByRole("button", { name: /^Connect .* with key$/ }));

    await waitFor(() => expect(statuses()).toContain("Clay connected as Acme Research."));
    expect(engineRequests(engine, "connection.add_key")).toEqual([
      {
        connector: "clay",
        key: CLAY_KEY,
        settings: { function_id: "t_research", credits_per_company: "1" },
      },
    ]);
  });

  it("a research function Clay couldn't find connects the key, and the tile says so", async () => {
    const engine = withClay();
    engine.clayKey(CLAY_KEY, "Acme Research", NOT_FOUND);
    const page = await openConnectors(engine);
    const drawer = await openClay(page);

    await page.user.type(within(drawer).getByLabelText("Clay key"), CLAY_KEY);
    await page.user.type(
      within(drawer).getByLabelText("Your Atlas research function's id"),
      "t_typo",
    );
    await page.user.click(within(drawer).getByRole("button", { name: /^Connect .* with key$/ }));

    await waitFor(() =>
      expect(statuses()).toContain(`Clay connected as Acme Research. ${NOT_FOUND}`),
    );
    const tile = within(screen.getByRole("region", { name: "Connected" })).getByRole("article", {
      name: "Clay",
    });
    expect(tile.getAttribute("title")).toContain(NOT_FOUND);
  });
});

describe("Connecting an app of the apps table with a key", () => {
  async function openTile(
    page: Awaited<ReturnType<typeof openConnectors>>,
    shelf: RegExp,
    name: string,
  ) {
    await pickKind(page.user, shelf);
    const region = screen.getByRole("region", { name: "Add an app" });
    await page.user.click(within(region).getByRole("button", { name: `Connect ${name}` }));
    return screen.getByRole("dialog", { name: `Connect ${name}` });
  }

  it("Nutshell sits in Sales and sends the rep's login email with its key", async () => {
    const engine = new FakeEngine();
    engine.connectorEntries = [NUTSHELL, ...engine.connectorEntries];
    engine.appKey("nutshell", "nutshell-key", "priya@acme.com");
    const page = await openConnectors(engine);
    const drawer = await openTile(page, /^Sales/, "Nutshell");

    expect(
      within(drawer).getByText(
        "In Nutshell, open Setup, then API keys, and create a key. Paste it here with the email you sign in to Nutshell with.",
      ),
    ).toBeInTheDocument();
    await page.user.type(within(drawer).getByLabelText("Nutshell key"), "nutshell-key");
    await page.user.type(
      within(drawer).getByLabelText("Your Nutshell login email"),
      "priya@acme.com",
    );
    await page.user.click(within(drawer).getByRole("button", { name: /^Connect .* with key$/ }));

    await waitFor(() => expect(statuses()).toContain("Nutshell connected as priya@acme.com."));
    expect(engineRequests(engine, "connection.add_key")).toEqual([
      { connector: "nutshell", key: "nutshell-key", settings: { email: "priya@acme.com" } },
    ]);
  });

  it.each([
    { entry: ICYPEAS, shelf: /^Sales/ },
    { entry: CORESIGNAL, shelf: /^Sales/ },
  ])(
    "$entry.name says where its key is, shows a refusal and connects a good key",
    async ({ entry, shelf }) => {
      const engine = new FakeEngine();
      engine.connectorEntries = [entry, ...engine.connectorEntries];
      engine.appKey(entry.id as KeyProvider, `${entry.id}-key`);
      const page = await openConnectors(engine);
      const drawer = await openTile(page, shelf, entry.name);

      expect(within(drawer).getByText(entry.key_help?.words ?? "")).toBeInTheDocument();
      await page.user.type(within(drawer).getByLabelText(`${entry.name} key`), "typo");
      await page.user.click(within(drawer).getByRole("button", { name: /^Connect .* with key$/ }));
      expect(await within(drawer).findByRole("alert")).toHaveTextContent(
        `${entry.name} didn't accept that key. Check you copied all of it, then try again.`,
      );
      await page.user.clear(within(drawer).getByLabelText(`${entry.name} key`));
      await page.user.type(within(drawer).getByLabelText(`${entry.name} key`), `${entry.id}-key`);
      await page.user.click(within(drawer).getByRole("button", { name: /^Connect .* with key$/ }));

      await waitFor(() => expect(statuses()).toContain(`${entry.name} connected.`));
      expect(engine.connections.map((each) => each.provider)).toEqual([entry.id]);
    },
  );
});

describe("Connecting Stripe, by Esoteria's app or a restricted key", () => {
  const STRIPE_KEY = "rk_test_atlas";

  async function openFinance(engine: FakeEngine) {
    engine.connectorEntries = [STRIPE, ...engine.connectorEntries];
    const page = await openConnectors(engine);
    await pickKind(page.user, /^Finance/);
    const region = screen.getByRole("region", { name: "Add an app" });
    await page.user.click(within(region).getByRole("button", { name: "Connect Stripe" }));
    return { page, drawer: screen.getByRole("dialog", { name: "Connect Stripe" }) };
  }

  it("the drawer signs in with Stripe, or takes a key pasted instead", async () => {
    const engine = new FakeEngine();
    engine.providers = ["google", "stripe"];
    engine.stripeKey(STRIPE_KEY, "Esoteria");
    const { page, drawer } = await openFinance(engine);

    expect(within(drawer).getByRole("button", { name: "Connect Stripe" })).toBeInTheDocument();
    expect(within(drawer).getByText(STRIPE.key_help?.words ?? "")).toBeInTheDocument();
    await page.user.type(within(drawer).getByLabelText("Stripe key"), STRIPE_KEY);
    await page.user.click(within(drawer).getByRole("button", { name: /^Connect .* with key$/ }));

    await waitFor(() => expect(statuses()).toContain("Stripe connected as Esoteria."));
    expect(engineRequests(engine, "connection.add_key")).toEqual([
      { connector: "stripe", key: STRIPE_KEY, settings: {} },
    ]);
    expect(engineRequests(engine, "connection.start")).toEqual([]);
  });

  it("the sign-in opens Stripe's page to install Esoteria's app", async () => {
    const engine = new FakeEngine();
    engine.providers = ["google", "stripe"];
    const { page, drawer } = await openFinance(engine);

    await page.user.click(within(drawer).getByRole("button", { name: "Connect Stripe" }));

    await waitFor(() =>
      expect(engineRequests(engine, "connection.start")).toEqual([{ provider: "stripe" }]),
    );
  });

  it("without Esoteria's app on this Atlas, the drawer takes only the key", async () => {
    const engine = new FakeEngine();
    engine.providers = ["google"];
    const { drawer } = await openFinance(engine);

    expect(within(drawer).queryByRole("button", { name: "Connect Stripe" })).toBeNull();
    expect(within(drawer).getByLabelText("Stripe key")).toBeInTheDocument();
    expect(within(drawer).queryByRole("button", { name: "Send to your admin" })).toBeNull();
  });

  it("Send to your admin gives the rep a link to copy, saying until when it works", async () => {
    const engine = new FakeEngine();
    engine.providers = ["google", "stripe"];
    engine.adminLink = {
      url: `https://atlas.example.com/connect/priya.${"ab".repeat(32)}`,
      expires_at: new Date(2026, 9, 19, 9, 30).getTime() / 1000,
    };
    const { page, drawer } = await openFinance(engine);

    await page.user.click(within(drawer).getByRole("button", { name: "Send to your admin" }));

    const link = await within(drawer).findByLabelText("Link for your Stripe admin");
    expect(link).toHaveTextContent(engine.adminLink.url);
    expect(drawer).toHaveTextContent(
      "Send this link to your Stripe admin. They sign in to Stripe there, and the connection lands in your Atlas. It works once, until Mon Oct 19 at 9:30 am.",
    );
    expect(engineRequests(engine, "connection.invite")).toEqual([{ provider: "stripe" }]);
    await page.user.click(within(drawer).getByRole("button", { name: "Copy link" }));
    expect(await navigator.clipboard.readText()).toBe(engine.adminLink.url);
    expect(within(drawer).getByRole("button", { name: "Copied" })).toBeInTheDocument();
  });

  it("a connection the admin made says who connected it", async () => {
    const engine = new FakeEngine();
    engine.providers = ["google", "stripe"];
    engine.connectorEntries = [STRIPE, ...engine.connectorEntries];
    engine.connectedByAdmin("stripe", "finance@acme.com", "Acme Inc");
    await openConnectors(engine);

    const tile = within(screen.getByRole("region", { name: "Connected" })).getByRole("article", {
      name: "Stripe",
    });

    expect(tile.getAttribute("title")).toContain("Connected by finance@acme.com.");
  });

  it("allows leaving optional key settings blank when their default is empty", async () => {
    const engine = new FakeEngine();
    const bigquery: (typeof engine.connectorEntries)[number] = {
      id: "bigquery" as KeyProvider,
      name: "BigQuery",
      what: "Read-only BigQuery datasets, tables, jobs and SQL",
      shelf: "code",
      connects_by: "key",
      key_help: INSTANTLY.key_help,
      reads: "your BigQuery datasets, tables, jobs and read-only SQL queries",
      may_draft: null,
      settings: [
        {
          id: "project_id",
          label: "GCP Project ID",
          help: "Your Google Cloud project ID.",
          kind: "text",
          asked: "with_key",
          default: null,
          choices: [],
        },
        {
          id: "location",
          label: "Default location (optional)",
          help: "Optional BigQuery location.",
          kind: "text",
          asked: "with_key",
          default: "",
          choices: [],
        },
      ],
    };
    engine.connectorEntries = [bigquery, ...engine.connectorEntries];
    const page = await openConnectors(engine);
    await pickKind(page.user, /^Data and analytics/);
    const region = screen.getByRole("region", { name: "Add an app" });
    await page.user.click(within(region).getByRole("button", { name: "Connect BigQuery" }));
    const drawer = screen.getByRole("dialog", { name: "Connect BigQuery" });

    const submit = within(drawer).getByRole("button", { name: /^Connect .* with key$/ });
    expect(submit).toBeDisabled();
    await page.user.type(within(drawer).getByLabelText("BigQuery key"), "ya29.bq-token");
    await page.user.type(within(drawer).getByLabelText("GCP Project ID"), "acme-prod-analytics");
    expect(submit).toBeEnabled();
    await page.user.click(submit);

    await waitFor(() =>
      expect(engineRequests(engine, "connection.add_key")).toEqual([
        {
          connector: "bigquery",
          key: "ya29.bq-token",
          settings: { project_id: "acme-prod-analytics" },
        },
      ]),
    );
  });
});
