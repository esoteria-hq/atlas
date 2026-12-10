// Main-process WebSockets negotiate RFC 7692 permessage-deflate via `ws`.
import { afterEach, describe, expect, it } from "vitest";
import { WebSocketServer } from "ws";
import { openDeflatedLineSocket, openDeflatedSocket } from "../../src/main/ws-socket";

const servers: WebSocketServer[] = [];

afterEach(async () => {
  await Promise.all(
    servers
      .splice(0)
      .map((server) => new Promise<void>((resolve) => server.close(() => resolve()))),
  );
});

async function startServer(): Promise<{
  url: string;
  extensions: string[];
  closeAll: (code: number) => void;
}> {
  const extensions: string[] = [];
  const server = new WebSocketServer({ port: 0, perMessageDeflate: true });
  servers.push(server);
  server.on("connection", (socket) => {
    extensions.push(socket.extensions);
    socket.on("message", (data, isBinary) => {
      if (!isBinary) socket.send(data.toString("utf8"));
    });
  });
  await new Promise<void>((resolve) => server.once("listening", resolve));
  const address = server.address();
  if (!address || typeof address === "string") throw new Error("unexpected server address");
  return {
    url: `ws://127.0.0.1:${address.port}/ws`,
    extensions,
    closeAll: (code) => {
      for (const client of server.clients) client.close(code);
    },
  };
}

describe("main-process deflated WebSockets", () => {
  it("negotiates permessage-deflate and delivers messages and close codes for EngineClient", async () => {
    const server = await startServer();
    const socket = openDeflatedSocket(server.url, []);

    const opened = new Promise<void>((resolve) => socket.addEventListener("open", resolve));
    const echoed = new Promise<unknown>((resolve) =>
      socket.addEventListener("message", (event) => resolve(event.data)),
    );
    const closed = new Promise<number | undefined>((resolve) =>
      socket.addEventListener("close", (event) => resolve(event.code)),
    );

    await opened;
    const payload = JSON.stringify({ jsonrpc: "2.0", id: 1, text: "hello ".repeat(200) });
    socket.send(payload);
    expect(await echoed).toBe(payload);
    expect(server.extensions[0]).toContain("permessage-deflate");

    server.closeAll(1012);
    expect(await closed).toBe(1012);
  });

  it("negotiates permessage-deflate for the /device line socket", async () => {
    const server = await startServer();
    let resolveOpen = () => {};
    let resolveMsg: (text: string) => void = () => {};
    let resolveClose = () => {};
    const opened = new Promise<void>((resolve) => {
      resolveOpen = resolve;
    });
    const received = new Promise<string>((resolve) => {
      resolveMsg = resolve;
    });
    const closed = new Promise<void>((resolve) => {
      resolveClose = resolve;
    });

    const line = openDeflatedLineSocket(server.url, [], {
      open: resolveOpen,
      message: resolveMsg,
      closed: resolveClose,
    });

    await opened;
    line.send(JSON.stringify({ type: "hello", ok: true }));
    expect(await received).toBe(JSON.stringify({ type: "hello", ok: true }));
    expect(server.extensions[0]).toContain("permessage-deflate");

    line.close();
    await closed;
  });
});
