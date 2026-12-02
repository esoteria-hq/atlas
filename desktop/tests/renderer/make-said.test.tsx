// Words said on Make go to Make (FIX-SPEC-R6 S14): with no piece open they start one of any kind,
// with one open they go to its chat; delete, save to a drive and teach need a click; a page's name
// still goes there first; and off Make the window's default target is back.
import { screen, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { railTo } from "./open-main-window";
import { openMake, publish, sentIn, tiles } from "./make-world";

it("starts a piece of any kind with unmatched words, and stays on Make", async () => {
  const engine = new FakeEngine();
  const { say } = await openMake(engine);
  expect(await say("a poster for the spring launch")).toMatchObject({
    kind: "acted",
    notice: "Making it.",
  });
  expect((await engine.nextRun()).prompt).toBe("a poster for the spring launch");
  expect(engine.calls.filter((method) => method === "session.create")).toHaveLength(1);
  expect(screen.getByRole("heading", { level: 1, name: "Make" })).toBeVisible();
});

it("sends words to the open piece's chat", async () => {
  const engine = new FakeEngine();
  engine.seed("chat-art", [["rep", "Draw a harbour"]], "Harbour");
  publish(engine, { name: "Harbour.png", session_id: "chat-art" });
  const { user, say } = await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(1));
  await user.click(tiles()[0] as HTMLElement);
  expect(await say("make it warmer")).toMatchObject({ kind: "acted", notice: "Changing it." });
  await waitFor(() => expect(sentIn(engine, "chat-art").at(-1)).toBe("make it warmer"));
});

it("deletes nothing when told to delete it, and says it needs a click", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "Harbour.png" });
  const { user, say } = await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(1));
  await user.click(tiles()[0] as HTMLElement);
  expect(await say("delete it")).toMatchObject({
    kind: "refused",
    notice: "This one needs a click.",
  });
  expect(engine.calls).not.toContain("artifact.delete");
  expect(engine.calls).not.toContain("prompt.submit");
});

it("goes to a page by its name first, and off Make words start a chat as before", async () => {
  const engine = new FakeEngine();
  const { user, say } = await openMake(engine);
  await say("open sales");
  expect(await screen.findByRole("heading", { level: 1, name: "Sales" })).toBeVisible();
  expect(engine.calls).not.toContain("session.create");
  await railTo(user, "Home");
  expect(await say("what changed at Acme")).toEqual({ kind: "sent", to: "new-chat" });
});
