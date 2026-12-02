// A stand-in for the gateway's Plan check, between a run's desktop app and its engine
// (`fault setting-up`): until the run's `atlas-built` file exists it answers every request, the
// chat socket's included, as the gateway does while a just-paid Atlas is being built (402,
// `{"plan": "setting-up"}`); once it exists (`fault built`) it passes everything to the engine
// untouched. It stops once its engine has stopped answering, so `down` leaves nothing behind.
//   node plan-gate.mjs <port> <engine-port> <built-file>
import { existsSync } from "node:fs";
import http from "node:http";
import net from "node:net";

const [port, enginePort, builtFile] = process.argv.slice(2);
const SETTING_UP = JSON.stringify({ plan: "setting-up" });
const ENGINE_GONE_AFTER_MS = 5_000;
const built = () => existsSync(builtFile);

const gate = http.createServer((request, response) => {
  if (!built()) {
    response.writeHead(402, { "content-type": "application/json" });
    response.end(SETTING_UP);
    return;
  }
  const engine = http.request(
    {
      host: "127.0.0.1",
      port: enginePort,
      path: request.url,
      method: request.method,
      headers: request.headers,
    },
    (answer) => {
      response.writeHead(answer.statusCode ?? 502, answer.headers);
      answer.pipe(response);
    },
  );
  engine.on("error", () => {
    response.writeHead(502);
    response.end();
  });
  request.pipe(engine);
});

gate.on("upgrade", (request, socket, head) => {
  if (!built()) {
    socket.end(
      `HTTP/1.1 402 Payment Required\r\ncontent-type: application/json\r\n` +
        `content-length: ${SETTING_UP.length}\r\nconnection: close\r\n\r\n${SETTING_UP}`,
    );
    return;
  }
  const engine = net.connect(Number(enginePort), "127.0.0.1", () => {
    const headers = [];
    for (let at = 0; at < request.rawHeaders.length; at += 2)
      headers.push(`${request.rawHeaders[at]}: ${request.rawHeaders[at + 1]}`);
    engine.write(`${request.method} ${request.url} HTTP/1.1\r\n${headers.join("\r\n")}\r\n\r\n`);
    engine.write(head);
    socket.pipe(engine);
    engine.pipe(socket);
  });
  engine.on("error", () => socket.destroy());
  socket.on("error", () => engine.destroy());
});

gate.listen(Number(port), "127.0.0.1");

// One slow answer isn't a stopped engine (a loaded Mac's took over five seconds, 2026-11-13).
let missed = 0;
setInterval(() => {
  fetch(`http://127.0.0.1:${enginePort}/health`, {
    signal: AbortSignal.timeout(ENGINE_GONE_AFTER_MS),
  }).then(
    () => {
      missed = 0;
    },
    () => {
      missed += 1;
      if (missed >= 3) process.exit(0);
    },
  );
}, ENGINE_GONE_AFTER_MS);
