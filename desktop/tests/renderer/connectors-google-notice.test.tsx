// Connect Google's notice, as Google's user data policy asks before its own consent page: what
// Atlas reads and drafts, where it keeps it, which AI gets it, Esoteria's privacy policy, and an
// Agree that alone starts the sign-in. And Disconnect Google's choice to keep what Atlas read or
// delete it.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

const PRIVACY = "https://esoteria.ai/privacy";
const HOME = "https://esoteria.ai";

async function openConnectors(engine: FakeEngine) {
  const opened: string[] = [];
  const page = await openMainWindow({
    engine,
    bridge: { links: { open: (url) => opened.push(url), openDriveFile: () => undefined } },
  });
  await railTo(page.user, /^Connectors/);
  await screen.findByRole("heading", { level: 1, name: "Connectors" });
  return { ...page, opened };
}

async function openNotice(engine: FakeEngine) {
  const page = await openConnectors(engine);
  const add = await screen.findByRole("region", { name: "Add an app" });
  await page.user.click(await within(add).findByRole("button", { name: "Connect Google" }));
  return { ...page, drawer: screen.getByRole("dialog", { name: "Connect Google" }) };
}

const starts = (engine: FakeEngine) =>
  engine.requests.filter((request) => request.method === "connection.start");

afterEach(() => vi.useRealTimers());

describe("Connect Google's notice", () => {
  it("says what Atlas reads, keeps and sends where before Google asks, and opens Google only on Agree", async () => {
    const engine = new FakeEngine();
    engine.offerBuiltInApp("google");
    const { user, drawer, opened, openSignIn } = await openNotice(engine);

    expect(drawer).toHaveTextContent(
      "Before Google asks for your OK, here's what Atlas does with your Google data.",
    );
    expect(drawer).toHaveTextContent(
      "ReadsYour Gmail and Calendar, the Drive files Atlas makes, and your Docs, Sheets and Slides",
    );
    expect(drawer).toHaveTextContent(
      "DraftsEmails and invites. It sends only what you asked for or said yes to, unless you let it send on its own.",
    );
    expect(drawer).toHaveTextContent(/Keeps itOn this (Mac|computer)/);
    expect(
      await within(drawer).findByText(
        "DeepSeek, the AI Atlas runs on, to do the work. Change it in Settings › Model.",
      ),
    ).toBeVisible();
    expect(drawer).toHaveTextContent(
      "You can disconnect any time, and choose then whether Atlas deletes what it read.",
    );
    expect(drawer).not.toHaveTextContent(/Contacts|Tasks|Meet|Forms/);
    expect(within(drawer).queryByRole("button", { name: "Connect Google" })).toBeNull();

    await user.click(within(drawer).getByRole("button", { name: "Privacy policy" }));
    await user.click(within(drawer).getByRole("button", { name: "esoteria.ai" }));
    expect(opened).toEqual([PRIVACY, HOME]);
    expect(starts(engine)).toEqual([]);

    await user.click(within(drawer).getByRole("button", { name: "Agree and continue to Google" }));

    await waitFor(() => expect(openSignIn).toHaveBeenCalledTimes(1));
    expect(starts(engine)).toHaveLength(1);
  });

  it("Not now closes it and starts nothing", async () => {
    const engine = new FakeEngine();
    engine.offerBuiltInApp("google");
    const { user, drawer } = await openNotice(engine);

    await user.click(within(drawer).getByRole("button", { name: "Not now" }));

    expect(screen.queryByRole("dialog", { name: "Connect Google" })).toBeNull();
    expect(starts(engine)).toEqual([]);
  });

  it("names the AI the user set now: their own key's provider", async () => {
    const engine = new FakeEngine();
    engine.offerBuiltInApp("google");
    engine.modelKey.view = {
      ...engine.modelKey.view,
      use: "own-key",
      provider: "anthropic",
      model: "claude-sonnet-5-5",
      recipient: { provider: "anthropic", shown: "Anthropic" },
    };
    const { drawer } = await openNotice(engine);

    expect(
      await within(drawer).findByText(
        "Anthropic, the AI Atlas runs on, to do the work. Change it in Settings › Model.",
      ),
    ).toBeVisible();
  });

  it("with no AI set up yet, says the one the user chooses gets it", async () => {
    const engine = new FakeEngine();
    engine.offerBuiltInApp("google");
    engine.modelKey.noKeyFile();
    const { drawer } = await openNotice(engine);

    expect(
      await within(drawer).findByText(
        "No AI yet. The one you choose in Settings › Model gets it, to do the work.",
      ),
    ).toBeVisible();
    expect(
      within(drawer).getByRole("button", { name: "Agree and continue to Google" }),
    ).toBeEnabled();
  });

  it("adding another Google account shows the notice too", async () => {
    const engine = new FakeEngine();
    engine.connect("priya@acme.com");
    const { user } = await openConnectors(engine);
    const connected = screen.getByRole("region", { name: "Connected" });

    await user.click(within(connected).getByRole("button", { name: "Manage Google" }));
    const drawer = screen.getByRole("dialog", { name: "Google" });
    await user.click(within(drawer).getByRole("button", { name: "Add another account" }));

    expect(drawer).toHaveTextContent("here's what Atlas does with your Google data");
    expect(starts(engine)).toEqual([]);
    await user.click(
      await within(drawer).findByRole("button", { name: "Agree and continue to Google" }),
    );
    await waitFor(() => expect(starts(engine)).toHaveLength(1));
  });
});

describe("Disconnect Google", () => {
  async function confirmFor(engine: FakeEngine) {
    const page = await openConnectors(engine);
    const connected = screen.getByRole("region", { name: "Connected" });
    await page.user.click(within(connected).getByRole("button", { name: "Manage Google" }));
    await page.user.click(
      within(screen.getByRole("dialog", { name: "Google" })).getByRole("button", {
        name: "Disconnect",
      }),
    );
    return { ...page, confirm: screen.getByRole("dialog", { name: "Disconnect Google?" }) };
  }

  const removes = (engine: FakeEngine) =>
    engine.requests
      .filter((request) => request.method === "connection.remove")
      .map(({ params }) => {
        const { request_key: _, ...rest } = params as Record<string, unknown>;
        return rest;
      });

  it("asks whether to keep what Atlas read or delete it, keeping it unless the user picks Delete", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const engine = new FakeEngine();
    const google = engine.connect("priya@acme.com");
    const { user, confirm } = await confirmFor(engine);

    const keep = within(confirm).getByRole("radio", { name: /^Keep it/ });
    const remove = within(confirm).getByRole("radio", { name: /^Delete it/ });
    expect(keep).toBeChecked();
    expect(remove).not.toBeChecked();
    expect(confirm).toHaveTextContent(
      "Atlas also deletes what it kept from this account: the changes it noticed in your mail, calendar and files, the passages it quoted, and the meetings it didn't record, with their briefs. Your chats, Rolodex and memory stay; Forget everything in Settings › Privacy deletes those.",
    );
    expect(confirm).not.toHaveTextContent("Nothing it already read is deleted");

    await user.click(remove);
    await user.click(within(confirm).getByRole("button", { name: "Disconnect" }));
    expect(
      screen.getByRole("button", {
        name: "Undo: Disconnecting Google and deleting what Atlas read. It goes in 30 seconds",
      }),
    ).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(31_000));

    await waitFor(() =>
      expect(removes(engine)).toEqual([{ connection_id: google.id, forget: true }]),
    );
    expect(
      await screen.findByRole("button", {
        name: "Connect again: Google disconnected, and Atlas deleted what it read from it",
      }),
    ).toBeInTheDocument();
  });

  it("keeping sends no delete, and says nothing was deleted", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const engine = new FakeEngine();
    const google = engine.connect("priya@acme.com");
    const { user, confirm } = await confirmFor(engine);

    await user.click(within(confirm).getByRole("button", { name: "Disconnect" }));
    await act(() => vi.advanceTimersByTimeAsync(31_000));

    await waitFor(() => expect(removes(engine)).toEqual([{ connection_id: google.id }]));
    expect(
      await screen.findByRole("button", {
        name: "Connect again: Google disconnected. Nothing it already read is deleted",
      }),
    ).toBeInTheDocument();
  });
});
