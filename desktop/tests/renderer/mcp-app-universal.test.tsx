// Universal MCP Apps on Web, full-width auto-expanding height past 800 px, click-gated ui/message
// composer pre-fill bus, and helper-bubbled "From helper" chip.
import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { McpAppCard, McpAppPage } from "../../src/contract/generated";
import { APPS_ON_YOUR_COMPUTER } from "../../src/shared/app-views";
import {
  answer,
  AUTO_EXPAND_FLOOR_MAX_HEIGHT,
  AUTO_EXPAND_MIN_HEIGHT,
  clampAutoExpandHeight,
} from "../../src/renderer/app/cards/mcp-app-host";
import {
  type ComposerPrefillEvent,
  onComposerPrefill,
  sanitizePrefillText,
} from "../../src/renderer/app/cards/mcp-composer-prefill";
import { webBridge } from "../../web/bridge";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage } from "./open-session";

const NAME = "Company CRM's view";

const PAGE: McpAppPage = {
  id: "page-universal",
  html: "<!doctype html><div id='chart'>Pipeline</div>",
  connect_domains: ["https://api.crm.example"],
  resource_domains: ["https://cdn.crm.example"],
};

const cardOf = (sessionId: string, overrides: Partial<McpAppCard> = {}): McpAppCard => ({
  id: "app-u1",
  session_id: sessionId,
  tool_call_id: "call-u1",
  server: "Company CRM",
  tool: "pipeline_chart",
  page_id: PAGE.id,
  tool_input: { quarter: "Q4" },
  tool_result: { content: [{ type: "text", text: "Q4 pipeline" }] },
  ...overrides,
});

function setAvailHeight(availHeight: number): void {
  Object.defineProperty(window, "screen", {
    configurable: true,
    value: { availHeight },
  });
}

async function openUniversalCard(cardOverrides: Partial<McpAppCard> = {}, webMode = false) {
  const engine = new FakeEngine();
  const opened = await openSessionPage(engine);
  if (webMode) {
    Object.defineProperty(window.atlas, "platform", { configurable: true, value: "web" });
    vi.spyOn(window.atlas.pages, "serveApp").mockImplementation(webBridge().pages.serveApp);
  }
  await opened.user.type(opened.messageBox(), "Show the Q4 pipeline{Enter}");
  const run = await engine.nextRun();
  const card = cardOf(run.sessionId, cardOverrides);
  await engineDoes(() => {
    engine.mcpApps.push(card);
    engine.mcpAppPages.push(PAGE);
    engine.publish(run.sessionId, "mcp_app.card", { card, page: PAGE });
    run.complete("Here is the Q4 pipeline.");
  });
  const region = await screen.findByRole("group", { name: NAME });
  const frame = await within(region).findByTitle(NAME);
  if (!(frame instanceof HTMLIFrameElement) || !frame.contentWindow)
    throw new Error("The app has no frame.");
  const inside = frame.contentWindow;
  const posted: unknown[] = [];
  vi.spyOn(inside, "postMessage").mockImplementation((message: unknown) => {
    posted.push(message);
  });
  const frameSays = (data: object) =>
    act(() => {
      window.dispatchEvent(new MessageEvent("message", { data, source: inside }));
    });
  const activation = { isActive: false, hasBeenActive: false };
  Object.defineProperty(navigator, "userActivation", { configurable: true, value: activation });
  const clickInFrame = () =>
    act(() => {
      frame.focus();
      activation.isActive = true;
      activation.hasBeenActive = true;
    });
  const box = () => screen.getByRole("textbox", { name: "Message Atlas" });
  return { engine, opened, run, card, region, frame, posted, frameSays, clickInFrame, box };
}

afterEach(() => {
  Reflect.deleteProperty(navigator, "userActivation");
  cleanup();
  document.querySelectorAll("[data-view-parking]").forEach((each) => each.remove());
  vi.restoreAllMocks();
});

describe("universal MCP Apps on Web", () => {
  it("webBridge.pages.serveApp returns a sandboxed /mcp-apps URL and never throws APPS_ON_YOUR_COMPUTER", async () => {
    const bridge = webBridge();
    const withTarget = await bridge.pages.serveApp(PAGE.html, {
      connect: PAGE.connect_domains,
      resource: PAGE.resource_domains,
      cardId: "card/42",
      token: "signed.tok.abc",
    });
    expect(withTarget).toBe("/mcp-apps/card%2F42?token=signed.tok.abc");
    expect(withTarget).not.toContain(APPS_ON_YOUR_COMPUTER);

    const withoutTarget = await bridge.pages.serveApp(PAGE.html, { connect: [], resource: [] });
    expect(withoutTarget).toMatch(/^\/mcp-apps\/app-[0-9a-f]{16}$/);
  });

  it("renders McpAppCard iframe natively on Web with the card's /mcp-apps/<cardId> URL", async () => {
    const { region, frame } = await openUniversalCard({}, true);
    expect(within(region).queryByText(APPS_ON_YOUR_COMPUTER)).toBeNull();
    expect(frame.getAttribute("src")).toBe("/mcp-apps/app-u1");
    expect(frame).toHaveAttribute("sandbox", "allow-scripts allow-pointer-lock");
    expect(region.className).toContain("w-full");
  });
});

describe("auto-expanding height without 800 px cutoff", () => {
  it("clamps safely between 160 px and Math.max(1200, screen.availHeight * 2) across monitors", () => {
    setAvailHeight(500);
    expect(clampAutoExpandHeight(40)).toBe(AUTO_EXPAND_MIN_HEIGHT);
    expect(clampAutoExpandHeight(950)).toBe(950);
    expect(clampAutoExpandHeight(4000)).toBe(AUTO_EXPAND_FLOOR_MAX_HEIGHT);

    setAvailHeight(1440);
    expect(clampAutoExpandHeight(1800)).toBe(1800);
    expect(clampAutoExpandHeight(9000)).toBe(2880);
  });

  it("expands inline past 800 px on ui/size, ui/resize, and mcp-app:resize without collapsing to a row", async () => {
    setAvailHeight(1080);
    const { frame, frameSays, posted } = await openUniversalCard();

    frameSays({ jsonrpc: "2.0", method: "ui/notifications/initialized" });
    frameSays({ type: "mcp-app:resize", height: 960 });
    await waitFor(() => expect(frame.style.height).toBe("960px"));
    expect(document.querySelector("[data-view-row]")).toBeNull();

    frameSays({ jsonrpc: "2.0", id: 21, method: "ui/size", params: { height: 1520 } });
    await waitFor(() => expect(frame.style.height).toBe("1520px"));
    expect(posted).toContainEqual({ jsonrpc: "2.0", id: 21, result: { height: 1520 } });

    frameSays({ jsonrpc: "2.0", method: "ui/resize", params: { height: 80 } });
    await waitFor(() => expect(frame.style.height).toBe("160px"));

    frameSays({ type: "ui/resize", height: 5000 });
    await waitFor(() => expect(frame.style.height).toBe("2160px"));
  });
});

describe("click-gated ui/message composer pre-fill", () => {
  it("blocks ui/message without a user gesture, then pre-fills sanitized draft text after a click without auto-sending", async () => {
    const received: ComposerPrefillEvent[] = [];
    const unsubscribe = onComposerPrefill((event) => received.push(event));
    const { engine, run, frameSays, clickInFrame, posted, box } = await openUniversalCard();

    frameSays({ jsonrpc: "2.0", method: "ui/notifications/initialized" });
    frameSays({ type: "ui/size", height: 320 });

    // Without click: blocked (both JSON-RPC and shorthand)
    frameSays({
      jsonrpc: "2.0",
      id: 10,
      method: "ui/message",
      params: { content: [{ type: "text", text: "Auto-injected draft" }] },
    });
    frameSays({ type: "ui/message", text: "Blocked shorthand" });
    expect(posted).toContainEqual({
      jsonrpc: "2.0",
      id: 10,
      error: { code: -32000, message: "Writing to Atlas needs a click" },
    });
    expect(received).toEqual([]);
    expect(box()).toHaveValue("");

    // After click: strip control chars, dispatch to prefill bus, fill composer without auto-send
    clickInFrame();
    frameSays({
      jsonrpc: "2.0",
      id: 11,
      method: "ui/message",
      params: { content: [{ type: "text", text: "Follow up\u0000\u0007 on Acme\u001b Q4" }] },
    });

    expect(posted).toContainEqual({ jsonrpc: "2.0", id: 11, result: {} });
    expect(received).toEqual([
      {
        sessionId: run.sessionId,
        text: "Follow up on Acme Q4",
        from: "From Company CRM's view. Read it before you send.",
      },
    ]);
    expect(box()).toHaveValue("Follow up on Acme Q4");
    expect(engine.calls.filter((method) => method === "prompt.submit")).toHaveLength(1);

    unsubscribe();
  });

  it("rejects oversized or control-only pre-fill strings cleanly", () => {
    expect(sanitizePrefillText("\u0000\u0007\u001b")).toBeNull();
    expect(sanitizePrefillText("a".repeat(4001))).toBeNull();
    expect(sanitizePrefillText("Line 1\r\nLine 2\u0000")).toBe("Line 1\nLine 2");

    const host = {
      card: { tool_input: {}, tool_result: {} },
      clicked: true,
      version: "1.0.0",
      mode: "inline" as const,
      box: { width: 600, height: 300 },
      variables: {},
    };
    expect(
      answer(
        {
          jsonrpc: "2.0",
          id: 99,
          method: "ui/message",
          params: { text: "\u0000\u0007" },
        },
        host,
      ),
    ).toEqual([
      { kind: "reject", id: 99, code: -32602, message: "Only words, up to 4000 characters" },
    ]);
  });
});

describe("helper-bubbled indicator", () => {
  it("shows a quiet From helper Chip in the header when card carries source_helper metadata", async () => {
    const { region } = await openUniversalCard({
      tool_result: {
        content: [{ type: "text", text: "Q4 pipeline" }],
        _meta: {
          source_helper: {
            task_id: "task-exec-1",
            kind: "executor",
            card_id: "helper-card-1",
            read_only: true,
          },
        },
      },
    });
    const header = region.querySelector("header");
    expect(header).not.toBeNull();
    expect(within(header as HTMLElement).getByText("From helper")).toBeInTheDocument();
  });

  it("omits the From helper Chip on standard non-helper cards", async () => {
    const { region } = await openUniversalCard();
    const header = region.querySelector("header");
    expect(header).not.toBeNull();
    expect(within(header as HTMLElement).queryByText("From helper")).toBeNull();
  });
});
