// Bombadil 0.7.10 attaches to the first page in Target.getTargets. Electron can put the
// hidden capsule first even when the main window has focus. Restrict discovery to one page.
import { once } from "node:events";
import { createServer } from "node:http";
import { createRequire } from "node:module";

export const isMain = (url) => url.startsWith("file://") && url.endsWith("/out/renderer/index.html");

export function selectMain(targets) {
  const pages = targets.filter((target) => target.type === "page" && isMain(target.url));
  return pages.length === 1 ? pages : [];
}

export async function withMainDebugger(port, run) {
  const { WebSocket, WebSocketServer } = createRequire(new URL("../../../desktop/package.json", import.meta.url))("ws");
  const host = "127.0.0.1";
  const base = `http://${host}:${port}/json`;
  const version = await (await fetch(`${base}/version`)).json();
  const [main] = selectMain(await (await fetch(`${base}/list`)).json());
  if (!main) throw new Error("Expected one main window. Run doctor.");
  const path = new URL(version.webSocketDebuggerUrl).pathname;
  const server = createServer((_, response) => {
    response.setHeader("Content-Type", "application/json");
    response.end(JSON.stringify({ ...version, webSocketDebuggerUrl: `ws://${host}:${server.address().port}${path}` }));
  });
  // Keep loopback CDP uncompressed. Electron DevTools stalls >5 s inflating multi-MB
  // Bombadil Fetch.fulfillRequest frames, tripping Bombadil's 5 s Debugger.resume timeout.
  const clients = new WebSocketServer({ server, path, perMessageDeflate: false });
  clients.on("connection", (client) => {
    client.pause();
    const browser = new WebSocket(version.webSocketDebuggerUrl, { perMessageDeflate: false });
    const close = () => {
      client.terminate();
      browser.terminate();
    };
    for (const socket of [browser, client]) {
      socket.on("close", close);
      socket.on("error", close);
    }
    browser.on("open", () => client.resume());
    client.on("message", (data) => browser.send(data, { binary: false }));
    browser.on("message", (data) => {
      if (data.includes('"targetInfos"')) {
        const message = JSON.parse(data);
        if (message.result?.targetInfos) {
          message.result.targetInfos = selectMain(message.result.targetInfos)
            .filter((page) => page.targetId === main.id);
          return client.send(JSON.stringify(message));
        }
      }
      client.send(data, { binary: false });
    });
  });
  server.listen(0, host);
  await once(server, "listening");
  try {
    return await run(`http://${host}:${server.address().port}`, main.url);
  } finally {
    for (const client of clients.clients) client.terminate();
    clients.close();
    server.close();
  }
}
