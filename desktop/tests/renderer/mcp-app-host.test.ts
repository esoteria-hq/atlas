// What Atlas's window answers an MCP App card's frame, as Grok Bot's host does: the app starts,
// hears the tool's input and answer, resizes within bounds, and opens a link or calls a tool only
// right after the user's click in it.
import { describe, expect, it } from "vitest";
import { answer, PROTOCOL_VERSION } from "../../src/renderer/app/cards/mcp-app-host";

const card = {
  tool_input: { name: "Priya" },
  tool_result: {
    content: [{ type: "text", text: "Priya, Pilot" }],
    structuredContent: { name: "Priya", stage: "Pilot" },
    _meta: { "crm/record": "c-1" },
  },
};
const host = (clicked = false) => ({
  card,
  clicked,
  version: "0.1.4",
  mode: "inline" as const,
  box: { width: 600, height: 240 },
  variables: {},
});
const ask = (id: number, method: string, params: Record<string, unknown> = {}) => ({
  jsonrpc: "2.0",
  id,
  method,
  params,
});
const tell = (method: string, params: Record<string, unknown> = {}) => ({
  jsonrpc: "2.0",
  method,
  params,
});

describe("an MCP App card's host", () => {
  it("starts the app as Atlas, inline, in the app's theme", () => {
    expect(answer(ask(1, "ui/initialize"), host())).toEqual([
      { kind: "listed", modes: ["inline"] },
      {
        kind: "respond",
        id: 1,
        result: {
          protocolVersion: PROTOCOL_VERSION,
          hostCapabilities: { openLinks: {}, serverTools: {}, message: { text: {} } },
          hostInfo: { name: "Atlas", version: "0.1.4" },
          hostContext: expect.objectContaining({ theme: "light", displayMode: "inline" }),
        },
      },
    ]);
  });

  it("tells a ready app the tool's input and its answer", () => {
    expect(answer(tell("ui/notifications/initialized"), host())).toEqual([
      { kind: "initialized" },
      {
        kind: "notify",
        method: "ui/notifications/tool-input",
        params: { arguments: card.tool_input },
      },
      {
        kind: "notify",
        method: "ui/notifications/tool-result",
        // The server's CallToolResult, unchanged.
        params: card.tool_result,
      },
    ]);
  });

  it("answers a display mode ask with the mode the view is in, under the spec's one key", () => {
    // SEP-1865, ui/request-display-mode's Success Response: { mode }.
    const [said] = answer(ask(5, "ui/request-display-mode", { mode: "fullscreen" }), host(true));
    expect(said).toMatchObject({ kind: "respond", id: 5 });
    const result = said?.kind === "respond" ? said.result : {};
    expect(Object.keys(result)).toEqual(["mode"]);
    expect(result["mode"]).toBe("inline");
  });

  it("hears the view's own height, whole pixels; the slot decides how much of it shows", () => {
    expect(answer(tell("ui/notifications/size-changed", { height: 312.4 }), host())).toEqual([
      { kind: "resize", height: 313 },
    ]);
    expect(answer(tell("ui/notifications/size-changed", { height: 5000 }), host())).toEqual([
      { kind: "resize", height: 5000 },
    ]);
    expect(answer(tell("ui/notifications/size-changed", { height: -1 }), host())).toEqual([]);
  });

  it("calls a tool or opens a link only right after the user's click in the app", () => {
    const call = ask(7, "tools/call", { name: "find_contact", arguments: { name: "Arjun" } });
    const link = ask(8, "ui/open-link", { url: "https://crm.example/priya" });

    expect(answer(call, host())).toEqual([
      { kind: "reject", id: 7, code: -32000, message: "Calling a tool needs a click in the app" },
    ]);
    expect(answer(link, host())).toEqual([
      { kind: "reject", id: 8, code: -32000, message: "Opening a link needs a click in the app" },
    ]);
    expect(answer(call, host(true))).toEqual([
      { kind: "call-tool", id: 7, name: "find_contact", arguments: { name: "Arjun" } },
    ]);
    expect(answer(link, host(true))).toEqual([
      { kind: "open-link", id: 8, url: "https://crm.example/priya" },
    ]);
  });

  it("refuses a link that isn't the web, arguments that aren't plain JSON, and any other ask", () => {
    expect(
      answer(ask(1, "ui/open-link", { url: "file:///etc/passwd" }), host(true))[0],
    ).toMatchObject({ kind: "reject", message: "Invalid URL" });
    expect(
      answer(ask(2, "tools/call", { name: "x", arguments: { when: new Date() } }), host(true))[0],
    ).toMatchObject({ kind: "reject", message: "Invalid tool call" });
    expect(answer(ask(3, "ui/open-modal", { text: "hi" }), host(true))).toEqual([
      { kind: "reject", id: 3, code: -32601, message: "Unsupported method: ui/open-modal" },
    ]);
    expect(answer({ method: "ping", id: 4 }, host())).toEqual([]);
  });
});
