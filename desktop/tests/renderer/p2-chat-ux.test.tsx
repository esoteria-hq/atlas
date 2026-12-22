// P2-1: Sidebar All chats + pinning, Cmd+K reserved chat slots, and attachment-only send.
import { screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { clearPinnedChats } from "../../src/renderer/store/pinned-chats";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

beforeEach(() => {
  clearPinnedChats();
});

describe("P2-1 Chat UX", () => {
  it("expands All chats beyond 15 and pins a chat to the top of the sidebar", async () => {
    const engine = new FakeEngine();
    for (let i = 1; i <= 18; i += 1) {
      engine.seed(`s-${i}`, [["rep", `Message ${i}`]], `Chat ${i}`);
    }

    const { user } = await openMainWindow({ engine });
    const chatsGroup = await screen.findByRole("group", { name: "Chats" });
    expect(within(chatsGroup).queryByRole("button", { name: "Chat 1" })).toBeNull();

    await user.click(screen.getByRole("button", { name: "All chats · 18" }));
    expect(await within(chatsGroup).findByRole("button", { name: "Chat 1" })).toBeVisible();

    await user.pointer({
      keys: "[MouseRight]",
      target: within(chatsGroup).getByRole("button", { name: "Chat 1" }),
    });
    await user.click(await screen.findByRole("menuitem", { name: "Pin" }));
    const labels = within(chatsGroup)
      .getAllByRole("button")
      .map((b) => b.getAttribute("aria-label") ?? "")
      .filter((name) => name.startsWith("Chat "));
    expect(labels[0]).toBe("Chat 1");
  });

  it("reserves Cmd+K slots for full-text chat search even when 9+ non-session rows match", async () => {
    const engine = new FakeEngine();
    engine.seed(
      "sess-stripe",
      [["rep", "Check the stripe webhook retry handler"]],
      "Webhook debug",
    );
    engine.handlers["session.search"] = (_, { answer }) =>
      answer({
        sessions: [
          {
            id: "sess-stripe",
            title: "Webhook debug",
            preview: "Check the stripe webhook retry handler",
            last_activity_at: 1000,
            last_reply_at: 1000,
            chat_mode: "teammate",
            snippet: [{ text: "account webhook retry", match: true }],
          },
        ],
      });

    const { user } = await openMainWindow({ engine });
    await user.keyboard("{Meta>}k{/Meta}");
    const input = await screen.findByRole("combobox", { name: "Search" });
    await user.type(input, "a");

    expect(await screen.findByRole("option", { name: /Webhook debug/ })).toBeVisible();
  });

  it("enables sending an attached file without requiring typed text", async () => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "Hello"]], "Acme");

    const { user } = await openMainWindow({ engine });
    await user.click(await screen.findByRole("button", { name: "Acme" }));
    await user.upload(
      screen.getByLabelText("Files to attach"),
      new File(["hello"], "spec.txt", { type: "text/plain" }),
    );
    expect(await screen.findByText("spec.txt")).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => {
      const submitted = engine.requests.find((request) => request.method === "prompt.submit");
      expect(submitted?.params).toMatchObject({
        session_id: "acme",
        text: "",
        file_ids: ["mf-1"],
      });
    });
  });
});
