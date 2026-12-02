// Connectors, adding apps (old Atlas views/atlas/ConnectorsScreen.tsx, ConnectorsSheet.tsx,
// ConnectorsPanels*.tsx): at the foot of the rail, what Atlas can reach by kind on Add an app, found
// by a word, each Connect opening a drawer that says what Atlas will read, may draft and never
// does before the rep signs in or pastes a key. The Calendar and the built-in routines lead here.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Routine } from "../../src/renderer/api/routines";
import { connector, FakeConnectors, SHELVES } from "./fake-connectors";
import { FakeMeetings } from "./fake-meetings";
import { FakeRoutines } from "./fake-routines";
import { openMainWindow, railTo, statuses, pickKind, shownKind } from "./open-main-window";

const GOOGLE = connector({
  id: "google",
  name: "Google",
  shelf: "mail_and_calendar",
  what: "Inbox triage, drafts, calendar prep.",
  reads: "Gmail, Calendar, Drive, Docs, Sheets, Contacts",
  mayDraft: "Replies and invites",
});
const MICROSOFT = connector({
  id: "microsoft",
  name: "Microsoft 365",
  shelf: "mail_and_calendar",
  status: "unavailable",
  note: "Not switched on for this Atlas yet.",
});
const SLACK = connector({
  id: "slack",
  name: "Slack",
  shelf: "docs",
  reads: "only the channels you pick",
});
const GONG = connector({ id: "gong", name: "Gong", shelf: "meetings", status: "on" });
const HUBSPOT = connector({
  id: "hubspot",
  name: "HubSpot",
  shelf: "crm",
  reads: "contacts, companies, deals, activity",
  connect: { kind: "key", fields: [{ id: "token", label: "Private app token", secret: true }] },
});

async function openConnectors(
  fake = new FakeConnectors([GOOGLE, MICROSOFT, SLACK, GONG, HUBSPOT], SHELVES),
  more = {},
) {
  const page = await openMainWindow({ sources: { ...fake.sources, ...more } });
  await railTo(page.user, /^Connectors/);
  await screen.findByRole("heading", { level: 1, name: "Connectors" });
  return { ...page, fake };
}

const tile = (name: string) => screen.getByRole("article", { name }) as HTMLElement;

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 9, 9, 9, 30));
});
afterEach(() => vi.useRealTimers());

describe("Connectors: adding apps", () => {
  it("sits at the foot of the rail, and says what is connected and what there is to add", async () => {
    await openConnectors();
    // The line says it; no counts above it say it again (round 8). Connected and Add an app are
    // both on the page (ESO-429).
    expect(await screen.findByText("1 connected. Nothing needs you.")).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "At a glance" })).toBeNull();
    expect(screen.getByRole("region", { name: "Connected" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Add an app" })).toBeInTheDocument();
  });

  it("a tile with no logo wears its first letter, never two letters guessed from its name", async () => {
    const apollo = connector({ id: "apollo", name: "Apollo", shelf: "mail_and_calendar" });
    await openConnectors(new FakeConnectors([GOOGLE, apollo], SHELVES));
    const mark = await screen.findByRole("article", { name: "Apollo" });
    expect(mark).not.toHaveTextContent(/\bAP\b/);
    expect(mark.querySelector("[data-letter-mark]")).toHaveTextContent(/^A$/);
    // A tile with a logo keeps it: no letter.
    expect(tile("Google")).not.toHaveTextContent(/\bGO\b/);
    expect(tile("Google").querySelector("[data-letter-mark]")).toBeNull();
  });

  it("shelves what Atlas can connect by kind; a switched-off app shows only to a search, saying why", async () => {
    const { user } = await openConnectors();
    // The kinds are section keys always in sight (ESO-429), All first. Each counts what can be
    // connected now: Microsoft 365, switched off, is in no count and has no tile (ESO-530).
    expect(await shownKind()).toBe("All");
    expect(
      within(screen.getByRole("tablist", { name: "Sections" }))
        .getAllByRole("tab")
        .map((key) => key.textContent),
    ).toEqual(["All", "Communication 1", "Sales 1", "Productivity 1"]);
    expect(within(tile("Google")).getByText("Inbox triage, drafts, calendar prep.")).toBeVisible();
    expect(within(tile("Google")).getByRole("button", { name: "Connect Google" })).toBeEnabled();
    expect(screen.queryByRole("article", { name: "Microsoft 365" })).toBeNull();

    const search = screen.getByRole("searchbox", { name: "Search connectors" });
    await user.type(search, "microsoft");
    expect(
      within(tile("Microsoft 365")).getByText("Not switched on for this Atlas yet."),
    ).toBeVisible();
    expect(within(tile("Microsoft 365")).queryByRole("button")).toBeNull();
    await user.clear(search);
    await waitFor(() =>
      expect(screen.queryByRole("article", { name: "Microsoft 365" })).toBeNull(),
    );

    await pickKind(user, "Sales 1");
    expect(within(tile("HubSpot")).getByRole("button", { name: "Connect HubSpot" })).toBeVisible();
    expect(screen.queryByRole("article", { name: "Google" })).toBeNull();
  });

  it("a search finds a switched-off app in a section with nothing to connect", async () => {
    const lark = connector({
      id: "lark",
      name: "Lark",
      shelf: "engineering",
      status: "unavailable",
      note: "Lark is switched off. It isn't available to connect yet.",
    });
    const { user } = await openConnectors(new FakeConnectors([GOOGLE, lark], SHELVES));
    // Engineering holds nothing to connect, so it is no section key and draws no tile.
    expect(
      within(await screen.findByRole("tablist", { name: "Sections" }))
        .getAllByRole("tab")
        .map((key) => key.textContent),
    ).toEqual(["All", "Communication 1"]);
    expect(screen.queryByRole("article", { name: "Lark" })).toBeNull();

    await user.type(screen.getByRole("searchbox", { name: "Search connectors" }), "lark");

    expect(screen.getByText("1 app to add matches “lark”, across every section.")).toBeVisible();
    expect(screen.getByRole("heading", { level: 3, name: "Engineering" })).toBeVisible();
    expect(
      within(tile("Lark")).getByText("Lark is switched off. It isn't available to connect yet."),
    ).toBeVisible();
    expect(within(tile("Lark")).queryByRole("button")).toBeNull();
  });

  it("with nothing connected and only switched-off apps, Add an app doesn't say everything is connected", async () => {
    await openConnectors(new FakeConnectors([MICROSOFT], SHELVES));
    const add = await screen.findByRole("region", { name: "Add an app" });
    expect(within(add).getByText("Atlas lists nothing to connect yet.")).toBeVisible();
    expect(screen.queryByText("Everything Atlas can read is connected.")).toBeNull();
  });

  it("with nothing left to connect, Add an app says so and still finds a switched-off app", async () => {
    const { user } = await openConnectors(new FakeConnectors([GONG, MICROSOFT], SHELVES));
    expect(await screen.findByText("Everything Atlas can read is connected.")).toBeVisible();
    expect(screen.queryByRole("tablist", { name: "Sections" })).toBeNull();

    await user.type(screen.getByRole("searchbox", { name: "Search connectors" }), "microsoft");

    expect(
      within(tile("Microsoft 365")).getByText("Not switched on for this Atlas yet."),
    ).toBeVisible();
  });

  it("a word finds a tool on any shelf, and says which", async () => {
    const { user } = await openConnectors();
    // R50: three words in every state; the tiles name the apps.
    expect(screen.getByRole("searchbox", { name: "Search connectors" })).toHaveAttribute(
      "placeholder",
      "Find an app",
    );
    await user.type(await screen.findByRole("searchbox", { name: "Search connectors" }), "hub");
    expect(
      screen.getByText("1 app to add matches “hub”, across every section."),
    ).toBeInTheDocument();
    expect(within(tile("HubSpot")).queryByText("Sales")).toBeNull();
    await user.clear(screen.getByRole("searchbox", { name: "Search connectors" }));
    await user.type(screen.getByRole("searchbox", { name: "Search connectors" }), "zebra");
    // One line (R29): the search's own words, no hint under it; the box's placeholder names
    // tools this search can find.
    expect(screen.getByRole("heading", { name: "No app called “zebra”." })).toBeInTheDocument();
    expect(screen.queryByText(/^Try a tool's name/)).toBeNull();
  });

  it("a search that finds nothing connected suggests tools that are connected", async () => {
    const { user } = await openConnectors();
    await user.type(await screen.findByRole("searchbox", { name: "Search connectors" }), "zebra");
    expect(screen.getByRole("heading", { name: "No app called “zebra”." })).toBeInTheDocument();
    expect(screen.queryByText(/HubSpot or Stripe/)).toBeNull();
  });

  it("Connect says what Atlas reads, may draft and never does, then signs in in the browser", async () => {
    const { user, fake } = await openConnectors();
    await user.click(
      await within(await screen.findByRole("region", { name: "Add an app" })).findByRole("button", {
        name: "Connect Google",
      }),
    );
    const drawer = screen.getByRole("dialog", { name: "Connect Google" });
    expect(within(drawer).getByText("Inbox triage, drafts, calendar prep.")).toBeVisible();
    expect(
      within(drawer).getByText("Gmail, Calendar, Drive, Docs, Sheets, Contacts"),
    ).toBeVisible();
    expect(within(drawer).getByText("Replies and invites")).toBeVisible();
    // The floor, which no rule lifts; a send the user asked for may go without a card now.
    expect(
      within(drawer).getByText(
        "Before it pays or buys, deletes for good, changes who has access, launches a campaign, or sends to more than 10 people or with an attachment or a link to a private file",
      ),
    ).toBeVisible();
    expect(within(drawer).queryByText(/Sends, pays, deletes/)).toBeNull();
    expect(
      within(drawer).getByText(
        "You can disconnect any time. Atlas then stops reading it; nothing it already read is deleted.",
      ),
    ).toBeVisible();

    await user.click(within(drawer).getByRole("button", { name: "Connect Google" }));
    expect(
      within(drawer).getByText(
        /Finish signing in in your browser\. Atlas opened Google in a new tab/,
      ),
    ).toBeInTheDocument();
    fake.land("dana@whitfieldfreight.com");
    await waitFor(() => expect(statuses()).toContain("Connected as dana@whitfieldfreight.com."));
    expect(screen.queryByRole("dialog", { name: "Connect Google" })).toBeNull();
    expect(fake.calls).toEqual(["sign in google"]);
    await waitFor(() =>
      expect(screen.getByText("2 connected. Nothing needs you.")).toBeInTheDocument(),
    );
  });

  it("Microsoft keeps the right-side capability drawer and uses Connect for its action", async () => {
    const microsoft = connector({
      id: "microsoft",
      name: "Microsoft 365",
      shelf: "mail_and_calendar",
      what: "Outlook, Calendar, OneDrive, Teams",
      reads: "Outlook, Calendar, OneDrive, Contacts, To Do, OneNote and Teams",
      mayDraft: "Emails and invites",
    });
    const { user, fake } = await openConnectors(new FakeConnectors([microsoft], SHELVES));
    await user.click(screen.getByRole("button", { name: "Connect Microsoft 365" }));
    const drawer = screen.getByRole("dialog", { name: "Connect Microsoft 365" });
    expect(within(drawer).getByText("Outlook, Calendar, OneDrive, Teams")).toBeVisible();
    expect(within(drawer).getByText("Emails and invites")).toBeVisible();
    expect(within(drawer).queryByRole("button", { name: /Sign in with/ })).toBeNull();
    const connect = within(drawer).getByRole("button", { name: "Connect Microsoft 365" });
    expect(connect).toHaveTextContent(/^Connect$/);
    await user.click(connect);
    expect(fake.calls).toEqual(["sign in microsoft"]);
  });

  it("a pasted key is checked before it is kept, and a refusal says why in the drawer", async () => {
    const fake = new FakeConnectors([GOOGLE, HUBSPOT], SHELVES);
    fake.keys.set("hubspot", "pat-na1-1234");
    const { user } = await openConnectors(fake);
    await pickKind(user, "Sales 1");
    await user.click(screen.getByRole("button", { name: "Connect HubSpot" }));
    const drawer = screen.getByRole("dialog", { name: "Connect HubSpot" });
    const field = within(drawer).getByLabelText("Private app token");
    await user.type(field, "wrong");
    await user.click(within(drawer).getByRole("button", { name: /^Connect .* with key$/ }));
    expect(await within(drawer).findByRole("alert")).toHaveTextContent(
      "That key wasn't accepted. Check it was copied whole, then try again.",
    );
    await user.clear(field);
    await user.type(field, "pat-na1-1234");
    await user.click(within(drawer).getByRole("button", { name: /^Connect .* with key$/ }));
    await waitFor(() => expect(statuses()).toContain("HubSpot connected."));
    expect(fake.calls).toEqual(["key hubspot wrong", "key hubspot pat-na1-1234"]);
  });

  it("with nothing connected, the line starts with email, whichever tile comes first", async () => {
    const { user } = await openConnectors(
      new FakeConnectors(
        [
          connector({ id: "calendly", name: "Calendly", shelf: "mail_and_calendar" }),
          HUBSPOT,
          GOOGLE,
          SLACK,
        ],
        SHELVES,
      ),
    );
    expect(
      await screen.findByText(
        "Nothing is connected yet. Start with your email: Atlas reads it, and sends or drafts what you ask.",
      ),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Connect" }));
    expect(screen.getByRole("dialog", { name: "Connect Google" })).toBeInTheDocument();
  });

  it("with no email to connect, the line doesn't promise one", async () => {
    await openConnectors(
      new FakeConnectors(
        [
          connector({ id: "calendly", name: "Calendly", shelf: "mail_and_calendar" }),
          HUBSPOT,
          SLACK,
        ],
        SHELVES,
      ),
    );
    expect(
      await screen.findByText(
        "Nothing is connected yet. Add the apps you sell with below: Atlas reads them, and drafts what you ask.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Connect" })).toBeNull();
  });

  it("a connector that stopped is said first, and Reconnect opens its drawer", async () => {
    const stopped = {
      ...GOOGLE,
      status: "need" as const,
      note: "stopped accepting Atlas's sign-in on Oct 7",
    };
    const { user, fake } = await openConnectors(new FakeConnectors([stopped, GONG], SHELVES));
    // The line counts it; its banner says what stopped, the engine's own words its title (R78).
    expect(await screen.findByText("2 connected, and 1 needs you.")).toBeInTheDocument();
    const banner = screen.getByRole("region", { name: "Google stopped working" });
    expect(banner).toHaveTextContent(/Google stopped working\. Atlas can't read Gmail/);
    expect(banner).toHaveAttribute("title", "Google stopped accepting Atlas's sign-in on Oct 7.");
    await user.click(within(banner).getByRole("button", { name: "Reconnect Google" }));
    const drawer = screen.getByRole("dialog", { name: "Reconnect Google" });
    expect(within(drawer).getByText(/^Stopped accepting Atlas's sign-in on Oct 7\./)).toBeVisible();
    await user.click(within(drawer).getByRole("button", { name: "Connect Google" }));
    fake.land();
    await waitFor(() => expect(statuses()).toContain("Connected."));
    expect(await screen.findByText("2 connected. Nothing needs you.")).toBeInTheDocument();
  });

  it("says when Atlas can't reach the connectors, with Try again", async () => {
    const fake = new FakeConnectors([GOOGLE, GONG], SHELVES);
    fake.failing = true;
    const { user } = await openConnectors(fake);
    // Said once, where the tiles would be (R29).
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Atlas couldn't read your connectors. Nothing was changed.",
    );
    fake.failing = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("1 connected. Nothing needs you.")).toBeInTheDocument();
  });

  it("the Calendar with no calendar connected leads here", async () => {
    const meetings = new FakeMeetings([]);
    meetings.calendar = "off";
    const { user } = await openMainWindow({
      sources: { ...meetings.sources, ...new FakeConnectors([GOOGLE], SHELVES).sources },
    });
    await railTo(user, "Calendar");
    await user.click(await screen.findByRole("button", { name: "Connect" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Connectors" }),
    ).toBeInTheDocument();
  });

  it("a built-in routine that waits on a tool offers Connect, opening on that tool's shelf", async () => {
    const waiting: Routine = {
      id: "deal-watch",
      name: "Deal watch",
      does: "Watches your deals.",
      cadence: "nightly",
      builtIn: true,
      on: true,
      next: null,
      running: false,
      hasRuns: true,
      runs: [
        {
          at: new Date(2026, 9, 9, 3, 30).toISOString(),
          status: "skipped",
          skipped: "waitsOnTool",
          tool: "a CRM",
          shelf: "crm",
        },
      ],
    };
    const routines = new FakeRoutines([waiting]);
    const { user } = await openMainWindow({
      sources: { ...routines.sources, ...new FakeConnectors([GOOGLE, HUBSPOT], SHELVES).sources },
    });
    await railTo(user, "Routines");
    // Atlas's own routines are rows at the foot; one waiting on a tool opens where its Connect is.
    await user.click(await screen.findByRole("button", { name: /^Deal watch/ }));
    await user.click(
      within(screen.getByRole("dialog", { name: "Built-in routines" })).getByRole("button", {
        name: "Connect",
      }),
    );
    expect(
      await screen.findByRole("heading", { level: 1, name: "Connectors" }),
    ).toBeInTheDocument();
    expect(await shownKind()).toBe("Sales 1");
    expect(within(tile("HubSpot")).getByRole("button", { name: "Connect HubSpot" })).toBeVisible();
  });
});
