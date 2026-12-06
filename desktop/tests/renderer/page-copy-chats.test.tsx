// The rail's Chats in the page copy: the next window opens on the chats last listed, before Atlas
// answers, and never on one the user deleted or by a name they changed.
import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { memoryShelf } from "./memory-shelf";
import { openMainWindow, railTo } from "./open-main-window";

/** Moves the page copy's clock past a second, when it writes a read that changed. */
const written = () => act(() => vi.advanceTimersByTimeAsync(1_000));

beforeEach(() => {
  vi.stubGlobal("indexedDB", undefined);
  vi.useFakeTimers({ shouldAdvanceTime: true });
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

// ESO-484: the rail's Chats drew grey bars on every launch until Atlas answered session.list
// (0.3 s against a far engine, run 2026-11-25-16-10-40-36): the chat list wasn't kept.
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
  /** The chat titles the shelf keeps for the rail. */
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

  // In the app the chats are read ahead as the window launches, before a slow shelf restores the
  // copy (run 2026-11-25-16-10-40-36: the list was asked for 5 ms before the copy landed).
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

  /** Opens `chat`'s menu in the rail and picks `item`. */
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

  // ESO-583: a window closed within a second of a delete opened on grey bars (live, run
  // 2026-11-27-18-06-32-35: the copy held no chat list at all, the shorter one written 993 ms on).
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

  // ESO-583: the same window opened with the old name for 0.3 s (run 2026-11-27-18-06-32-35).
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

  // The ADR's "deleting a chat deletes its copy at once": a deleted chat's tasks and answered
  // questions stayed on this computer for the copy's week (run 2026-11-27-18-06-32-35).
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
