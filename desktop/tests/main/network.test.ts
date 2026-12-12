// Desktop main-process networking: PAC proxy parsing, net.fetch delegation, system root CAs,
// and WebSocket tunneling through HTTP CONNECT and SOCKS5 proxies with TLS upgrade.
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer as createHttpServer, type Server as HttpServer } from "node:http";
import { createServer as createHttpsServer, type Server as HttpsServer } from "node:https";
import {
  connect as netConnect,
  createServer as createNetServer,
  type Server as NetServer,
  type Socket,
} from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import tls from "node:tls";
import { afterEach, describe, expect, it, vi } from "vitest";
import WsWebSocket, { WebSocketServer } from "ws";
import {
  configureMainNetwork,
  createProxyAgent,
  installSystemRootCAs,
  mainFetch,
  mainWebSocketAgent,
  parseProxyChain,
} from "../../src/main/network";

const closers: (() => Promise<void>)[] = [];

afterEach(async () => {
  configureMainNetwork(null);
  vi.unstubAllGlobals();
  await Promise.all(closers.splice(0).map((close) => close()));
});

function closeServer(
  server: HttpServer | HttpsServer | NetServer | WebSocketServer,
): Promise<void> {
  return new Promise((resolve) => server.close(() => resolve()));
}

async function startWsEcho(httpsOptions?: { key: Buffer; cert: Buffer }): Promise<{
  port: number;
  server: HttpServer | HttpsServer;
}> {
  const server = httpsOptions ? createHttpsServer(httpsOptions) : createHttpServer();
  const wss = new WebSocketServer({ server });
  wss.on("connection", (ws) => {
    ws.on("message", (data) => ws.send(`echo:${data.toString("utf8")}`));
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  if (!address || typeof address === "string") throw new Error("unexpected address");
  closers.push(async () => {
    for (const client of wss.clients) client.terminate();
    await closeServer(wss);
    await closeServer(server);
  });
  return { port: address.port, server };
}

async function startConnectProxy(forwardPort: number): Promise<{
  port: number;
  targets: string[];
}> {
  const targets: string[] = [];
  const sockets = new Set<Socket>();
  const proxy = createHttpServer((_req, res) => {
    res.writeHead(405).end();
  });
  proxy.on("connect", (req, clientSocket: Socket, head: Buffer) => {
    targets.push(req.url ?? "");
    sockets.add(clientSocket);
    const upstream = netConnect(forwardPort, "127.0.0.1", () => {
      clientSocket.write("HTTP/1.1 200 Connection Established\r\n\r\n");
      if (head.length > 0) upstream.write(head);
      upstream.pipe(clientSocket);
      clientSocket.pipe(upstream);
    });
    sockets.add(upstream);
    const drop = () => {
      upstream.destroy();
      clientSocket.destroy();
    };
    upstream.on("error", drop);
    clientSocket.on("error", drop);
    upstream.on("close", () => sockets.delete(upstream));
    clientSocket.on("close", () => sockets.delete(clientSocket));
  });
  await new Promise<void>((resolve) => proxy.listen(0, "127.0.0.1", resolve));
  const address = proxy.address();
  if (!address || typeof address === "string") throw new Error("unexpected proxy address");
  closers.push(async () => {
    for (const s of sockets) s.destroy();
    await closeServer(proxy);
  });
  return { port: address.port, targets };
}

async function startSocks5Proxy(forwardPort: number): Promise<{
  port: number;
  targets: string[];
}> {
  const targets: string[] = [];
  const sockets = new Set<Socket>();
  const server = createNetServer((client) => {
    sockets.add(client);
    let phase: "greet" | "request" | "relay" = "greet";
    let buffer = Buffer.alloc(0);
    let upstream: Socket | null = null;
    const drop = () => {
      upstream?.destroy();
      client.destroy();
    };
    client.on("error", drop);
    client.on("close", () => {
      sockets.delete(client);
      upstream?.destroy();
    });
    client.on("data", (chunk: Buffer) => {
      if (phase === "relay") {
        upstream?.write(chunk);
        return;
      }
      buffer = Buffer.concat([buffer, chunk]);
      if (phase === "greet") {
        if (buffer.length < 2) return;
        const methods = buffer[1] ?? 0;
        if (buffer.length < 2 + methods) return;
        buffer = buffer.subarray(2 + methods);
        phase = "request";
        client.write(Buffer.from([0x05, 0x00]));
      }
      if (phase === "request") {
        if (buffer.length < 5) return;
        const atyp = buffer[3];
        let host: string;
        let offset: number;
        if (atyp === 0x03) {
          const len = buffer[4] ?? 0;
          if (buffer.length < 5 + len + 2) return;
          host = buffer.subarray(5, 5 + len).toString("utf8");
          offset = 5 + len;
        } else if (atyp === 0x01) {
          if (buffer.length < 10) return;
          host = Array.from(buffer.subarray(4, 8)).join(".");
          offset = 8;
        } else {
          client.destroy();
          return;
        }
        const targetPort = buffer.readUInt16BE(offset);
        const rest = buffer.subarray(offset + 2);
        targets.push(`${host}:${targetPort}`);
        phase = "relay";
        upstream = netConnect(forwardPort, "127.0.0.1", () => {
          client.write(Buffer.from([0x05, 0x00, 0x00, 0x01, 127, 0, 0, 1, 0, 0]));
          if (rest.length > 0) upstream?.write(rest);
        });
        sockets.add(upstream);
        upstream.on("data", (data) => client.write(data));
        upstream.on("error", drop);
        upstream.on("close", () => {
          if (upstream) sockets.delete(upstream);
          client.destroy();
        });
      }
    });
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  if (!address || typeof address === "string") throw new Error("unexpected socks address");
  closers.push(async () => {
    for (const s of sockets) s.destroy();
    await closeServer(server);
  });
  return { port: address.port, targets };
}

async function deadPort(): Promise<number> {
  const probe = createNetServer();
  await new Promise<void>((resolve) => probe.listen(0, "127.0.0.1", resolve));
  const address = probe.address();
  if (!address || typeof address === "string") throw new Error("unexpected address");
  const { port } = address;
  await closeServer(probe);
  return port;
}

function makeTestCerts(hostname: string): { caPem: string; key: Buffer; cert: Buffer } {
  const dir = mkdtempSync(join(tmpdir(), "atlas-net-test-"));
  try {
    const caKey = join(dir, "ca.key");
    const caCert = join(dir, "ca.pem");
    const srvKey = join(dir, "srv.key");
    const srvCsr = join(dir, "srv.csr");
    const srvCert = join(dir, "srv.pem");
    execFileSync(
      "openssl",
      [
        "req",
        "-x509",
        "-newkey",
        "rsa:2048",
        "-nodes",
        "-keyout",
        caKey,
        "-out",
        caCert,
        "-days",
        "1",
        "-subj",
        "/CN=AtlasCorpTestCA",
      ],
      { stdio: ["ignore", "ignore", "ignore"] },
    );
    execFileSync(
      "openssl",
      [
        "req",
        "-newkey",
        "rsa:2048",
        "-nodes",
        "-keyout",
        srvKey,
        "-out",
        srvCsr,
        "-subj",
        `/CN=${hostname}`,
      ],
      { stdio: ["ignore", "ignore", "ignore"] },
    );
    const extFile = join(dir, "ext.cnf");
    writeFileSync(extFile, `subjectAltName=DNS:${hostname}\n`);
    execFileSync(
      "openssl",
      [
        "x509",
        "-req",
        "-in",
        srvCsr,
        "-CA",
        caCert,
        "-CAkey",
        caKey,
        "-CAcreateserial",
        "-out",
        srvCert,
        "-days",
        "1",
        "-extfile",
        extFile,
      ],
      { stdio: ["ignore", "ignore", "ignore"] },
    );
    return {
      caPem: readFileSync(caCert, "utf8"),
      key: readFileSync(srvKey),
      cert: readFileSync(srvCert),
    };
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

function wsRoundTrip(url: string, agent: ReturnType<typeof createProxyAgent>): Promise<string> {
  return new Promise((resolve, reject) => {
    const ws = new WsWebSocket(url, { agent });
    ws.once("open", () => ws.send("ping"));
    ws.once("message", (data) => {
      ws.close();
      resolve(data.toString("utf8"));
    });
    ws.once("error", reject);
  });
}

describe("parseProxyChain", () => {
  it("parses DIRECT, PROXY, HTTPS, SOCKS5, SOCKS, IPv6 brackets, and fallback chains", () => {
    expect(parseProxyChain("")).toEqual([{ kind: "direct" }]);
    expect(parseProxyChain("DIRECT")).toEqual([{ kind: "direct" }]);
    expect(
      parseProxyChain(
        "PROXY proxy.corp.local:8080; HTTPS secure.corp.local:8443; SOCKS5 [::1]:1080; SOCKS legacy.corp:1081; DIRECT",
      ),
    ).toEqual([
      { kind: "http", host: "proxy.corp.local", port: 8080 },
      { kind: "https", host: "secure.corp.local", port: 8443 },
      { kind: "socks5", host: "::1", port: 1080 },
      { kind: "socks5", host: "legacy.corp", port: 1081 },
      { kind: "direct" },
    ]);
  });

  it("ignores malformed proxy directives and falls back to DIRECT when none are valid", () => {
    expect(parseProxyChain("PROXY bad:99999; PROXY [::1]:3128; UNKNOWN x:1")).toEqual([
      { kind: "http", host: "::1", port: 3128 },
    ]);
    expect(parseProxyChain("PROXY :8080; SOCKS5 nope")).toEqual([{ kind: "direct" }]);
  });
});

describe("mainFetch and mainWebSocketAgent configuration", () => {
  it("falls back to globalThis.fetch when unconfigured and delegates when configured", async () => {
    const globalSpy = vi.fn(async () => new Response("global"));
    const netSpy = vi.fn(async () => new Response("electron-net"));
    vi.stubGlobal("fetch", globalSpy);

    expect(mainWebSocketAgent()).toBeUndefined();
    expect(await (await mainFetch("https://atlas.example/health")).text()).toBe("global");
    expect(globalSpy).toHaveBeenCalledTimes(1);

    configureMainNetwork({ fetch: netSpy, resolveProxy: async () => "DIRECT" });
    expect(mainWebSocketAgent()).toBeDefined();
    expect(await (await mainFetch("https://atlas.example/health")).text()).toBe("electron-net");
    expect(netSpy).toHaveBeenCalledTimes(1);
    expect(globalSpy).toHaveBeenCalledTimes(1);

    configureMainNetwork(null);
    expect(mainWebSocketAgent()).toBeUndefined();
    expect(await (await mainFetch("https://atlas.example/health")).text()).toBe("global");
    expect(globalSpy).toHaveBeenCalledTimes(2);
  });

  it("installSystemRootCAs is safe and idempotent", () => {
    expect(() => installSystemRootCAs()).not.toThrow();
    expect(() => installSystemRootCAs()).not.toThrow();
  });
});

describe("createProxyAgent WebSocket tunneling", () => {
  it("routes ws:// through an HTTP CONNECT proxy and falls back past a dead proxy", async () => {
    const echo = await startWsEcho();
    const proxy = await startConnectProxy(echo.port);
    const dead = await deadPort();
    const resolved: string[] = [];
    const agent = createProxyAgent(async (url) => {
      resolved.push(url);
      return `PROXY 127.0.0.1:${dead}; PROXY 127.0.0.1:${proxy.port}`;
    });

    const reply = await wsRoundTrip(`ws://atlas.corp.test:${echo.port}/ws`, agent);

    expect(reply).toBe("echo:ping");
    expect(resolved).toEqual([`http://atlas.corp.test:${echo.port}/`]);
    expect(proxy.targets).toEqual([`atlas.corp.test:${echo.port}`]);
  });

  it("bypasses proxy resolution for loopback destinations", async () => {
    const echo = await startWsEcho();
    const resolveProxy = vi.fn(async () => "PROXY 127.0.0.1:1");
    const agent = createProxyAgent(resolveProxy);

    const reply = await wsRoundTrip(`ws://127.0.0.1:${echo.port}/ws`, agent);

    expect(reply).toBe("echo:ping");
    expect(resolveProxy).not.toHaveBeenCalled();
  });

  it("routes wss:// through an HTTP CONNECT proxy and trusts an added corporate root CA", async () => {
    const host = "atlas.corp.test";
    const { caPem, key, cert } = makeTestCerts(host);
    const echo = await startWsEcho({ key, cert });
    const proxy = await startConnectProxy(echo.port);
    const agent = createProxyAgent(async () => `PROXY 127.0.0.1:${proxy.port}`);
    const originalCAs = tls.getCACertificates("default");

    try {
      await expect(wsRoundTrip(`wss://${host}:${echo.port}/ws`, agent)).rejects.toThrow();

      tls.setDefaultCACertificates([...originalCAs, caPem]);
      const reply = await wsRoundTrip(`wss://${host}:${echo.port}/ws`, agent);

      expect(reply).toBe("echo:ping");
      expect(proxy.targets).toContain(`${host}:${echo.port}`);
    } finally {
      tls.setDefaultCACertificates(originalCAs);
    }
  });

  it("routes ws:// through a SOCKS5 proxy", async () => {
    const echo = await startWsEcho();
    const socks = await startSocks5Proxy(echo.port);
    const agent = createProxyAgent(async () => `SOCKS5 127.0.0.1:${socks.port}`);

    const reply = await wsRoundTrip(`ws://atlas.corp.test:${echo.port}/ws`, agent);

    expect(reply).toBe("echo:ping");
    expect(socks.targets).toEqual([`atlas.corp.test:${echo.port}`]);
  });
});
