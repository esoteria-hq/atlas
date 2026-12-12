// Connect Google's notice, as Google's user data policy asks before its own consent page: what
// Atlas reads, drafts and changes, where it keeps it, every company that can get some of it,
// Esoteria's privacy policy and how to delete your data, and an Agree that alone starts the
// sign-in. And the choice to keep what Atlas read or delete it, on Disconnect and Switch account.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { agreeToGoogle } from "./google-notice";
import { openMainWindow, railTo, statuses } from "./open-main-window";

const PRIVACY = "https://esoteria.ai/privacy";
const DELETE_YOUR_DATA = "https://esoteria.ai/privacy#delete-your-data";
const HOME = "https://esoteria.ai";
const EVERYTHING = "Everything Atlas reads, to do the work";

/** The notice's line for each company that can get what Atlas reads. */
async function whoGetsIt(drawer: HTMLElement) {
  const list = await within(drawer).findByRole("list", { name: "Who gets it" });
  return within(list)
    .getAllByRole("listitem")
    .map((item) => item.textContent);
}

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

const removes = (engine: FakeEngine) =>
  engine.requests
    .filter((request) => request.method === "connection.remove")
    .map(({ params }) => {
      const { request_key: _, ...rest } = params as Record<string, unknown>;
      return rest;
    });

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
    expect(drawer).toHaveTextContent(
      "ChangesWhen you ask, it edits your Docs, Sheets and Slides; adds, moves and cancels events and answers invites; labels and archives mail; and makes files in Drive, sharing only ones it made. It never deletes your mail or files.",
    );
    expect(drawer).toHaveTextContent(/Keeps itOn this (Mac|computer)/);
    expect(await whoGetsIt(drawer)).toEqual([
      "OpenAI, the AI Atlas runs on: everything Atlas reads, to do the work.",
    ]);
    expect(drawer).toHaveTextContent("Change the AI in Settings › Models › Language.");
    expect(drawer).toHaveTextContent(
      "You can disconnect any time, and choose then whether Atlas deletes what it read.",
    );
    expect(drawer).not.toHaveTextContent(/Contacts|Tasks|Meet|Forms/);
    expect(within(drawer).queryByRole("button", { name: "Connect Google" })).toBeNull();

    await user.click(within(drawer).getByRole("button", { name: "Privacy policy" }));
    await user.click(within(drawer).getByRole("button", { name: "Delete your data" }));
    await user.click(within(drawer).getByRole("button", { name: "esoteria.ai" }));
    expect(opened).toEqual([PRIVACY, DELETE_YOUR_DATA, HOME]);
    expect(starts(engine)).toEqual([]);

    await user.click(within(drawer).getByRole("button", { name: "Agree and continue to Google" }));

    await waitFor(() => expect(openSignIn).toHaveBeenCalledTimes(1));
    expect(starts(engine)).toHaveLength(1);
  });

  it("blocks Connect Google when a training-by-default provider is active", async () => {
    const engine = new FakeEngine();
    engine.offerBuiltInApp("google");
    engine.modelKey.view = {
      ...engine.modelKey.view,
      recipients: [
        {
          name: "deepseek",
          shown: "DeepSeek",
          gets: EVERYTHING,
          runs_atlas: true,
          google_data: "blocked",
        },
      ],
    };
    const { drawer } = await openNotice(engine);

    const alert = await within(drawer).findByRole("alert");
    expect(alert).toHaveTextContent(/DeepSeek/);
    expect(alert).toHaveTextContent(/Settings › Models › Language/);
    expect(
      within(drawer).getByRole("button", { name: "Agree and continue to Google" }),
    ).toBeDisabled();
  });

  it("requires opt-out confirmation on a Claude or ChatGPT subscription before Agree unlocks", async () => {
    const engine = new FakeEngine();
    engine.offerBuiltInApp("google");
    engine.modelKey.view = {
      ...engine.modelKey.view,
      use: "claude-subscription",
      recipients: [
        {
          name: "anthropic",
          shown: "Anthropic",
          gets: EVERYTHING,
          runs_atlas: true,
          google_data: "confirm_opt_out",
          opt_out_url: "https://claude.ai/settings/data-privacy-controls",
        },
      ],
    };
    const { user, drawer, opened, openSignIn } = await openNotice(engine);

    const agree = await within(drawer).findByRole("button", {
      name: "Agree and continue to Google",
    });
    expect(agree).toBeDisabled();

    await user.click(within(drawer).getByRole("button", { name: "Claude privacy settings" }));
    expect(opened).toEqual(["https://claude.ai/settings/data-privacy-controls"]);

    const confirm = within(drawer).getByRole("checkbox", { name: /Help improve Claude/i });
    await user.click(confirm);
    expect(agree).toBeEnabled();

    await user.click(agree);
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

  it("names every company that can get some of it, each with what it gets", async () => {
    const engine = new FakeEngine();
    engine.offerBuiltInApp("google");
    engine.modelKey.view = {
      ...engine.modelKey.view,
      use: "claude-subscription",
      recipients: [
        {
          name: "anthropic",
          shown: "Anthropic",
          gets: EVERYTHING,
          runs_atlas: true,
          google_data: "confirm_opt_out",
          opt_out_url: "https://claude.ai/settings/data-privacy-controls",
        },
        {
          name: "openai",
          shown: "OpenAI",
          gets: "Pictures, such as scanned PDF pages",
          runs_atlas: false,
          google_data: "allowed",
        },
        {
          name: "typesafe",
          shown: "TypeSafe",
          gets: "Each new email and calendar or Drive change, to decide whether it needs you",
          runs_atlas: false,
          google_data: "allowed",
        },
      ],
    };
    const { drawer } = await openNotice(engine);

    expect(await whoGetsIt(drawer)).toEqual([
      "Anthropic, the AI Atlas runs on: everything Atlas reads, to do the work.",
      "OpenAI: pictures, such as scanned PDF pages.",
      "TypeSafe: each new email and calendar or Drive change, to decide whether it needs you.",
    ]);
  });

  it("with no AI set up yet, says the one the user chooses gets it all, beside any other", async () => {
    const engine = new FakeEngine();
    engine.offerBuiltInApp("google");
    engine.modelKey.noKeyFile();
    const { drawer } = await openNotice(engine);

    expect(
      await within(drawer).findByText(
        "No AI yet. The one you choose in Settings › Models › Language gets it all, to do the work.",
      ),
    ).toBeVisible();
    expect(within(drawer).queryByRole("list", { name: "Who gets it" })).toBeNull();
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
      "Atlas also deletes what it kept from this account: the changes it noticed in your mail, calendar and files, the passages it quoted, and the meetings it didn't record, with their briefs. Your chats, Rolodex and memory stay; Forget everything in Settings › Privacy deletes those. What the AI and other companies already got stays with them, under their own terms.",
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

describe("Switch Google account", () => {
  async function switchFrom(engine: FakeEngine) {
    const page = await openConnectors(engine);
    await page.user.click(screen.getByRole("button", { name: "Manage Google" }));
    const drawer = screen.getByRole("dialog", { name: "Google" });
    await page.user.click(within(drawer).getByRole("button", { name: "Switch account" }));
    return { ...page, drawer };
  }

  async function landAs(account: string, engine: FakeEngine) {
    engine.connect(account);
    await act(async () => {
      fireEvent.focus(window);
    });
    await waitFor(() => expect(statuses()).toContain(`Connected as ${account}.`));
  }

  it("asks what to do with what Atlas read from the old account, and Delete it deletes it once the new one lands", async () => {
    const engine = new FakeEngine();
    const old = engine.connect("priya@acme.com");
    const { user, drawer, openSignIn } = await switchFrom(engine);

    expect(drawer).toHaveTextContent(
      "Once you've switched, what should Atlas do with what it already read from priya@acme.com?",
    );
    const choice = within(drawer).getByRole("radiogroup", {
      name: "What Atlas already read from priya@acme.com",
    });
    expect(within(choice).getByRole("radio", { name: /^Keep it/ })).toBeChecked();
    await user.click(within(choice).getByRole("radio", { name: /^Delete it/ }));
    await agreeToGoogle(user, drawer);
    await waitFor(() => expect(openSignIn).toHaveBeenCalled());
    expect(removes(engine)).toEqual([]);

    await landAs("sam@acme.com", engine);

    expect(removes(engine)).toEqual([{ connection_id: old.id, forget: true }]);
  });

  it("keeps what Atlas read unless the user picks Delete it", async () => {
    const engine = new FakeEngine();
    const old = engine.connect("priya@acme.com");
    const { user, drawer } = await switchFrom(engine);

    await agreeToGoogle(user, drawer);
    await landAs("sam@acme.com", engine);

    expect(removes(engine)).toEqual([{ connection_id: old.id }]);
  });
});
