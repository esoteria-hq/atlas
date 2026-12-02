// Unsent drafts: they leave with the user who signs out and with the chat deleted, and they come
// back with the window an update restart reopens.
import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { DraftSnapshot } from "../../src/preload/drafts";
import { FakeChatExtras } from "./fake-chat-extras";
import { FakeUpdates, NO_UPDATER } from "./fake-settings";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, signIn } from "./open-main-window";
import { openFromRail, sessionLog } from "./open-session";

/** The main window with Acme's session open: the user asked (message 1), Atlas answered. */
async function openAcme(
  fake = new FakeChatExtras(),
  more: Parameters<typeof openMainWindow>[0] = {},
) {
  const engine = more.engine ?? new FakeEngine();
  engine.seed(
    "acme",
    [
      ["rep", "How is Acme doing?"],
      ["atlas", "Acme renews in March."],
    ],
    "Acme",
  );
  const page = await openMainWindow({
    ...more,
    engine,
    sources: { ...fake.sources, ...more.sources },
  });
  await openFromRail("Acme");
  await within(sessionLog()).findByText("Acme renews in March.");
  return { ...page, engine, fake };
}

function memoryDrafts(saved: DraftSnapshot = {}) {
  const drop = (key: string) => {
    const draft = saved[key];
    if (draft && !draft.text && draft.files.length === 0) Reflect.deleteProperty(saved, key);
  };
  const drafts = {
    read: () => ({ drafts: structuredClone(saved), error: null }),
    setText: async (key: string, text: string) => {
      saved[key] = { text, files: saved[key]?.files ?? [] };
      drop(key);
      return null;
    },
    setFiles: async (key: string, files: DraftSnapshot[string]["files"]) => {
      saved[key] = { text: saved[key]?.text ?? "", files };
      drop(key);
      return null;
    },
  };
  return { saved, drafts };
}

/** Acme's box holding unsent words and a file, both on disk. */
async function draftInAcme(page: Awaited<ReturnType<typeof openAcme>>, saved: DraftSnapshot) {
  await page.user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "Acme's secret.");
  await page.user.upload(
    screen.getByLabelText("Files to attach"),
    new File(["AB"], "quote.txt", { type: "text/plain" }),
  );
  await waitFor(() => expect(saved.acme?.files).toHaveLength(1));
  await waitFor(() => expect(saved.acme?.text).toBe("Acme's secret."));
}

describe("drafts leave with the user and with their chat", () => {
  const A_NEW_CHAT = { new: { text: "A new chat's words", files: [] } };

  it("Sign out forgets every unsent draft, words and files, so the next user sees none", async () => {
    const { saved, drafts } = memoryDrafts(structuredClone(A_NEW_CHAT));
    const page = await openAcme(undefined, { bridge: { drafts } });
    const reopen = vi.spyOn(window.atlas.signIn, "reopen");
    await draftInAcme(page, saved);

    await railTo(page.user, "Settings");
    await page.user.click(await screen.findByRole("button", { name: "Sign out of Atlas" }));
    const sure = await screen.findByRole("dialog", { name: "Sign out of Atlas?" });
    await page.user.click(within(sure).getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(reopen).toHaveBeenCalled());

    expect(saved).toEqual({});
  });

  it("being signed out elsewhere forgets them too", async () => {
    const { saved, drafts } = memoryDrafts(structuredClone(A_NEW_CHAT));
    const page = await openAcme(undefined, { bridge: { drafts } });
    await draftInAcme(page, saved);

    signIn.verdict = "signed-out";
    page.engine.refusing = true;
    await act(async () => page.engine.drop());

    expect(
      await screen.findByRole("heading", { name: "This computer is signed out." }),
    ).toBeVisible();
    await waitFor(() => expect(saved).toEqual({}));
  });

  it("deleting a chat forgets its unsent words and files, and no other chat's", async () => {
    const { saved, drafts } = memoryDrafts(structuredClone(A_NEW_CHAT));
    const page = await openAcme(undefined, { bridge: { drafts } });
    await draftInAcme(page, saved);

    await page.user.dblClick(screen.getByRole("button", { name: "Acme" }));
    await page.user.click(await screen.findByRole("menuitem", { name: "Delete" }));
    await page.user.click(screen.getByRole("button", { name: "Delete chat" }));

    await waitFor(() => expect(saved).toEqual(A_NEW_CHAT));
  });
});

describe("drafts through an update restart", () => {
  it("reopens the window with unsent words and a usable attachment copy", async () => {
    const { saved, drafts } = memoryDrafts();
    const page = await openAcme(undefined, { bridge: { drafts } });
    await page.user.type(
      screen.getByRole("textbox", { name: "Message Atlas" }),
      "Please check this quote.",
    );
    await page.user.upload(
      screen.getByLabelText("Files to attach"),
      new File(["AB"], "quote.txt", { type: "text/plain" }),
    );
    await waitFor(() => expect(saved.acme?.files[0]?.bytes).toEqual(new Uint8Array([65, 66])));
    await act(async () => cleanup());
    await openAcme(undefined, { bridge: { drafts } });
    expect(screen.getByRole("textbox", { name: "Message Atlas" })).toHaveValue(
      "Please check this quote.",
    );
    expect(screen.getByText("quote.txt")).toBeInTheDocument();
  });
});

it.each([null, "Disk full"])(
  "holds the whole window until attachment persistence answers %s",
  async (saveError) => {
    let prepare: (id: string) => void = () => undefined;
    let finishSave: (error: string | null) => void = () => undefined;
    const prepared = vi.fn();
    const saveText = vi.fn(async () => null);
    const saving = vi.fn(
      () =>
        new Promise<string | null>((resolve) => {
          finishSave = resolve;
        }),
    );
    const updates = new FakeUpdates(NO_UPDATER);
    const page = await openAcme(undefined, {
      bridge: {
        drafts: {
          read: () => ({ drafts: {}, error: null }),
          setText: saveText,
          setFiles: saving,
        },
        updates: {
          ...updates.bridge.updates,
          onPrepare: (listener) => {
            prepare = listener;
            return () => undefined;
          },
          prepared,
        },
      },
    });
    await page.user.upload(screen.getByLabelText("Files to attach"), new File(["AB"], "quote.txt"));
    await waitFor(() => expect(saving).toHaveBeenCalledOnce());
    await act(async () => {
      prepare("restart-1");
    });
    expect(
      screen.getByRole("textbox", { name: "Message Atlas" }).closest("[inert]"),
    ).not.toBeNull();
    expect(prepared).not.toHaveBeenCalled();
    await act(async () => {
      finishSave(saveError);
    });
    await waitFor(() => expect(prepared).toHaveBeenCalledWith("restart-1", saveError));
    await act(async () => {
      updates.push({
        ...NO_UPDATER,
        phase: "failed",
        error: saveError ?? "The installer could not start.",
      });
    });
    expect(screen.getByRole("textbox", { name: "Message Atlas" }).closest("[inert]")).toBeNull();
    await page.user.type(screen.getByRole("textbox", { name: "Message Atlas" }), "Try again");
    await waitFor(() => expect(saveText).toHaveBeenLastCalledWith("acme", "Try again"));
  },
);
