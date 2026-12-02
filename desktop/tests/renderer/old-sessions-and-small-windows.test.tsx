// Reopening a session: its file cards still open, its cloud computer card offers to open the
// current computer without guessing its state, and nothing opens by itself. On a small window the side pane
// covers the chat, with Back to chat.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ArtifactView, HistoryPart } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { drawn } from "./fake-screen-view";
import { openMainWindow } from "./open-main-window";
import { openFromRail, sessionLog } from "./open-session";

const NOTES: ArtifactView = {
  id: "notes",
  task_id: "task-acme",
  session_id: "acme",
  reply_id: 2,
  name: "notes.md",
  kind: "markdown",
  media_type: "text/markdown",
  size: "bytes of notes.md".length,
  digest: "d-notes",
  created_at: 1791696600,
  source_path: "work/notes.md",
};

/** Yesterday's Acme session: Atlas browsed the portal, then wrote up its notes. */
async function reopenAcme({ asked = false } = {}) {
  const engine = new FakeEngine();
  engine.publishedFiles.set(NOTES.id, NOTES);
  engine.publishedBytes.set(NOTES.id, new TextEncoder().encode("bytes of notes.md"));
  const parts: HistoryPart[] = [
    {
      kind: "tool",
      tool_call_id: "nav",
      name: "OpenUrl",
      arguments: { url: "https://portal.acme-example.com" },
      doing: "Opening a web page",
      did: "Opened a web page",
      ok: true,
      summary: "Opened the portal",
    },
    { kind: "text", text: "I read the portal.\n\nMEDIA:work/notes.md" },
  ];
  if (asked)
    parts.push({
      kind: "tool",
      tool_call_id: "old-sign-in",
      name: "RequestTakeOver",
      arguments: { reason: "Sign in to the partner portal" },
      doing: "Waiting for sign-in",
      did: "Asked you to sign in",
      ok: true,
      summary: "Asked you to take over",
    });
  engine.seed(
    "acme",
    [
      ["rep", "Read the Acme partner portal"],
      ["atlas", "I read the portal.\n\nMEDIA:work/notes.md", parts],
    ],
    "Acme",
  );
  const page = await openMainWindow({ engine });
  await openFromRail("Acme");
  return { ...page, engine };
}

const knownCard = (name: string) =>
  waitFor(() => {
    const found = within(sessionLog()).getByRole("group", { name });
    within(found).getByRole("button", { name: "Open preview" });
    return found;
  });

describe("an old session", () => {
  it("does not revive a historical sign-in request before the current state is known", async () => {
    await reopenAcme({ asked: true });
    const computer = await screen.findByRole("button", { name: "Cloud computer" });
    expect(computer).toHaveTextContent(/^Cloud computer$/);
    expect(sessionLog()).not.toHaveTextContent("Atlas needs you to sign in");
    expect(sessionLog()).not.toHaveTextContent("Waiting for you to sign in");
  });

  it("opens with its file cards working and nothing open beside it", async () => {
    const { user, engine } = await reopenAcme();

    const notes = await knownCard("notes.md");
    expect(screen.queryByRole("complementary")).not.toBeInTheDocument();
    await user.click(within(notes).getByRole("button", { name: "Open preview" }));

    const pane = screen.getByRole("complementary", { name: "Preview" });
    expect(await within(pane).findByText("bytes of notes.md")).toBeInTheDocument();
    expect(engine.calls).not.toContain("screen.open");
  });

  it("offers to open the current cloud computer without inventing a status from history", async () => {
    const { user } = await reopenAcme();

    // Its entry says no stage until the engine says one (Grok Bot's card shows none while loading).
    const used = await screen.findByRole("button", { name: "Cloud computer" });
    expect(used).toHaveTextContent(/^Cloud computer$/);
    await user.click(used);

    expect(screen.getByRole("complementary", { name: "Screen" })).toBeInTheDocument();
    await waitFor(() => expect(drawn).toHaveLength(1));
  });
});

describe("a small window", () => {
  it("lets the rep go back to the chat from the side pane", async () => {
    const { user } = await reopenAcme();
    await user.click(
      within(await knownCard("notes.md")).getByRole("button", { name: "Open preview" }),
    );

    await user.click(
      within(screen.getByRole("complementary", { name: "Preview" })).getByRole("button", {
        name: "Back to chat",
      }),
    );

    expect(screen.queryByRole("complementary")).not.toBeInTheDocument();
    expect(sessionLog()).toBeInTheDocument();
  });
});
