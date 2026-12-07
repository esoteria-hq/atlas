// The rail's Chats in the page copy: the next window opens on the chats last listed, before Atlas
// answers, and never on one the user deleted or by a name they changed.
import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { memoryShelf } from "./memory-shelf";
import { openMainWindow, railTo } from "./open-main-window";

const written = () => act(() => vi.advanceTimersByTimeAsync(1_000));

beforeEach(() => {
  vi.stubGlobal("indexedDB", undefined);
  vi.useFakeTimers({ shouldAdvanceTime: true });
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("the rail's Chats", () => {
  const withChats = () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme renewal");
    engine.seed("globex", [["rep", "And Globex?"]], "Globex pilot");
    return engine;
  };
  const chats = () =>
    within(screen.getByRole("group", { name: "Chats" }))
      .getAllByRole("button")
      .map((row) => row.getAttribute("aria-label"));
  const keptTitles = (shelf: ReturnType<typeof memoryShelf>) =>
    [...shelf.reads.values()]
      .filter(({ read }) => read.queryKey[0] === "chat-list")
      .flatMap(({ read }) => (read.state.data as { title: string }[]).map(({ title }) => title));
  const silent = () => {
    const engine = withChats();
    engine.handlers["session.list"] = () => undefined;
    return engine;
  };

  it("open the next window with the chats last listed, before Atlas answers", async () => {
    const shelf = memoryShelf();
    await openMainWindow({ engine: withChats(), pageCopy: shelf });
    await screen.findByRole("button", { name: "Acme renewal" });
    await written();
    await waitFor(() => expect(keptTitles(shelf)).toEqual(["Globex pilot", "Acme renewal"]));
    cleanup();

    await openMainWindow({ engine: silent(), pageCopy: shelf });

    expect(chats()).toEqual(["Globex pilot", "Acme renewal"]);
    expect(document.querySelector("[data-chats-reading]")).toBeNull();
  });

  it("open from a copy that lands after the window asked for the list", async () => {
    const shelf = memoryShelf();
    await openMainWindow({ engine: withChats(), pageCopy: shelf });
    await written();
    await waitFor(() => expect(keptTitles(shelf)).toEqual(["Globex pilot", "Acme renewal"]));
    cleanup();
    let release: () => void = () => {};
    const restoring = new Promise<void>((resolve) => {
      release = resolve;
    });
    const all = shelf.all;
    shelf.all = async () => {
      await restoring;
      return all();
    };

    await openMainWindow({ engine: silent(), pageCopy: shelf });
    await act(async () => release());

    expect(await screen.findByRole("button", { name: "Acme renewal" })).toBeInTheDocument();
  });

  const chatMenu = async (
    user: Awaited<ReturnType<typeof openMainWindow>>["user"],
    chat: string,
    item: string,
  ) => {
    await user.pointer({
      keys: "[MouseRight]",
      target: screen.getByRole("button", { name: chat }),
    });
    await user.click(await screen.findByRole("menuitem", { name: item }));
  };

  it("never bring back a chat the user deleted, even in a window closed at once", async () => {
    const shelf = memoryShelf();
    const { user } = await openMainWindow({ engine: withChats(), pageCopy: shelf });
    await written();
    await waitFor(() => expect(keptTitles(shelf)).toEqual(["Globex pilot", "Acme renewal"]));
    await chatMenu(user, "Acme renewal", "Delete");
    await user.click(screen.getByRole("button", { name: "Delete chat" }));
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "Acme renewal" })).not.toBeInTheDocument(),
    );
    cleanup();

    await openMainWindow({ engine: silent(), pageCopy: shelf });

    expect(chats()).toEqual(["Globex pilot"]);
    expect(document.querySelector("[data-chats-reading]")).toBeNull();
  });

  it("open with a chat's new name, even in a window closed at once", async () => {
    const shelf = memoryShelf();
    const { user } = await openMainWindow({ engine: withChats(), pageCopy: shelf });
    await written();
    await waitFor(() => expect(keptTitles(shelf)).toEqual(["Globex pilot", "Acme renewal"]));
    await chatMenu(user, "Acme renewal", "Rename");
    await user.clear(screen.getByRole("textbox", { name: "Rename Acme renewal" }));
    await user.keyboard("Acme expansion{Enter}");
    await screen.findByRole("button", { name: "Acme expansion" });
    cleanup();

    await openMainWindow({ engine: silent(), pageCopy: shelf });

    expect(chats()).toEqual(["Globex pilot", "Acme expansion"]);
  });

  it("keep nothing of a deleted chat on this computer", async () => {
    const shelf = memoryShelf();
    const { user } = await openMainWindow({ engine: withChats(), pageCopy: shelf });
    await railTo(user, "Acme renewal");
    const ofAcme = () =>
      [...shelf.reads.values()]
        .map(({ read }) => read.queryKey)
        .filter((key) => key[1] === "acme")
        .map((key) => key[0]);
    await written();
    await waitFor(() =>
      expect(ofAcme()).toEqual(
        expect.arrayContaining(["chat-page", "durable-tasks", "answered-questions"]),
      ),
    );
    await chatMenu(user, "Acme renewal", "Delete");
    await user.click(screen.getByRole("button", { name: "Delete chat" }));
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "Acme renewal" })).not.toBeInTheDocument(),
    );
    await written();

    expect(ofAcme()).toEqual([]);
  });
});
