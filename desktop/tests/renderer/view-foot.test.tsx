// Atlas answers for a view (FIX-SPEC-R6 S32) and what a view says back (S33): a refused change
// is said under the view in the engine's words with Ask Atlas, which fills only an empty box and
// never sends; words a view offers after a click land in the box unsent with a line over them.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { McpAppCard, McpAppPage } from "../../src/contract/generated";
import { TEARDOWN_MS } from "../../src/renderer/app/views/view-keeper";
import {
  ASK_IN_THE_CHAT_OPENING,
  DID_NOT_ANSWER_ENDING,
} from "../../src/renderer/app/views/view-words";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage } from "./open-session";

const PAGE: McpAppPage = {
  id: "p",
  html: "<p>demo</p>",
  connect_domains: [],
  resource_domains: [],
};
const REFUSED =
  "This changes something in Company CRM. Ask Atlas in the chat to do it, so you can review it.";

async function viewInTheChat() {
  const engine = new FakeEngine();
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Show the deals{Enter}");
  const run = await engine.nextRun();
  const card: McpAppCard = {
    id: "app-1",
    session_id: run.sessionId,
    tool_call_id: "call-1",
    server: "Company CRM",
    tool: "deals",
    page_id: PAGE.id,
    tool_input: {},
    tool_result: {},
  };
  await engineDoes(() => {
    engine.mcpApps.push(card);
    engine.mcpAppPages.push(PAGE);
    engine.publish(run.sessionId, "mcp_app.card", { card, page: PAGE });
    run.complete("Here they are.");
  });
  const frame = await waitFor(() => {
    const found = document.querySelector<HTMLIFrameElement>("iframe[data-view]");
    if (!found?.contentWindow) throw new Error("no frame");
    return found;
  });
  const posted: Record<string, unknown>[] = [];
  const inside = frame.contentWindow as Window;
  inside.postMessage = (message: unknown) => void posted.push(message as Record<string, unknown>);
  const says = (data: object) =>
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", { data: { jsonrpc: "2.0", ...data }, source: inside }),
      );
    });
  const click = () =>
    act(() => {
      Object.defineProperty(navigator, "userActivation", {
        configurable: true,
        value: { isActive: true, hasBeenActive: true },
      });
      frame.focus();
    });
  await says({ id: 1, method: "ui/initialize", params: {} });
  await says({ method: "ui/notifications/initialized" });
  await says({ method: "ui/notifications/size-changed", params: { height: 220 } });
  const box = () => screen.getByRole("textbox", { name: "Message Atlas" });
  return { engine, opened, run, frame, posted, says, click, box };
}

afterEach(async () => {
  Reflect.deleteProperty(navigator, "userActivation");
  cleanup();
  await new Promise((done) => setTimeout(done, TEARDOWN_MS + 50));
  document.querySelectorAll("[data-view-parking]").forEach((each) => each.remove());
});

it("reads the refusal by the engine's own opening words and ending", () => {
  const python = readFileSync(join(__dirname, "../../../atlas/api/mcp_app_cards.py"), "utf8");
  const said = /ASK_IN_THE_CHAT = \(\s*"([^"]+)"/.exec(python)?.[1] ?? "";
  expect(said.replace("{server}", "Company CRM")).toBe(REFUSED);
  expect(said.startsWith(ASK_IN_THE_CHAT_OPENING)).toBe(true);
  expect(python).toContain(`{card.server}${DID_NOT_ANSWER_ENDING}`);
});

it("says a refused change under the view in the engine's words; Ask Atlas fills an empty box and sends nothing", async () => {
  const { engine, opened, says, click, box } = await viewInTheChat();
  engine.mcpAppAnswer = { refused: REFUSED };
  await click();
  await says({ id: 7, method: "tools/call", params: { name: "save_status", arguments: {} } });
  const card = screen.getByRole("group", { name: "Company CRM's view" });
  const line = await within(card).findByText(REFUSED);
  expect(line.closest("[role='status']")).toBeTruthy();
  const sentBefore = document.querySelectorAll("article[data-role='rep']").length;
  await opened.user.click(within(card).getByRole("button", { name: "Ask Atlas" }));
  expect(box()).toHaveValue("In Company CRM: ");
  expect(document.activeElement).toBe(box());
  expect(document.querySelectorAll("article[data-role='rep']")).toHaveLength(sentBefore);
  // A draft in the box is kept.
  await opened.user.clear(box());
  await opened.user.type(box(), "my own words");
  await opened.user.click(within(card).getByRole("button", { name: "Ask Atlas" }));
  expect(box()).toHaveValue("my own words");
  // A message sent takes the line away.
  await opened.user.type(box(), "{Enter}");
  await waitFor(() => expect(within(card).queryByText(REFUSED)).toBeNull());
});

it("puts the words a view offers after a click in the empty box, unsent, under its line", async () => {
  const { says, click, box, posted } = await viewInTheChat();
  // No click: refused, and nothing changes.
  await says({
    id: 3,
    method: "ui/message",
    params: { role: "user", content: [{ type: "text", text: "Why did Acme drop?" }] },
  });
  expect(posted.find((each) => each["id"] === 3)).toHaveProperty("error");
  expect(box()).toHaveValue("");
  await click();
  await says({
    id: 4,
    method: "ui/message",
    params: { role: "user", content: [{ type: "text", text: "Why did Acme drop?" }] },
  });
  expect(posted.find((each) => each["id"] === 4)).toEqual({ jsonrpc: "2.0", id: 4, result: {} });
  expect(box()).toHaveValue("Why did Acme drop?");
  expect(screen.getByText("From Company CRM's view. Read it before you send.")).toBeTruthy();
  // With words in the box, a second offer is refused and the words stay.
  await click();
  await says({
    id: 5,
    method: "ui/message",
    params: { role: "user", content: [{ type: "text", text: "Other" }] },
  });
  expect(posted.find((each) => each["id"] === 5)).toHaveProperty("error");
  expect(box()).toHaveValue("Why did Acme drop?");
  // Too long, or not words: refused.
  await says({
    id: 6,
    method: "ui/message",
    params: { content: [{ type: "text", text: "x".repeat(4001) }] },
  });
  await says({ id: 8, method: "ui/message", params: { content: [{ type: "image", data: "" }] } });
  expect(posted.find((each) => each["id"] === 6)).toHaveProperty("error");
  expect(posted.find((each) => each["id"] === 8)).toHaveProperty("error");
});

it("drops the view's line once its words leave the box, so the user's own next words wear none", async () => {
  const { opened, says, click, box } = await viewInTheChat();
  const line = "From Company CRM's view. Read it before you send.";
  await click();
  await says({
    id: 4,
    method: "ui/message",
    params: { role: "user", content: [{ type: "text", text: "Why did Acme drop?" }] },
  });
  expect(screen.getByText(line)).toBeTruthy();
  await opened.user.clear(box());
  await opened.user.type(box(), "my own words");
  expect(screen.queryByText(line)).toBeNull();
  await opened.user.clear(box());
  await click();
  await says({
    id: 5,
    method: "ui/message",
    params: { role: "user", content: [{ type: "text", text: "Why did Acme drop?" }] },
  });
  await opened.user.type(box(), "{Enter}");
  await waitFor(() => expect(box()).toHaveValue(""));
  await opened.user.type(box(), "next message");
  expect(screen.queryByText(line)).toBeNull();
});

it("answers a shared context as unsupported while the engine cannot pass it on", async () => {
  const { says, click, posted } = await viewInTheChat();
  await click();
  await says({
    id: 9,
    method: "ui/update-model-context",
    params: { content: [{ type: "text", text: "filter: open" }] },
  });
  expect(posted.find((each) => each["id"] === 9)).toMatchObject({ error: { code: -32601 } });
});

it("draws what a view shared as one removable chip, from a fixture (views ask 32, not yet on the list)", async () => {
  const { render } = await import("@testing-library/react");
  const { ViewChip } = await import("../../src/renderer/app/views/ViewChip");
  let removed = 0;
  render(
    <ViewChip
      shared={{ server: "Company CRM", text: "Filter: open deals over $50k in the west region" }}
      onRemove={() => (removed += 1)}
    />,
  );
  expect(
    screen.getByText("From Company CRM's view · Filter: open deals over $50k in the west"),
  ).toBeTruthy();
  screen.getByRole("button", { name: "Don't send it" }).click();
  expect(removed).toBe(1);
});
