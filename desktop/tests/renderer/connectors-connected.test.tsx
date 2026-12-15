// Connectors' connected apps: what needs the user first, Manage, a held disconnect, files, the
// rail's count.
import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { HealthAlert } from "../../src/renderer/api/health";
import { connector, FakeConnectors } from "./fake-connectors";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, statuses } from "./open-main-window";
import { agreeToGoogle } from "./google-notice";

const NOW = new Date(2026, 9, 9, 9, 30);

const GOOGLE = connector({
  id: "google",
  name: "Google",
  shelf: "mail_and_calendar",
  what: "Gmail, Calendar, Drive",
  reads: "Gmail, Calendar, Drive",
  status: "on",
  spine: true,
  account: "dana@whitfieldfreight.com",
});
const GONG = connector({
  id: "gong",
  name: "Gong",
  shelf: "meetings",
  what: "Recorded sales calls and their transcripts, read-only",
  reads: "recorded sales calls",
  status: "on",
  readAt: new Date(2026, 9, 9, 9, 10).toISOString(),
  connect: { kind: "key", fields: [{ id: "key", label: "Access key", secret: true }] },
});
const HUBSPOT = connector({
  id: "hubspot",
  name: "HubSpot",
  shelf: "crm",
  reads: "contacts, companies, deals",
  status: "need",
  note: "stopped accepting Atlas's sign-in on Oct 7",
});
const SLACK = connector({ id: "slack", name: "Slack", shelf: "docs" });

async function openConnectors(
  fake = new FakeConnectors([GOOGLE, GONG, HUBSPOT, SLACK]),
  more = {},
  engine = new FakeEngine(),
) {
  const page = await openMainWindow({ engine, sources: { ...fake.sources, ...more } });
  await railTo(page.user, /^Connectors/);
  await screen.findByRole("heading", { level: 1, name: "Connectors" });
  return { ...page, fake };
}

const connected = () => screen.getByRole("region", { name: "Connected" });
const tile = (name: string) => within(connected()).getByRole("article", { name });
const rail = () => screen.getByRole("navigation", { name: "Atlas" });

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("Connectors: connected apps", () => {
  it("lists what needs you first in red, then each app as whom it's connected, as cards whose descriptions say when", async () => {
    const { user } = await openConnectors();
    await screen.findByRole("region", { name: "Connected" });
    (document.activeElement as HTMLElement | null)?.blur();
    await user.keyboard("{ArrowDown}");
    expect(document.activeElement).toBe(tile("HubSpot, needs you"));

    expect(
      within(connected())
        .getAllByRole("article")
        .map((a) => a.getAttribute("aria-label")),
    ).toEqual(["HubSpot, needs you", "Google", "Gong"]);
    expect(screen.getByRole("list", { name: "At a glance" })).toHaveTextContent("3 connected");
    expect(
      within(screen.getByRole("region", { name: "HubSpot stopped working" })).getByRole("button", {
        name: "Reconnect HubSpot",
      }),
    ).toBeInTheDocument();
    const lost = within(tile("HubSpot, needs you")).getByText("Needs reconnecting");
    expect(lost.parentElement).toHaveClass("text-warn");
    expect(lost.parentElement?.querySelector('[aria-hidden="true"]')).not.toBeNull();
    const who = within(tile("Google")).getByText("dana@whitfieldfreight.com");
    expect(who).toHaveClass("truncate");
    expect(who).toHaveAttribute("title", "dana@whitfieldfreight.com");
    expect(who.parentElement).not.toHaveClass("text-warn");
    expect(who.parentElement?.querySelector('[aria-hidden="true"]')).toBeNull();
    expect(within(tile("Gong")).getByText("Connected")).toBeInTheDocument();
    expect(tile("Google")).toHaveAccessibleDescription(
      "dana@whitfieldfreight.com · Gmail, Calendar, Drive.",
    );
    expect(tile("HubSpot, needs you")).toHaveAccessibleDescription(
      "Stopped accepting Atlas's sign-in on Oct 7; Atlas can't read contacts, companies, deals until you reconnect it.",
    );
    expect(tile("Gong")).toHaveAccessibleDescription(/^read 9:10 am · /);

    await user.click(within(tile("Gong")).getByRole("button", { name: "Manage Gong" }));
    expect(
      within(screen.getByRole("dialog", { name: "Gong" })).queryByRole("button", { name: /^Open/ }),
    ).toBeNull();
    await user.click(screen.getByRole("button", { name: "Close" }));
    await user.click(within(tile("Google")).getByRole("button", { name: "Manage Google" }));
    await user.click(
      within(screen.getByRole("dialog", { name: "Google" })).getByRole("button", {
        name: /Open the Calendar/,
      }),
    );
    expect(await screen.findByRole("heading", { level: 1, name: /^Calendar/ })).toBeInTheDocument();
  });

  it("a lost connection's Reconnect is the page's one black key; a healthy page has none", async () => {
    await openConnectors();
    const lost = await screen.findByRole("region", { name: "HubSpot stopped working" });
    const keys = document.querySelectorAll('main [data-variant="primary"]');
    expect(keys).toHaveLength(1);
    expect(within(lost).getByRole("button", { name: "Reconnect HubSpot" })).toBe(keys[0]);
    expect(keys[0]?.querySelector('[data-icon="plug"]')).not.toBeNull();
    expect(
      within(tile("HubSpot, needs you")).getByRole("button", { name: "Manage HubSpot" }),
    ).toHaveAttribute("data-variant", "quiet");
    cleanup();
    await openConnectors(new FakeConnectors([GOOGLE, GONG, SLACK]));
    await screen.findByRole("article", { name: "Google" });
    expect(document.querySelectorAll('main [data-variant="primary"]')).toHaveLength(0);
  });

  it("Reconnect from its banner signs in again, and the rail's count clears once it lands", async () => {
    const { user, fake } = await openConnectors();
    expect(
      within(rail()).getByRole("button", {
        name: /account and settings, connectors need a look$/,
      }),
    ).toBeInTheDocument();
    await user.click(
      within(await screen.findByRole("region", { name: "HubSpot stopped working" })).getByRole(
        "button",
        { name: "Reconnect HubSpot" },
      ),
    );
    const drawer = screen.getByRole("dialog", { name: "Reconnect HubSpot" });
    await user.click(within(drawer).getByRole("button", { name: "Connect HubSpot" }));
    fake.land();
    await waitFor(() => expect(statuses()).toContain("Connected."));
    await waitFor(() =>
      expect(
        within(rail()).getByRole("button", { name: /account and settings/ }),
      ).not.toHaveTextContent("Connectors need a look"),
    );
    expect(within(tile("HubSpot")).getByText("Connected")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "HubSpot stopped working" })).toBeNull();
    expect(within(connected()).getByRole("heading", { name: "Connected 3" })).toBeInTheDocument();
  });

  it("the health line's Reconnect opens that app's drawer, and the line goes once it lands", async () => {
    const fake = new FakeConnectors([GOOGLE, HUBSPOT]);
    const lost: HealthAlert = {
      text: "Atlas lost access to your HubSpot",
      detail: "Reconnect it so Atlas can keep reading your deals.",
      others: 0,
      kind: "connection",
      connector: "hubspot",
    };
    const { user } = await openMainWindow({
      sources: {
        ...fake.sources,
        health: async () =>
          fake.connectors.some((c) => c.id === "hubspot" && c.status === "need") ? lost : null,
      },
    });
    const line = await screen.findByRole("status", { name: "Atlas's health" });
    await user.click(within(line).getByRole("button", { name: "Reconnect" }));
    const drawer = await screen.findByRole("dialog", { name: "Reconnect HubSpot" });
    await user.click(within(drawer).getByRole("button", { name: "Connect HubSpot" }));
    fake.land();
    await waitFor(() =>
      expect(screen.queryByRole("status", { name: "Atlas's health" })).toBeNull(),
    );
  });

  it("the health line's × puts that problem away, and it shows again once fixed and lost anew", async () => {
    const fake = new FakeConnectors([GOOGLE, HUBSPOT]);
    let lost: HealthAlert | null = {
      text: "Atlas lost access to your HubSpot",
      detail: "Reconnect it so Atlas can keep reading your deals.",
      others: 0,
      kind: "connection",
      connector: "hubspot",
    };
    const { user } = await openMainWindow({
      sources: { ...fake.sources, health: async () => lost },
    });
    const line = await screen.findByRole("status", { name: "Atlas's health" });
    await user.click(within(line).getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByRole("status", { name: "Atlas's health" })).toBeNull();

    cleanup();
    await openMainWindow({ sources: { ...fake.sources, health: async () => lost } });
    await screen.findByRole("navigation", { name: "Atlas" });
    await act(async () => undefined);
    expect(screen.queryByRole("status", { name: "Atlas's health" })).toBeNull();

    cleanup();
    const was = lost;
    lost = null;
    await openMainWindow({ sources: { ...fake.sources, health: async () => lost } });
    await screen.findByRole("navigation", { name: "Atlas" });
    await act(async () => undefined);
    cleanup();
    lost = was;
    await openMainWindow({ sources: { ...fake.sources, health: async () => lost } });
    expect(await screen.findByRole("status", { name: "Atlas's health" })).toHaveTextContent(
      "Atlas lost access to your HubSpot",
    );
  });

  it("Manage says as whom it reads; email switches account, or disconnects saying what stops", async () => {
    const { user, fake } = await openConnectors();
    await user.click(within(tile("Google")).getByRole("button", { name: "Manage Google" }));
    let drawer = screen.getByRole("dialog", { name: "Google" });
    expect(within(drawer).getByText("Working")).toBeInTheDocument();
    expect(within(drawer).getByText("dana@whitfieldfreight.com")).toBeInTheDocument();
    expect(within(drawer).queryByText(/can't be disconnected/)).toBeNull();

    await user.click(within(drawer).getByRole("button", { name: "Disconnect" }));
    const confirm = screen.getByRole("dialog", { name: "Disconnect Google?" });
    expect(
      within(confirm).getByText(
        "It's your only email: until you connect one again, Atlas can't look for work in your inbox or calendar.",
      ),
    ).toBeInTheDocument();
    await user.click(within(confirm).getByRole("button", { name: "Keep it connected" }));

    drawer = screen.getByRole("dialog", { name: "Google" });
    await user.click(within(drawer).getByRole("button", { name: "Switch account" }));
    expect(fake.calls).toEqual([]);
    await agreeToGoogle(user, drawer);
    expect(statuses()).toContain(
      "Pick the Google account you want Atlas to read. Nothing changes until you do.",
    );
    fake.land("pat@whitfieldfreight.com");
    await waitFor(() => expect(statuses()).toContain("Connected as pat@whitfieldfreight.com."));
    expect(await within(drawer).findByText("pat@whitfieldfreight.com")).toBeInTheDocument();
    expect(fake.calls).toEqual(["switch google"]);
  });

  it("Manage changes how an app connects: a new key, checked before it is kept", async () => {
    const fake = new FakeConnectors([GOOGLE, GONG]);
    fake.keys.set("gong", "gk-new");
    const { user } = await openConnectors(fake);
    await user.click(within(tile("Gong")).getByRole("button", { name: "Manage Gong" }));
    const drawer = screen.getByRole("dialog", { name: "Gong" });
    expect(within(drawer).getByText("Read 9:10 am")).toBeInTheDocument();
    await user.click(within(drawer).getByRole("button", { name: "Change how it connects" }));
    await user.type(within(drawer).getByLabelText("Access key"), "gk-new");
    await user.click(within(drawer).getByRole("button", { name: /^Connect .* with key$/ }));
    await waitFor(() => expect(statuses()).toContain("Gong connected."));
    expect(fake.calls).toEqual(["key gong gk-new"]);
  });

  it("Disconnect asks first, then disconnects immediately with no 30-second wait", async () => {
    const { user, fake } = await openConnectors();
    const disconnect = async () => {
      await user.click(within(tile("Gong")).getByRole("button", { name: "Manage Gong" }));
      await user.click(
        within(screen.getByRole("dialog", { name: "Gong" })).getByRole("button", {
          name: "Disconnect",
        }),
      );
      return screen.getByRole("dialog", { name: "Disconnect Gong?" });
    };

    let confirm = await disconnect();
    expect(
      within(confirm).getByText(
        "Atlas stops reading Gong. Nothing it already read is deleted, and you can connect it again any time.",
      ),
    ).toBeInTheDocument();
    expect(within(confirm).queryByText(/30 seconds/)).toBeNull();
    expect(
      within(confirm).getByText(
        "Its sign-in or key is deleted from Atlas at once; connecting it again means signing in or adding the key again.",
      ),
    ).toBeInTheDocument();
    await user.click(within(confirm).getByRole("button", { name: "Keep it connected" }));
    expect(screen.getByRole("dialog", { name: "Gong" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Close" }));

    confirm = await disconnect();
    await user.click(within(confirm).getByRole("button", { name: "Disconnect" }));
    expect(screen.queryByRole("button", { name: /Undo: Disconnecting/ })).toBeNull();
    await waitFor(() => expect(fake.calls).toEqual(["disconnect gong"]));
    await waitFor(() =>
      expect(within(connected()).queryByRole("article", { name: "Gong" })).toBeNull(),
    );
    await user.click(
      await screen.findByRole("button", {
        name: "Connect again: Gong disconnected. Nothing it already read is deleted",
      }),
    );
    expect(screen.getByRole("dialog", { name: "Connect Gong" })).toBeInTheDocument();
  });

  it("a CRM's CSV goes to Atlas as it is to be read into the Rolodex, leading there", async () => {
    const engine = new FakeEngine();
    engine.rolodex.csvRead = { rows: 9 };
    const { user } = await openConnectors(new FakeConnectors([GOOGLE, SLACK]), {}, engine);
    const ways = await screen.findByRole("region", { name: "Other ways in" });

    await userEvent
      .setup({ applyAccept: false })
      .upload(
        within(ways).getByLabelText("Drop a contacts CSV", { selector: "input" }),
        new File(["notes"], "notes.txt", { type: "text/plain" }),
      );
    expect(statuses()).toContain("notes.txt isn't a CSV. Drop a .csv file here.");

    const text = "First Name,Email,Deal Stage\r\nPriya,priya@acme.com,Contract Sent\r\n";
    await user.upload(
      within(ways).getByLabelText("Drop a contacts CSV", { selector: "input" }),
      new File([text], "hubspot.csv", { type: "text/csv" }),
    );
    const toRolodex = await screen.findByRole("button", {
      name: "Open the Rolodex: hubspot.csv: Atlas is reading 9 rows into your Rolodex: they'll show on its pages once read",
    });
    expect(
      within(within(ways).getByRole("list", { name: "Files you handed Atlas" })).getByText(
        "Atlas is reading 9 rows into your Rolodex: they'll show on its pages once read.",
      ),
    ).toBeInTheDocument();
    expect(within(ways).getByRole("button", { name: "Drop a contacts CSV" })).toHaveTextContent(
      "Atlas is reading 9 rows into your Rolodex",
    );
    expect(engine.rolodex.uploads).toEqual([{ name: "hubspot.csv", text }]);
    await user.click(toRolodex);
    expect(await screen.findByRole("heading", { level: 1, name: "Rolodex" })).toBeInTheDocument();
  });

  it("a CSV Atlas won't read says why in Atlas's words, and one too large never goes", async () => {
    const engine = new FakeEngine();
    engine.rolodex.csvRefusal =
      "Atlas found no email or name column in it, so it can't tell who each row is (its columns: Deal, Amount). Name one column Email or Name and drop it again.";
    const { user } = await openConnectors(new FakeConnectors([GOOGLE]), {}, engine);
    const drop = await screen.findByLabelText("Drop a contacts CSV", { selector: "input" });

    await user.upload(drop, new File(["Deal,Amount\r\n"], "deals.csv", { type: "text/csv" }));
    await waitFor(() =>
      expect(statuses()).toContain(`deals.csv: ${engine.rolodex.csvRefusal ?? ""}`),
    );

    const big = new File(["Email\r\n".padEnd(5_400_000, "x")], "everyone.csv", {
      type: "text/csv",
    });
    await user.upload(drop, big);
    expect(statuses()).toContain("everyone.csv is 5.1 MB; Atlas reads up to 5 MB here.");
    expect(engine.rolodex.uploads.map((u) => u.name)).toEqual(["deals.csv"]);
  });

  it("a CSV with no rows says so", async () => {
    const engine = new FakeEngine();
    engine.rolodex.csvRead = { rows: 0 };
    const { user } = await openConnectors(new FakeConnectors([GOOGLE]), {}, engine);
    const drop = await screen.findByLabelText("Drop a contacts CSV", { selector: "input" });
    await user.upload(drop, new File(["Email\r\n"], "empty.csv", { type: "text/csv" }));
    await waitFor(() =>
      expect(statuses()).toContain("empty.csv: It has no rows under its header."),
    );
  });

  it("the files handed in stay listed while the window is open, through a connect and a visit away", async () => {
    const fake = new FakeConnectors([GOOGLE, SLACK]);
    const engine = new FakeEngine();
    engine.rolodex.csvRead = { rows: 1 };
    const { user } = await openConnectors(fake, {}, engine);
    await user.upload(
      await screen.findByLabelText("Drop a contacts CSV", { selector: "input" }),
      new File(["email\na@b.co"], "export.csv", { type: "text/csv" }),
    );
    const handed = () => screen.findByRole("list", { name: "Files you handed Atlas" });
    expect(await handed()).toHaveTextContent("export.csv");

    await user.click(
      within(screen.getByRole("article", { name: "Slack" })).getByRole("button", {
        name: "Connect Slack",
      }),
    );
    await user.click(screen.getByRole("button", { name: "Connect Slack" }));
    fake.land();
    await waitFor(() => expect(statuses()).toContain("Connected."));
    expect(await handed()).toHaveTextContent("export.csv");

    await railTo(user, "Home");
    await railTo(user, /^Connectors/);
    expect(await handed()).toHaveTextContent("Atlas is reading 1 row into your Rolodex");
  });

  it("an Atlas that takes no files directly shows no Other ways in", async () => {
    const fake = new FakeConnectors([GOOGLE, SLACK]);
    fake.takesFiles = false;
    await openConnectors(fake);
    await screen.findByRole("region", { name: "Add an app" });
    expect(screen.queryByRole("region", { name: "Other ways in" })).toBeNull();
  });

  it("with nothing connected, Connected isn't drawn and Other ways in still appears", async () => {
    await openConnectors(new FakeConnectors([SLACK]));
    await screen.findByRole("region", { name: "Add an app" });
    expect(screen.queryByText(/Nothing is connected yet/)).toBeNull();
    expect(screen.queryByRole("region", { name: "Connected" })).toBeNull();
    expect(screen.getByRole("region", { name: "Other ways in" })).toBeInTheDocument();
  });

  it("a link to a connected app opens its Manage", async () => {
    const fake = new FakeConnectors([GOOGLE, GONG]);
    const lost: HealthAlert = {
      text: "Atlas lost access to your Gong",
      detail: "Reconnect it.",
      others: 0,
      kind: "connection",
      connector: "gong",
    };
    const { user } = await openMainWindow({
      sources: { ...fake.sources, health: async () => lost },
    });
    const line = await screen.findByRole("status", { name: "Atlas's health" });
    await user.click(within(line).getByRole("button", { name: "Reconnect" }));
    expect(await screen.findByRole("dialog", { name: "Gong" })).toBeInTheDocument();
  });
});

it("shows event setup separately from a connected account", async () => {
  const engine = new FakeEngine();
  engine.handlers["source.list"] = (_params, { answer }) =>
    answer({
      catalogue: [],
      connections: [
        {
          connection_id: "google",
          provider: "google",
          product: "Gmail",
          state: "needs_setup",
          reason: "Mail observation needs its product permission.",
          pending: 0,
        },
      ],
    });
  const { user } = await openConnectors(new FakeConnectors([GOOGLE]), {}, engine);
  await user.click(await screen.findByRole("button", { name: "Manage Google" }));
  const drawer = within(screen.getByRole("dialog", { name: "Google" }));
  expect(
    await drawer.findByText("Mail observation needs its product permission."),
  ).toBeInTheDocument();
  expect(drawer.getByText("Gmail · Needs setup")).toBeInTheDocument();
});

it("a failed read of an app's monitoring waits for Try again rather than a timer", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(NOW);
  const engine = new FakeEngine();
  engine.handlers["source.list"] = (_params, { refuse }) =>
    refuse({ code: -32603, message: "Temporary read failure." });
  const { user } = await openConnectors(new FakeConnectors([GOOGLE]), {}, engine);
  await user.click(await screen.findByRole("button", { name: "Manage Google" }));
  const drawer = within(screen.getByRole("dialog", { name: "Google" }));
  const failed = (await drawer.findByText(/Atlas couldn.t read the monitoring/)).closest("p");
  if (!failed) throw new Error("The failure has no line of its own");
  const asked = () => engine.calls.filter((method) => method === "source.list").length;
  const before = asked();

  await act(() => vi.advanceTimersByTimeAsync(40_000));
  expect(asked()).toBe(before);

  engine.handlers["source.list"] = (_params, { answer }) =>
    answer({
      catalogue: [],
      connections: [
        {
          connection_id: "google",
          provider: "google",
          product: "Gmail",
          state: "monitoring",
          reason: "Atlas reads new mail as it comes.",
          pending: 0,
        },
      ],
    });
  await user.click(within(failed).getByRole("button", { name: "Try again" }));
  expect(await drawer.findByText("Gmail · Monitoring")).toBeInTheDocument();
});

// The line counts what is connected and what needs the user; each lost app says what
// stopped on its own banner, the engine's words its title.
describe("the banners for a lost connection", () => {
  it("shows a banner saying what Atlas can't read until it is reconnected", async () => {
    await openConnectors();
    const banner = await screen.findByRole("region", { name: "HubSpot stopped working" });
    expect(screen.getByRole("list", { name: "At a glance" })).toHaveTextContent("3 connected");
    expect(banner).toHaveTextContent(
      "HubSpot stopped working. Atlas can't read contacts, companies, deals until you reconnect it.",
    );
    expect(banner.querySelector("b")).toHaveTextContent("HubSpot");
    expect(banner).toHaveAttribute("title", "HubSpot stopped accepting Atlas's sign-in on Oct 7.");
  });

  it("with two, gives each its banner, the first's key the black one", async () => {
    await openConnectors(
      new FakeConnectors([GOOGLE, GONG, HUBSPOT, { ...SLACK, status: "need", reads: "channels" }]),
    );
    await screen.findByRole("region", { name: "HubSpot stopped working" });
    expect(screen.getByRole("list", { name: "At a glance" })).toHaveTextContent("4 connected");
    expect(
      within(screen.getByRole("region", { name: "HubSpot stopped working" })).getByRole("button", {
        name: "Reconnect HubSpot",
      }),
    ).toHaveAttribute("data-variant", "primary");
    expect(
      within(screen.getByRole("region", { name: "Slack stopped working" })).getByRole("button", {
        name: "Reconnect Slack",
      }),
    ).toHaveAttribute("data-variant", "quiet");
  });

  it("a lost card says it needs reconnecting once, its description only what Atlas can't read", async () => {
    const lost = {
      ...SLACK,
      status: "need" as const,
      reads: "channels",
      issue: { note: "needs reconnecting" },
    };
    await openConnectors(new FakeConnectors([GOOGLE, lost]));
    const card = await within(await screen.findByRole("region", { name: "Connected" })).findByRole(
      "article",
      { name: "Slack, needs you" },
    );
    expect(card.textContent?.match(/needs reconnecting/gi)).toHaveLength(1);
    expect(card).toHaveAccessibleDescription("Atlas can't read channels until you reconnect it.");
  });

  it("shows structured sign-out reason and Google Security Checkup link in banner and Manage", async () => {
    const checkup = "https://myaccount.google.com/security-checkup";
    const lostGoogle = connector({
      ...GOOGLE,
      status: "need",
      signOut: { reason: "revoked", helpUrl: checkup },
    });
    const { user, computer } = await openConnectors(new FakeConnectors([lostGoogle, GONG]));

    const banner = await screen.findByRole("region", { name: "Google stopped working" });
    expect(banner).toHaveTextContent(
      "Google revoked Atlas's sign-in. Reconnect to restore access.",
    );
    await user.click(within(banner).getByRole("button", { name: "Open Google Security Checkup" }));
    expect(computer.linksOpened).toEqual([checkup]);

    await user.click(
      within(tile("Google, needs you")).getByRole("button", { name: "Manage Google" }),
    );
    const drawer = screen.getByRole("dialog", { name: "Google" });
    expect(within(drawer).getByRole("alert")).toHaveTextContent(
      "Google revoked Atlas's sign-in. Reconnect to restore access.",
    );
    await user.click(within(drawer).getByRole("button", { name: "Open Google Security Checkup" }));
    expect(computer.linksOpened).toEqual([checkup, checkup]);
  });

  it("shows blocked products as needs setup on the card and opens Manage with Grant access", async () => {
    const partialGoogle = connector({
      ...GOOGLE,
      products: ["Gmail"],
      blockedProducts: ["Calendar", "Drive"],
    });
    const { user } = await openConnectors(new FakeConnectors([partialGoogle]));

    const card = tile("Google, needs setup");
    expect(within(card).getByText("Calendar, Drive not granted")).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "At a glance" })).toHaveTextContent("1 needs setup");
    await user.click(within(card).getByRole("button", { name: "Grant access for Google" }));
    const drawer = screen.getByRole("dialog", { name: "Google" });
    expect(within(drawer).getByRole("status")).toHaveTextContent(
      "Not granted on last sign-in: Calendar, Drive. An admin policy or consent screen may be blocking them. Reconnect to ask again.",
    );
  });

  it("orders lost cards before setup cards before ready cards and diagnoses each gap", async () => {
    const expiredSlack = connector({
      id: "slack-1",
      connector: "slack",
      name: "Slack",
      shelf: "chat",
      status: "need",
      signOut: { reason: "expired", helpUrl: null },
    });
    const githubEmpty = connector({
      id: "github-1",
      connector: "github",
      name: "GitHub",
      shelf: "code",
      status: "on",
      account: "octocat",
      selectedRepositories: 0,
    });
    const unansweredKey = connector({
      id: "instantly-1",
      connector: "instantly",
      name: "Instantly",
      shelf: "outreach",
      status: "on",
      account: "Acme",
      connect: {
        kind: "key",
        fields: [{ id: "key", label: "API key", secret: true }],
        asks: [
          {
            id: "crm_recording",
            label: "Record in CRM?",
            choices: [
              { value: "yes", label: "Yes" },
              { value: "no", label: "No" },
            ],
          },
        ],
      },
      answers: {},
    });
    const engine = new FakeEngine();
    engine.handlers["mcp.list"] = (_, { answer }) =>
      answer({
        connections: [
          {
            id: "mcp-vercel",
            name: "Vercel",
            url: "https://mcp.vercel.com",
            auth: "oauth",
            state: "connected",
            problem: null,
            generation: 1,
            revision: 1,
            checked_at: 0,
            tools: [
              {
                name: "deploy",
                description: "Deploy",
                input_schema: {},
                digest: "a",
                enabled: false,
              },
            ],
          },
        ],
      });

    await openConnectors(
      new FakeConnectors([GOOGLE, githubEmpty, unansweredKey, expiredSlack]),
      {},
      engine,
    );

    await waitFor(() =>
      expect(
        within(connected())
          .getAllByRole("article")
          .map((a) => a.getAttribute("aria-label")),
      ).toEqual([
        "Slack, needs you",
        "GitHub, needs setup",
        "Instantly, needs setup",
        "Vercel, needs setup",
        "Google",
      ]),
    );

    expect(within(tile("Slack, needs you")).getByText("Sign-in expired")).toBeInTheDocument();
    expect(
      within(tile("GitHub, needs setup")).getByText("No repositories selected"),
    ).toBeInTheDocument();
    expect(
      within(tile("GitHub, needs setup")).getByRole("button", { name: "Add repos for GitHub" }),
    ).toBeInTheDocument();
    expect(
      within(tile("Instantly, needs setup")).getByRole("button", {
        name: "Finish setup for Instantly",
      }),
    ).toBeInTheDocument();
    expect(within(tile("Vercel, needs setup")).getByText("No tools enabled")).toBeInTheDocument();
    expect(
      within(tile("Vercel, needs setup")).getByRole("button", {
        name: "Enable tools for Vercel",
      }),
    ).toBeInTheDocument();

    const glance = screen.getByRole("list", { name: "At a glance" });
    expect(glance).toHaveTextContent("5 connected");
    expect(glance).toHaveTextContent("1 needs you");
    expect(glance).toHaveTextContent("3 needs setup");
  });
});
