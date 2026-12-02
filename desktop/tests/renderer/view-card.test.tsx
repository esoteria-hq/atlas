// A view's card in a chat (FIX-SPEC-R6 S28): Atlas's one head line with the connection's name and
// never the tool's, few words of Atlas's own, one frame for a kind however many views it sent,
// and no frame for a card far from view.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { McpAppCard, McpAppPage } from "../../src/contract/generated";
import { START_MS } from "../../src/renderer/app/views/view-keeper";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage } from "./open-session";

const PAGE: McpAppPage = {
  id: "page-1",
  html: "<!doctype html><p>demo</p>",
  connect_domains: [],
  resource_domains: [],
};
const cardOf = (sessionId: string, n: number, server = "Company CRM"): McpAppCard => ({
  id: `app-${n}`,
  session_id: sessionId,
  tool_call_id: `call-${n}`,
  server,
  tool: "find_contact_tool",
  page_id: PAGE.id,
  tool_input: {},
  tool_result: {},
});

async function chatWithViews(count: number, servers?: (n: number) => string) {
  const engine = new FakeEngine();
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Show me the CRM{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    for (let n = 1; n <= count; n += 1) {
      const card = cardOf(run.sessionId, n, servers?.(n));
      engine.mcpApps.push(card);
      engine.publish(run.sessionId, "mcp_app.card", { card, page: PAGE });
    }
    engine.mcpAppPages.push(PAGE);
    run.complete("Here it is.");
  });
  return { engine, run, opened };
}

afterEach(() => {
  Reflect.deleteProperty(window, "IntersectionObserver");
  vi.useRealTimers();
});

it("serves the view's page again on Try again, as main may have let its address go", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const { opened } = await chatWithViews(1);
  const serveApp = vi.spyOn(window.atlas.pages, "serveApp");
  const frame = await waitFor(() => {
    const kept = document.querySelector<HTMLIFrameElement>("iframe[data-view]");
    if (!kept) throw new Error("no frame yet");
    return kept;
  });
  // Main answers the address no more: the page loads, and the view never starts.
  act(() => frame.dispatchEvent(new Event("load")));
  await act(() => vi.advanceTimersByTimeAsync(START_MS));
  const view = screen.getByRole("group", { name: "Company CRM's view" });
  await opened.user.click(await within(view).findByRole("button", { name: "Try again" }));
  await waitFor(() => expect(serveApp).toHaveBeenCalledOnce());
  const servedAgain = await serveApp.mock.results[0]?.value;
  await waitFor(() => expect(frame.getAttribute("src")).toBe(servedAgain));
  expect(document.querySelector("iframe[data-view]")).toBe(frame);
});

it("heads the view with its connection's name, never the tool's, and few words of its own", async () => {
  await chatWithViews(1);
  const card = await screen.findByRole("group", { name: "Company CRM's view" });
  expect(within(card).getByText("Company CRM")).toBeTruthy();
  expect(card.textContent).not.toContain("find_contact_tool");
  expect(document.body.textContent).not.toContain("find_contact_tool");
  // Atlas's own words on the card: the name, and the sr-only opening line at most.
  const shown = (card.querySelector("header")?.textContent ?? "").trim().split(/\s+/);
  expect(shown.length).toBeLessThanOrEqual(3);
});

it("mounts one frame for five views of one kind and draws the four older as rows", async () => {
  await chatWithViews(5);
  await waitFor(() => expect(document.querySelectorAll("iframe[data-view]")).toHaveLength(1));
  expect(document.querySelectorAll("[data-view-row]")).toHaveLength(4);
});

it("mounts three frames for six kinds of view", async () => {
  await chatWithViews(6, (n) => `Server ${n}`);
  await waitFor(() => expect(document.querySelectorAll("iframe[data-view]")).toHaveLength(3));
  expect(document.querySelectorAll("[data-view-row]")).toHaveLength(3);
});

it("mounts no frame for a card far from view, until it comes within two screens", async () => {
  const watched: { fire: (near: boolean) => void }[] = [];
  class Watch {
    constructor(private readonly heard: IntersectionObserverCallback) {
      watched.push({
        fire: (near) =>
          this.heard([{ isIntersecting: near } as IntersectionObserverEntry], this as never),
      });
    }
    observe = vi.fn();
    disconnect = vi.fn();
  }
  Object.defineProperty(window, "IntersectionObserver", { configurable: true, value: Watch });
  await chatWithViews(1);
  await screen.findByRole("group", { name: "Company CRM's view" }).catch(() => null);
  await waitFor(() => expect(watched.length).toBeGreaterThan(0));
  expect(document.querySelectorAll("iframe[data-view]")).toHaveLength(0);
  act(() => watched.forEach((each) => each.fire(true)));
  await waitFor(() => expect(document.querySelectorAll("iframe[data-view]")).toHaveLength(1));
});
