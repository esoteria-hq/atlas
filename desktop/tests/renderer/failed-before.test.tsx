// A card returned to waiting after its connection turned its send back (V17 the Grok Bot way;
// FIX-SPEC-QUEUE Q3, Q-R8 to Q-R10): it comes up as a reminder that it didn't go, and asks for the
// yes again with "{Yes} now". The engine marks it `failed_before` (atlas/store/returned_cards.py).
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { ApprovalCard, McpConnectionView } from "../../src/contract/generated";
import type { Connector } from "../../src/renderer/api/connectors";
import { failedBeforeOf, failedBeforeWords } from "../../src/renderer/app/approvals/failed-before";
import { olderEngineOutcome } from "../../src/renderer/app/approvals/older-engine-outcome";
import { $arrived, $heard, $inView, $target, show } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { cardOf, openMainWindow, railTo } from "./open-main-window";
import { engineDoes, messageBox } from "./open-session";

const mainKey = (card: HTMLElement) => card.querySelector("[data-main-key]");

afterEach(() => {
  $target.set(null);
  $inView.set(null);
  $heard.set({});
});

const ACCOUNT = "dana@northwind.io";

const POST: ApprovalCard = {
  ...structuredClone(PRICING_DRAFT),
  id: "card-post",
  kind: "slack.send",
  account: ACCOUNT,
  place: "approvals",
  summary: "Slack to #deals: Acme pilot update",
  heading: "Post in #deals",
  status: "pending",
  yes_word: "Post",
  no_word: "Discard",
  proposed_at: Date.now() / 1000,
  email: null,
  slack: {
    workspace: "Northwind",
    workspace_address: "northwind.slack.com",
    destination: {
      channel_id: "C0DEALS",
      label: "#deals",
      kind: "channel",
      shared: false,
      members: 6,
    },
    thread: null,
    text: "Acme pilot update: kickoff held.",
    markup: "Acme pilot update: kickoff held.",
    warnings: [],
  },
};

/** V18's mark, as the engine will send it: the connection whose loss failed the yes. */
const marked = <T extends ApprovalCard>(card: T, connectionId: string): T =>
  ({ ...card, failed_before: { at: Date.now() / 1000 - 600, connection_id: connectionId } }) as T;

/** A card whose engine says its failed yes in `notWent`, the way `outcome.yes` carries it. */
const sayingNotWent = (card: ApprovalCard, notWent: string): ApprovalCard => {
  const outcome = olderEngineOutcome(card);
  return { ...card, outcome: { ...outcome, yes: { ...outcome.yes, not_went: notWent } } };
};

const connector = (id: string, name: string, status: Connector["status"] = "on"): Connector => ({
  id,
  connector: name.toLowerCase(),
  name,
  monogram: name.slice(0, 2).toUpperCase(),
  shelf: "messaging",
  what: "",
  reads: "",
  status,
  connect: null,
});

function slackEngine({ lost = false } = {}) {
  const engine = new FakeEngine();
  const slack = engine.connectSlack(ACCOUNT, "Dana", {
    name: "Northwind",
    address: "northwind.slack.com",
  });
  if (lost) engine.lose(slack.id, "Slack no longer accepts Atlas's sign-in.");
  return { engine, slack };
}

async function openReturned({ lost = false, card = POST } = {}) {
  const { engine, slack } = slackEngine({ lost });
  engine.cards.set(card.id, marked(structuredClone(card), slack.id));
  const page = await openMainWindow({ engine });
  await railTo(page.user, /^Needs you/);
  const shown = await screen.findByRole("region", { name: cardOf(card.summary) });
  return { engine, page, card: shown, slack };
}

describe("the engine's mark on a card", () => {
  it("is read only on a waiting card", () => {
    const at = 1_700_000_000;
    const read = (
      mark: ApprovalCard["failed_before"],
      status: ApprovalCard["status"] = "pending",
    ) => failedBeforeOf({ ...POST, status, failed_before: mark });
    expect(failedBeforeOf(POST)).toBeNull();
    expect(read(null)).toBeNull();
    expect(read({ at, connection_id: "connection-1" }, "failed")).toBeNull();
    expect(read({ at, connection_id: "connection-1" }, "sent")).toBeNull();
    expect(read({ at, connection_id: "connection-1" })).toEqual({
      at,
      connectionId: "connection-1",
    });
  });
});

describe("the reminder's words (Q-R8)", () => {
  const apps = [
    connector("c-slack", "Slack"),
    connector("c-cal", "Google Calendar"),
    connector("c-hub", "HubSpot"),
  ];
  it.each([
    ["Didn't send", "c-slack", "This didn't send. Slack is back."],
    ["Didn't post", "c-slack", "This didn't post. Slack is back."],
    ["Didn't book", "c-cal", "This didn't book. Google Calendar is back."],
    ["Failed", "c-hub", "This failed. HubSpot is back."],
  ])("the engine's “%s” makes its line", (notWent, connectionId, line) => {
    const card = marked(sayingNotWent(POST, notWent), connectionId);
    expect(failedBeforeWords(card, apps, { readAt: Date.now() / 1000 })).toBe(line);
  });

  it("says only the first sentence when the connection can't be found, or is lost again", () => {
    const card = marked(sayingNotWent(POST, "Didn't post"), "c-slack");
    const readAt = Date.now() / 1000;
    expect(failedBeforeWords(card, [], { readAt })).toBe("This didn't post.");
    expect(failedBeforeWords(card, apps, { readAt, waitsOn: "Slack" })).toBe("This didn't post.");
    expect(failedBeforeWords(POST, apps, { readAt })).toBeNull();
  });

  // V18, driven: the card's update reaches the window before the window's next read of its
  // connections, which still lists Slack connected from before the send.
  it("says only the first sentence from connections read before the card came back", () => {
    const card = marked(sayingNotWent(POST, "Didn't post"), "c-slack");
    const before = (card.failed_before?.at ?? 0) - 1;
    expect(failedBeforeWords(card, apps, { readAt: before })).toBe("This didn't post.");
  });
});

describe("a returned card on Needs you", () => {
  it("says its reminder under its title and asks for “Post now”, its one main key", async () => {
    const { card } = await openReturned();
    const line = within(card).getByText("This didn't post. Slack is back.");
    const heading = within(card).getByRole("heading", { name: "Post in #deals" });
    // Under the title, before the rest of the card.
    expect(heading.compareDocumentPosition(line) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(line.closest("header")).toBe(heading.closest("header"));
    const body = within(card).getByDisplayValue("Acme pilot update: kickoff held.");
    expect(line.compareDocumentPosition(body) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    // A reminder, not a failure: no alert colour, no icon.
    expect(line.className).toContain("text-ink-2");
    expect(line.className).not.toMatch(/warn|oxblood|vermilion|danger|red/);
    expect(line.querySelector("svg")).toBeNull();
    const main = document.querySelectorAll("[data-main-key]");
    expect(main).toHaveLength(1);
    expect(main[0]).toHaveTextContent(/^Post now$/);
    // Picked, its say line prints the yes word the engine reads (lit by arrival it prints none,
    // as any card does until V7).
    act(() => show(POST.id));
    await waitFor(() =>
      expect(card.querySelector("[data-card-say]")?.textContent).toContain("“Post”"),
    );
    expect(mainKey(card)).toHaveTextContent(/^Post now$/);
    expect(card.querySelector("[data-card-state]")).toBeNull();
  });

  // REVIEW-1-2 fix D: lit by arrival, with no V7 rule, it prints no yes word (N6), and its
  // Post now is the black key a click presses.
  it("lit by arrival: no yes word on its say line, and its black Post now takes a click", async () => {
    const { engine, page, card } = await openReturned();
    expect($arrived.get()).toBe(POST.id);
    expect(card.querySelector("[data-card-say]")?.textContent ?? "").not.toContain("Post");
    const key = within(card).getByRole("button", { name: "Post now" });
    expect(key).toHaveAttribute("data-main-key");
    await page.user.click(key);
    await waitFor(() =>
      expect(
        engine.requests.filter((request) => request.method === "approval.decide"),
      ).toHaveLength(1),
    );
    expect(
      engine.requests.find((request) => request.method === "approval.decide")?.params,
    ).toMatchObject({ approval_id: POST.id, decision: "approve", by: "pressed" });
  });

  it("with its app lost again: the first sentence alone, and Reconnect Slack, no “now” key", async () => {
    const { card } = await openReturned({ lost: true });
    await within(card).findByText("This didn't post.");
    expect(within(card).queryByText(/Slack is back/)).toBeNull();
    const main = card.querySelectorAll("[data-main-key]");
    expect(main).toHaveLength(1);
    expect(main[0]).toHaveTextContent("Reconnect Slack");
    expect(
      within(card)
        .getAllByRole("button")
        .filter((key) => / now$/.test(key.textContent ?? "") && key.textContent !== "Not now"),
    ).toEqual([]);
  });

  it("a press on Post now decides it once, pressed, at its current revision", async () => {
    const { engine, page, card } = await openReturned({
      card: { ...POST, content_revision: 3 },
    });
    await page.user.click(within(card).getByRole("button", { name: "Post now" }));
    await waitFor(() =>
      expect(
        engine.requests.filter((request) => request.method === "approval.decide"),
      ).toHaveLength(1),
    );
    const [decided] = engine.requests.filter((request) => request.method === "approval.decide");
    expect(decided?.params).toMatchObject({
      approval_id: POST.id,
      decision: "approve",
      by: "pressed",
      expected_revision: 3,
    });
  });

  it("its row's second line is the reminder", async () => {
    const { engine, slack } = slackEngine();
    const older: ApprovalCard = {
      ...POST,
      id: "card-older",
      summary: "Slack to #deals: Older",
      heading: "Post the older one",
      proposed_at: POST.proposed_at - 60,
    };
    engine.cards.set(POST.id, structuredClone(POST));
    engine.cards.set(older.id, marked(structuredClone(older), slack.id));
    const page = await openMainWindow({ engine });
    await railTo(page.user, /^Needs you/);
    await screen.findByRole("region", { name: cardOf(POST.summary) });
    const row = await screen.findByRole("button", { name: /Post the older one/ });
    expect(row).toHaveTextContent("This didn't post. Slack is back.");
  });

  // Code review of PR #312: a returned card is kept out of its group (Q-R9), but the list looked
  // its group up by its group id, found the group the other two still make, and skipped it as
  // not that group's head: the card the user must say yes to again had no row anywhere.
  it("still has its own row when the rest of its group stays a group", async () => {
    const { engine, slack } = slackEngine();
    const group = "session-1|slack.send|slack";
    const post = (id: string, heading: string, minutesAgo: number): ApprovalCard => ({
      ...POST,
      id,
      summary: `Slack to #deals: ${heading}`,
      heading,
      group,
      proposed_at: POST.proposed_at - minutesAgo * 60,
    });
    engine.cards.set("card-a", structuredClone(post("card-a", "First post", 1)));
    engine.cards.set("card-b", structuredClone(post("card-b", "Second post", 2)));
    engine.cards.set("card-c", marked(post("card-c", "Returned post", 3), slack.id));
    const page = await openMainWindow({ engine });
    await railTo(page.user, /^Needs you/);

    // The other two are still one group, drawn once.
    await screen.findByText(/First post/);
    const returned = await screen.findByRole("button", { name: /Returned post/ });
    expect(returned).toHaveTextContent("This didn't post. Slack is back.");
  });
});

describe("a returned card in a chat while its app is still lost (V18)", () => {
  async function openInChat() {
    const { engine, slack } = slackEngine({ lost: true });
    const page = await openMainWindow({ engine });
    await page.user.type(messageBox(), "Tell #deals the pilot starts Monday{Enter}");
    const run = await engine.nextRun();
    const card = marked(
      { ...structuredClone(POST), place: "chat", session_id: run.sessionId },
      slack.id,
    );
    await engineDoes(() => {
      run.proposeCard("call-post", card);
      run.complete("");
    });
    const shown = await screen.findByRole("region", { name: cardOf(POST.summary) });
    return { engine, page, card: shown };
  }

  it("says only that it didn't post, keeps its Post now key, and invites no spoken Post", async () => {
    const { card } = await openInChat();
    await within(card).findByText("This didn't post.");
    expect(within(card).queryByText(/Slack is back/)).toBeNull();
    expect(within(card).getByRole("button", { name: "Post now" })).toBeVisible();
    expect(card.querySelector("[data-card-say]")?.textContent ?? "").not.toContain("“Post”");
  });

  it("refuses a spoken yes at once with Reconnect Slack first, deciding nothing", async () => {
    const { engine, page, card } = await openInChat();
    act(() => show(POST.id));
    await within(card).findByText("This didn't post.");
    expect(await page.say("post")).toMatchObject({
      kind: "refused",
      notice: "Reconnect Slack first.",
    });
    await waitFor(() =>
      expect(engine.requests.filter((request) => request.method === "approval.decide")).toEqual([]),
    );
  });
});

describe("a returned card in a chat beside a newer lit thing (R189)", () => {
  it("is unlit: its Send now is quiet, in the same place, with no say line", async () => {
    const engine = new FakeEngine();
    const google = engine.connect("vivek@esoteria.ai");
    const page = await openMainWindow({ engine });
    await page.user.type(messageBox(), "Follow up with Lee and Priya{Enter}");
    const run = await engine.nextRun();
    const email = (id: string, to: string, minutesAgo: number): ApprovalCard => ({
      ...structuredClone(PRICING_DRAFT),
      id,
      kind: "email.send",
      account: "vivek@esoteria.ai",
      summary: `Email to ${to}: Following up`,
      heading: `Email ${to}`,
      place: "chat",
      session_id: run.sessionId,
      status: "pending",
      yes_word: "Send",
      group: null,
      proposed_at: Date.now() / 1000 - minutesAgo * 60,
    });
    await engineDoes(() => {
      run.proposeCard("call-old", marked(email("card-lee", "lee@hooli.com", 9), google.id));
      run.proposeCard("call-new", email("card-priya", "priya@acme.com", 1));
      run.complete("They wait for your Send.");
    });
    const returned = await screen.findByRole("region", {
      name: cardOf("Email to lee@hooli.com: Following up"),
    });
    const newer = await screen.findByRole("region", {
      name: cardOf("Email to priya@acme.com: Following up"),
    });
    await waitFor(() => expect(document.querySelector(".dotlight")?.contains(newer)).toBe(true));
    const sendNow = within(returned).getByRole("button", { name: "Send now" });
    expect(sendNow).not.toHaveAttribute("data-main-key");
    expect(sendNow).toBeVisible();
    expect(returned.querySelector("[data-card-say]")).toBeNull();
    expect(document.querySelectorAll("[data-main-key]")).toHaveLength(1);

    // Lit by a press on its body, the same key turns black, its say line printing “Send”.
    act(() => sendNow.focus());
    await waitFor(() => expect(document.querySelector(".dotlight")?.contains(returned)).toBe(true));
    expect(sendNow).toHaveAttribute("data-main-key");
    expect(returned.querySelector("[data-card-say]")?.textContent).toContain("“Send”");
  });
});

// ESO-536, driven: a held action through Company CRM came back waiting when its yes found the
// connection lost, and read "This failed." beside its Allow once now. A held action says what it
// waits on, then that its yes runs it once the connection is back; a draft keeps its words (above).
describe("a returned held action through a custom connector", () => {
  const CRM: ApprovalCard = {
    ...structuredClone(POST),
    id: "card-crm",
    kind: "tool.action",
    account: "Company CRM",
    summary: "Run find contact in Company CRM",
    heading: "Allow Atlas to run find contact in Company CRM?",
    yes_word: "Allow once",
    no_word: "Deny",
    always_allow: true,
    slack: null,
    tool_action: { app: "Company CRM", lines: [{ label: "Name", value: "Priya" }] },
  };
  const crm = (state: McpConnectionView["state"]): McpConnectionView => ({
    id: "conn-crm",
    name: "Company CRM",
    url: "https://tools.example/mcp",
    auth: "anonymous",
    state,
    problem: state === "connected" ? null : "Sign in again from Connectors.",
    generation: 1,
    revision: 1,
    checked_at: 0,
    tools: [],
  });
  const returned = marked(sayingNotWent(CRM, "Failed"), "conn-crm");

  it("says it waits on the reconnect, then that Allow once now runs it", () => {
    const readAt = Date.now() / 1000;
    const back = { connections: [crm("connected")], readAt };
    expect(failedBeforeWords(returned, [], { readAt, waitsOn: "Company CRM" })).toBe(
      "Waiting until you reconnect Company CRM.",
    );
    expect(failedBeforeWords(returned, [], { readAt, customs: back })).toBe(
      "Company CRM is back. Allow once now runs it.",
    );
    expect(failedBeforeWords(returned, [], { readAt })).toBe("This failed.");
    // Custom connections read before the card came back still list Company CRM as it was.
    const stale = { ...back, readAt: (returned.failed_before?.at ?? 0) - 1 };
    expect(failedBeforeWords(returned, [], { readAt, customs: stale })).toBe("This failed.");
  });

  it("in a chat: waits on Company CRM, then says Allow once now runs it after its Reconnect", async () => {
    const engine = new FakeEngine();
    let state: McpConnectionView["state"] = "needs_reconnect";
    engine.handlers["mcp.list"] = (_, { answer }) => answer({ connections: [crm(state)] });
    const page = await openMainWindow({ engine });
    await page.user.type(messageBox(), "Update Priya in Company CRM{Enter}");
    const run = await engine.nextRun();
    await engineDoes(() => {
      run.proposeCard("call-crm", { ...returned, place: "chat", session_id: run.sessionId });
      run.complete("");
    });
    const card = await screen.findByRole("region", { name: cardOf(CRM.summary) });
    await within(card).findByText("Waiting until you reconnect Company CRM.");
    expect(within(card).queryByText("This failed.")).toBeNull();
    expect(within(card).getByRole("button", { name: "Allow once now" })).toBeVisible();

    state = "connected";
    for (const socket of engine.sockets)
      socket.deliver({
        jsonrpc: "2.0",
        method: "event",
        params: { type: "connections.changed", payload: {} },
      });
    await within(card).findByText("Company CRM is back. Allow once now runs it.");
  });
});
