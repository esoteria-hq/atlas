// A Comeback's reply in its chat (docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md):
// a divider saying Atlas came back and when, what it is watching above its first message, and its
// next look under its last, once per Comeback however many messages it sent; none of it on a reply
// the user asked for.
import { screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { HistoryComeback, HistoryPart, MessageRole } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage, sessionLog } from "./open-session";

const ITEM = "Hotel prices for the Lisbon offsite";

/** A message Atlas sent, as session.history keeps it. */
const sent = (callId: string, content: string): HistoryPart => ({
  kind: "message",
  tool_call_id: callId,
  type: "text",
  content,
  images: [],
  attachment: null,
  voice_memo: false,
});

const seconds = (date: Date) => date.getTime() / 1000;

/** A chat where the user asked about Lisbon hotels and a Comeback sent `messages` at `cameAt`,
 * 9:05 am today unless said. */
async function openComeback(
  messages: string[],
  nextCheckAt: number | null = seconds(new Date(2026, 9, 11, 9, 0)),
  cameAt = new Date(2026, 9, 9, 9, 5),
) {
  const engine = new FakeEngine();
  engine.seed("lisbon", [
    ["rep", "Find me two hotels near the Lisbon office."],
    ["atlas", "", [sent("c1", "Two fit: the Harbour and Casa Alfama. I'll watch both prices.")]],
    ["atlas", "", messages.map((words, index) => sent(`w${index}`, words))],
  ]);
  const comeback = engine.stored.session("lisbon").messages.at(-1);
  if (!comeback) throw new Error("nothing seeded");
  const came: HistoryComeback = { item_id: "item-1", item: ITEM, next_check_at: nextCheckAt };
  comeback.comeback = came;
  comeback.created_at = seconds(cameAt);
  const { user } = await openSessionPage(engine);
  await user.click(
    await screen.findByRole("button", { name: "Find me two hotels near the Lisbon office." }),
  );
  await within(sessionLog()).findByText(messages[0] ?? "");
  return engine;
}

/** The log's words in the order they show. */
const logText = () => (sessionLog().textContent ?? "").replace(/\s+/g, " ");

describe("a Comeback in its chat", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 9, 9, 11, 30));
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("says Atlas came back and when, what it is watching, and when it looks next", async () => {
    await openComeback(["The Harbour dropped to €180 a night."]);
    const log = within(sessionLog());

    expect(log.getByText("Atlas came back · Today 9:05 am")).toBeInTheDocument();
    expect(log.getByText(`Watching: ${ITEM}`)).toBeInTheDocument();
    expect(log.getByText("Next look Sun 9:00 am")).toBeInTheDocument();
    expect(logText()).toMatch(
      /I'll watch both prices\..*Atlas came back · Today 9:05 am.*Watching: .*The Harbour dropped to €180 a night\..*Next look Sun 9:00 am/,
    );
  });

  it.each([
    ["yesterday", new Date(2026, 9, 8, 16, 10), "Yesterday 4:10 pm"],
    ["within the week, by its weekday", new Date(2026, 9, 6, 9, 5), "Tue 9:05 am"],
    ["a week ago or more, by its date", new Date(2026, 9, 2, 9, 5), "Oct 2, 9:05 am"],
    ["in another year, with the year", new Date(2025, 11, 30, 9, 5), "Dec 30, 2025, 9:05 am"],
  ])("says the day and time it came back %s", async (_, cameAt, said) => {
    await openComeback(["The Harbour dropped to €180 a night."], null, cameAt);

    expect(within(sessionLog()).getByText(`Atlas came back · ${said}`)).toBeInTheDocument();
  });

  it("marks a Comeback that sent several messages once, its next look under the last", async () => {
    await openComeback(["The Harbour dropped to €180 a night.", "Want me to hold a room?"]);
    const log = within(sessionLog());

    expect(log.getAllByText(/Atlas came back/)).toHaveLength(1);
    expect(log.getAllByText(/^Watching: /)).toHaveLength(1);
    expect(log.getAllByText(/^Next look /)).toHaveLength(1);
    expect(logText()).toMatch(
      /Watching: .*The Harbour dropped to €180 a night\..*Want me to hold a room\?.*Next look Sun 9:00 am/,
    );
  });

  it("says no next look once the item has none ahead", async () => {
    await openComeback(["The Harbour is booked."], null);
    const log = within(sessionLog());

    expect(log.getByText("Atlas came back · Today 9:05 am")).toBeInTheDocument();
    expect(log.getByText(`Watching: ${ITEM}`)).toBeInTheDocument();
    expect(log.queryByText(/^Next look /)).not.toBeInTheDocument();
  });

  it("says no next look when its time has passed", async () => {
    await openComeback(["The Harbour dropped to €180 a night."], seconds(new Date(2026, 9, 9, 11)));

    expect(within(sessionLog()).queryByText(/^Next look /)).not.toBeInTheDocument();
  });

  it("shows a Comeback that comes while its chat is open as a reply of its own, marked", async () => {
    const engine = new FakeEngine();
    engine.seed("lisbon", [
      ["rep", "Find me two hotels near the Lisbon office."],
      ["atlas", "", [sent("c1", "The Harbour or Casa Alfama: which should I go with?")]],
    ]);
    const { user } = await openSessionPage(engine);
    await user.click(
      await screen.findByRole("button", { name: "Find me two hotels near the Lisbon office." }),
    );
    const log = within(sessionLog());
    await log.findByText("The Harbour or Casa Alfama: which should I go with?");

    const run = engine.continueElsewhere("lisbon");
    // It came back at 11:02, before the window's clock now says.
    const at = seconds(new Date(2026, 9, 9, 11, 2));
    run.comeback = { reply_id: 90, at, item_id: "item-1", item: ITEM, next_check_at: null };
    await engineDoes(() => run.send("The Harbour dropped to €180 a night."));
    const news = await log.findByText("The Harbour dropped to €180 a night.");

    expect(news.closest("article")).not.toBe(
      log.getByText("The Harbour or Casa Alfama: which should I go with?").closest("article"),
    );
    expect(log.getByText("Atlas came back · Today 11:02 am")).toBeInTheDocument();
    expect(log.getByText(`Watching: ${ITEM}`)).toBeInTheDocument();

    // The run set the item's next check: the history read once it ends has it.
    run.comeback = { ...run.comeback, next_check_at: seconds(new Date(2026, 9, 11, 9, 0)) };
    await engineDoes(() => run.complete());
    expect(await log.findByText("Next look Sun 9:00 am")).toBeInTheDocument();
    expect(log.getAllByText(/Atlas came back/)).toHaveLength(1);
  });

  it("shows no marks while a Comeback works with its chat open, nor once it ends silent", async () => {
    const engine = new FakeEngine();
    engine.seed("lisbon", [
      ["rep", "Find me two hotels near the Lisbon office."],
      ["atlas", "", [sent("c1", "The Harbour or Casa Alfama: which should I go with?")]],
    ]);
    const { user } = await openSessionPage(engine);
    await user.click(
      await screen.findByRole("button", { name: "Find me two hotels near the Lisbon office." }),
    );
    const log = within(sessionLog());
    await log.findByText("The Harbour or Casa Alfama: which should I go with?");

    const run = engine.continueElsewhere("lisbon");
    const at = seconds(new Date(2026, 9, 9, 11, 2));
    run.comeback = { reply_id: 90, at, item_id: "item-1", item: ITEM, next_check_at: null };
    await engineDoes(() => run.status("is checking the Harbour's rate"));
    await log.findByText(/Checking the Harbour's rate/);

    expect(log.queryByText(/Atlas came back/)).not.toBeInTheDocument();
    expect(log.queryByText(/^Watching: /)).not.toBeInTheDocument();

    await engineDoes(() => run.status(null));
    await engineDoes(() => run.complete(""));

    expect(log.queryByText(/Atlas came back/)).not.toBeInTheDocument();
    expect(log.queryByText(/^Watching: /)).not.toBeInTheDocument();
  });

  it("moves its next look while the chat is open, on an earlier page, when a later one ends silent", async () => {
    const engine = new FakeEngine();
    const notes = Array.from({ length: 20 }, (_, n): [MessageRole, string][] => [
      ["rep", `Note ${n}: the Harbour has a rooftop pool, right?`],
      ["atlas", `Noted ${n}.`],
    ]).flat();
    engine.seed("lisbon", [
      ["rep", "Find me two hotels near the Lisbon office."],
      ["atlas", "", [sent("c1", "The Harbour or Casa Alfama: which should I go with?")]],
      ["atlas", "", [sent("w0", "The Harbour dropped to €180 a night.")]],
      ...notes,
    ]);
    const shown = engine.stored.session("lisbon").messages[2];
    if (!shown) throw new Error("nothing seeded");
    const came: HistoryComeback = {
      item_id: "item-1",
      item: ITEM,
      next_check_at: seconds(new Date(2026, 9, 11, 9, 0)),
    };
    Object.assign(shown, { comeback: came, created_at: seconds(new Date(2026, 9, 9, 9, 5)) });
    const { user } = await openSessionPage(engine);
    await user.click(
      await screen.findByRole("button", { name: "Find me two hotels near the Lisbon office." }),
    );
    const log = within(sessionLog());
    await log.findByText("Noted 19.");
    // It sits above the newest page: the user brings it in.
    await user.click(log.getByRole("button", { name: "Show earlier messages" }));
    expect(await log.findByText("Next look Sun 9:00 am")).toBeInTheDocument();

    const run = engine.continueElsewhere("lisbon");
    const later = seconds(new Date(2026, 9, 12, 9, 0));
    const at = seconds(new Date(2026, 9, 9, 11, 2));
    run.comeback = { reply_id: 90, at, item_id: "item-1", item: ITEM, next_check_at: later };
    await engineDoes(() => run.status("is checking the Harbour's rate"));
    // It set the item's next check and says nothing: the engine says it under the one shown.
    came.next_check_at = later;
    await engineDoes(() => run.status(null));
    await engineDoes(() => run.complete(""));

    expect(await log.findByText("Next look Mon 9:00 am")).toBeInTheDocument();
    expect(log.getAllByText(/^Next look /)).toHaveLength(1);
  });

  it("keeps the next look its page says when read again from an older engine, which names none", async () => {
    const engine = await openComeback(["The Harbour dropped to €180 a night."]);
    engine.namesNextLooks = false;

    const run = engine.continueElsewhere("lisbon");
    const at = seconds(new Date(2026, 9, 9, 11, 2));
    const nextCheckAt = seconds(new Date(2026, 9, 11, 9, 0));
    run.comeback = { reply_id: 90, at, item_id: "item-1", item: ITEM, next_check_at: nextCheckAt };
    await engineDoes(() => run.status("is checking the Harbour's rate"));
    await engineDoes(() => run.status(null));
    await engineDoes(() => run.complete(""));

    expect(within(sessionLog()).getByText("Next look Sun 9:00 am")).toBeInTheDocument();
  });

  it("marks none of it on a reply the user asked for", async () => {
    const engine = new FakeEngine();
    engine.seed("lisbon", [
      ["rep", "Find me two hotels near the Lisbon office."],
      ["atlas", "", [sent("c1", "Two fit: the Harbour and Casa Alfama.")]],
    ]);
    const { user } = await openSessionPage(engine);
    await user.click(
      await screen.findByRole("button", { name: "Find me two hotels near the Lisbon office." }),
    );
    const log = within(sessionLog());
    await log.findByText("Two fit: the Harbour and Casa Alfama.");

    expect(log.queryByText(/Atlas came back/)).not.toBeInTheDocument();
    expect(log.queryByText(/^Watching: /)).not.toBeInTheDocument();
    expect(log.queryByText(/^Next look /)).not.toBeInTheDocument();
  });
});
