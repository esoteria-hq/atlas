// What Atlas reaches without a sign-in (browsing through this Mac, the Obsidian vault, a public
// research source and the RSS and Atom feeds) opens the same Manage panel every other connector
// does: the head with the mark, name and status; What Atlas can do; its own settings in their
// group; What Atlas reads; and its foot. Each one's own settings still work from it.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { FakeComputer } from "./fake-grants";
import { openMainWindow, pickKind, railTo } from "./open-main-window";

const group = (panel: HTMLElement, name: string) => within(panel).getByRole("region", { name });

/** The panel's head: its name and status under it. */
function head(panel: HTMLElement): HTMLElement {
  const title = within(panel).getByRole("heading", { level: 2 });
  if (!title.parentElement) throw new Error("The panel's title has no head around it.");
  return title.parentElement;
}

async function openResearch(engine: FakeEngine) {
  engine.servePublicResearch();
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Connectors/);
  await pickKind(page.user, /^Research/);
  return page;
}

describe("a public research source's Manage panel", () => {
  it("off, says so in its head, what Atlas can do, and Turn on as its key", async () => {
    const engine = new FakeEngine();
    const { user } = await openResearch(engine);

    await user.click(await screen.findByRole("button", { name: "Connect Hacker News" }));
    const panel = await screen.findByRole("dialog", { name: "Hacker News" });
    expect(within(head(panel)).getByText("Off")).toBeInTheDocument();
    expect(group(panel, "What Atlas can do")).toHaveTextContent("Public stories and comments");
    expect(group(panel, "What Atlas reads")).toHaveTextContent("StatusOff");
    expect(within(panel).getByRole("button", { name: "Turn on Hacker News" })).toHaveAttribute(
      "data-variant",
      "primary",
    );
  });

  it("on, reads in its head, and Turn off is an ordinary key", async () => {
    const engine = new FakeEngine();
    engine.servePublicResearch();
    const hackerNews = engine.researchSources[0];
    if (hackerNews) hackerNews.enabled = true;
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Connectors/);

    const card = within(await screen.findByRole("region", { name: "Connected" })).getByRole(
      "article",
      { name: /^Hacker News/ },
    );
    await user.click(within(card).getByRole("button", { name: "Manage Hacker News" }));
    const panel = await screen.findByRole("dialog", { name: "Hacker News" });
    expect(within(head(panel)).getByText("Reading")).toBeInTheDocument();
    expect(group(panel, "What Atlas reads")).toHaveTextContent("StatusWorking");
    const off = within(panel).getByRole("button", { name: "Turn off Hacker News" });
    expect(off).toHaveAttribute("data-variant", "quiet");
    await user.click(off);
    await waitFor(() => expect(engine.researchSources[0]?.enabled).toBe(false));
  });
});

describe("the RSS and Atom feeds' Manage panel", () => {
  it("lists the feeds in their own group, adds one there and removes it", async () => {
    const engine = new FakeEngine();
    engine.publicFeeds = [
      { id: "feed-1", name: "Launches", url: "https://publisher.example/feed", observed_at: null },
    ];
    const { user } = await openResearch(engine);

    await user.click(await screen.findByRole("button", { name: /^Manage RSS and Atom feeds/ }));
    const panel = await screen.findByRole("dialog", { name: "RSS and Atom feeds" });
    expect(within(head(panel)).getByText("Reading")).toBeInTheDocument();
    expect(group(panel, "What Atlas can do")).toHaveTextContent("runtime allowance applies");
    const feeds = group(panel, "Your feeds");
    expect(within(feeds).getByText("Launches")).toBeInTheDocument();

    await user.type(within(feeds).getByLabelText("Feed name"), "Pricing");
    await user.type(
      within(feeds).getByLabelText("Public HTTPS feed address"),
      "https://publisher.example/pricing",
    );
    await user.click(within(feeds).getByRole("button", { name: "Add feed" }));
    expect(await within(feeds).findByText("Pricing")).toBeInTheDocument();

    await user.click(within(feeds).getByRole("button", { name: "Remove Launches feed" }));
    await waitFor(() => expect(within(feeds).queryByText("Launches")).toBeNull());
    expect(engine.publicFeeds.map((feed) => feed.name)).toEqual(["Pricing"]);
  });

  it("with no cloud computer to read them, its head says what it waits for", async () => {
    const engine = new FakeEngine();
    engine.feedsAvailable = false;
    const { user } = await openResearch(engine);

    await user.click(await screen.findByRole("button", { name: "Connect RSS and Atom feeds" }));
    const panel = await screen.findByRole("dialog", { name: "RSS and Atom feeds" });
    expect(head(panel)).toHaveTextContent("Waits for the cloud computer");
    expect(group(panel, "What Atlas reads")).toHaveTextContent(
      "StatusWaits for the cloud computer",
    );
    expect(within(panel).queryByText("Working")).toBeNull();
  });
});

describe("Obsidian's Manage panel", () => {
  function vault() {
    let connected = true;
    const state = () => ({ connected, vault: "/notes/Sales", problem: null });
    const connect = vi.fn(async () => state());
    const disconnect = vi.fn(async () => {
      connected = false;
      return state();
    });
    return { obsidian: { read: async () => state(), connect, disconnect }, connect, disconnect };
  }

  it("shows the vault folder in its group with Change vault, and Disconnect asks first", async () => {
    const { obsidian, connect, disconnect } = vault();
    const { user } = await openMainWindow({ platform: "darwin", bridge: { obsidian } });
    await railTo(user, /^Connectors/);

    const card = within(await screen.findByRole("region", { name: "Connected" })).getByRole(
      "article",
      { name: /^Obsidian/ },
    );
    await user.click(within(card).getByRole("button", { name: "Manage Obsidian" }));
    const panel = () => screen.getByRole("dialog", { name: "Obsidian" });
    expect(within(head(panel())).getByText("Reading")).toBeInTheDocument();
    expect(group(panel(), "What Atlas can do")).toHaveTextContent("looks up and edits notes");
    const folder = group(panel(), "Vault");
    expect(folder).toHaveTextContent("/notes/Sales");
    await user.click(within(folder).getByRole("button", { name: "Change vault" }));
    expect(connect).toHaveBeenCalledOnce();

    const off = within(panel()).getByRole("button", { name: "Disconnect" });
    expect(off).toHaveAttribute("data-variant", "sever");
    await user.click(off);
    await user.click(
      within(screen.getByRole("dialog", { name: "Disconnect Obsidian?" })).getByRole("button", {
        name: "Keep it connected",
      }),
    );
    expect(disconnect).not.toHaveBeenCalled();
    await user.click(within(panel()).getByRole("button", { name: "Disconnect" }));
    await user.click(
      within(screen.getByRole("dialog", { name: "Disconnect Obsidian?" })).getByRole("button", {
        name: "Disconnect",
      }),
    );
    expect(disconnect).toHaveBeenCalledOnce();
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });
});

describe("browsing through this Mac's Manage panel", () => {
  it("says what Atlas can do, and its switch and what the user lends sit in their own group", async () => {
    const computer = new FakeComputer();
    computer.macRoute = true;
    computer.allowAll();
    const { user } = await openMainWindow({ computer, platform: "darwin" });
    await railTo(user, /^Connectors/);

    await user.click(
      await screen.findByRole("button", { name: "Manage Browsing through this Mac" }),
    );
    const panel = await screen.findByRole("dialog", { name: "Browsing through this Mac" });
    expect(within(head(panel)).getByText("On")).toBeInTheDocument();
    expect(group(panel, "What Atlas can do")).toHaveTextContent(
      "reaches websites through this Mac's internet connection",
    );
    const browsing = group(panel, "Browsing");
    expect(browsing).toHaveTextContent("Sites will see this Mac's internet address");
    const routing = within(browsing).getByRole("switch", {
      name: "Route the cloud computer's browsing through this Mac",
    });
    await user.click(routing);
    await waitFor(() => expect(computer.macRoute).toBe(false));
    expect(within(head(panel)).getByText("Off")).toBeInTheDocument();
  });
});
