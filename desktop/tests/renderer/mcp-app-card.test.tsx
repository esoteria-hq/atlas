// An MCP App card in a chat: the app a custom MCP step answered with, under
// that reply, in a frame sandboxed to scripts alone on a sealed page opened to just the origins it
// declared, whose tool calls reach the engine only right after the user's click in it.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { McpAppCard, McpAppPage } from "../../src/contract/generated";
import { webBridge } from "../../web/bridge";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage } from "./open-session";

const NAME = "Company CRM's view";
const APPS_ON_YOUR_COMPUTER = "Apps show in Atlas on your computer.";

const PAGE: McpAppPage = {
  id: "page-1",
  html: "<!doctype html><div id='contact'></div>",
  connect_domains: ["https://api.crm.example"],
  resource_domains: ["https://cdn.crm.example"],
};
const resultOf = (name: string) => ({
  content: [{ type: "text", text: `{"name":"${name}"}` }],
});

const shown = (sessionId: string): McpAppCard => ({
  id: "app-1",
  session_id: sessionId,
  tool_call_id: "call-1",
  server: "Company CRM",
  tool: "find_contact",
  page_id: PAGE.id,
  tool_input: { name: "Priya" },
  tool_result: resultOf("Priya"),
});

async function appInTheChat() {
  const engine = new FakeEngine();
  const opened = await openSessionPage(engine);
  const serveApp = vi.spyOn(window.atlas.pages, "serveApp");
  await opened.user.type(opened.messageBox(), "Find Priya in our CRM{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    const card = shown(run.sessionId);
    engine.mcpApps.push(card);
    engine.mcpAppPages.push(PAGE);
    engine.publish(run.sessionId, "mcp_app.card", { card, page: PAGE });
    run.complete("Here's Priya.");
  });
  const region = within(await screen.findByRole("group", { name: NAME }));
  const frame = await region.findByTitle(NAME);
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
  Object.defineProperty(navigator, "userActivation", {
    configurable: true,
    value: activation,
  });
  const clickInFrame = () =>
    act(() => {
      frame.focus();
      activation.isActive = true;
      activation.hasBeenActive = true;
    });
  /** The click's activation runs out, as Chrome's does a few seconds after it. */
  const clickWearsOff = () => {
    activation.isActive = false;
  };
  return {
    engine,
    frame,
    serveApp,
    posted,
    frameSays,
    clickInFrame,
    clickWearsOff,
  };
}

afterEach(() => {
  Reflect.deleteProperty(navigator, "userActivation");
});

const callArjun = {
  jsonrpc: "2.0",
  id: 7,
  method: "tools/call",
  params: { name: "find_contact", arguments: { name: "Arjun" } },
};

it("shows the app under the reply in a frame sandboxed to scripts, opened to its origins alone", async () => {
  const { frame, serveApp } = await appInTheChat();

  expect(frame).toHaveAttribute("sandbox", "allow-scripts allow-pointer-lock");
  expect(frame).toHaveAttribute("referrerpolicy", "no-referrer");
  expect(frame.getAttribute("src")).toMatch(/^atlas-page:\/\//);
  expect(serveApp).toHaveBeenCalledWith("<!doctype html><div id='contact'></div>", {
    connect: ["https://api.crm.example"],
    resource: ["https://cdn.crm.example"],
  });
  const reply = frame.closest<HTMLElement>("article[data-role='atlas']");
  expect(reply && within(reply).getByText("Here's Priya.")).toBeTruthy();
});

it("tells the app its tool's answer once it is ready", async () => {
  const { posted, frameSays } = await appInTheChat();

  frameSays({ jsonrpc: "2.0", method: "ui/notifications/initialized" });

  expect(posted).toContainEqual({
    jsonrpc: "2.0",
    method: "ui/notifications/tool-result",
    params: resultOf("Priya"),
  });
});

it("sends the app's tool call to the engine only right after the user's click in it", async () => {
  const { engine, posted, frameSays, clickInFrame } = await appInTheChat();
  engine.mcpAppAnswer = { result: resultOf("Arjun") };

  frameSays(callArjun);
  expect(engine.mcpAppCalls).toEqual([]);
  expect(posted).toContainEqual({
    jsonrpc: "2.0",
    id: 7,
    error: { code: -32000, message: "Calling a tool needs a click in the app" },
  });

  clickInFrame();
  frameSays(callArjun);

  await waitFor(() =>
    expect(posted).toContainEqual({
      jsonrpc: "2.0",
      id: 7,
      result: resultOf("Arjun"),
    }),
  );
  expect(engine.mcpAppCalls).toEqual([
    {
      card_id: "app-1",
      name: "find_contact",
      arguments: { name: "Arjun" },
      user_activated: true,
    },
  ]);
});

it("lets the app make one call at a time", async () => {
  const { engine, posted, frameSays, clickInFrame } = await appInTheChat();
  engine.mcpAppAnswer = { result: resultOf("Arjun") };

  clickInFrame();
  frameSays(callArjun);
  frameSays({ ...callArjun, id: 8 });

  await waitFor(() =>
    expect(posted).toContainEqual({
      jsonrpc: "2.0",
      id: 7,
      result: resultOf("Arjun"),
    }),
  );
  expect(posted).toContainEqual({
    jsonrpc: "2.0",
    id: 8,
    error: { code: -32000, message: "The app's last call is still running" },
  });
  expect(engine.mcpAppCalls).toHaveLength(1);
});

it("gives one click a few calls, and the next click a few more", async () => {
  const { engine, posted, frameSays, clickInFrame, clickWearsOff } = await appInTheChat();
  engine.mcpAppAnswer = { result: resultOf("Arjun") };
  const answered = (id: number) =>
    waitFor(() => expect(posted.some((each) => (each as { id?: number }).id === id)).toBe(true));

  clickInFrame();
  for (const id of [1, 2, 3]) {
    frameSays({ ...callArjun, id });
    await answered(id);
  }
  frameSays({ ...callArjun, id: 4 });

  expect(posted).toContainEqual({
    jsonrpc: "2.0",
    id: 4,
    error: { code: -32000, message: "Click in the app again to do more" },
  });
  expect(engine.mcpAppCalls).toHaveLength(3);

  clickWearsOff();
  await waitFor(() => expect(engine.mcpAppCalls).toHaveLength(3));
  await new Promise((resolve) => setTimeout(resolve, 400));
  clickInFrame();
  frameSays({ ...callArjun, id: 5 });
  await answered(5);
  expect(engine.mcpAppCalls).toHaveLength(4);
});

it("passes the engine's refusal of a change back to the app in its words", async () => {
  const { engine, posted, frameSays, clickInFrame } = await appInTheChat();
  engine.mcpAppAnswer = {
    refused: "This changes something in Company CRM. Ask Atlas in the chat.",
  };

  clickInFrame();
  frameSays(callArjun);

  await waitFor(() =>
    expect(posted).toContainEqual({
      jsonrpc: "2.0",
      id: 7,
      error: {
        code: -32000,
        message: "This changes something in Company CRM. Ask Atlas in the chat.",
      },
    }),
  );
});

it("on the website says the view shows in Atlas on the user's computer, with nothing to try again", async () => {
  const engine = new FakeEngine();
  const opened = await openSessionPage(engine);
  vi.spyOn(window.atlas.pages, "serveApp").mockImplementation(webBridge().pages.serveApp);
  await opened.user.type(opened.messageBox(), "Find Priya in our CRM{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    const card = shown(run.sessionId);
    engine.mcpApps.push(card);
    engine.mcpAppPages.push(PAGE);
    engine.publish(run.sessionId, "mcp_app.card", { card, page: PAGE });
    run.complete("Here's Priya.");
  });

  const view = await screen.findByRole("group", { name: NAME });
  expect(await within(view).findByText(APPS_ON_YOUR_COMPUTER)).toBeInTheDocument();
  expect(within(view).queryByRole("button", { name: "Try again" })).toBeNull();
  expect(view.querySelector("iframe")).toBeNull();
});

it("ignores what any other window says", async () => {
  const { engine, posted, clickInFrame } = await appInTheChat();

  clickInFrame();
  act(() => {
    window.dispatchEvent(new MessageEvent("message", { data: callArjun, source: window }));
  });

  expect(engine.mcpAppCalls).toEqual([]);
  expect(posted).toEqual([]);
});
