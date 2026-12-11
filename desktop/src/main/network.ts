// Main-process networking: system root CAs for TLS, Electron `net.fetch` delegation for HTTP,
// and an `http.Agent` subclass that resolves PAC proxy chains (HTTP/HTTPS CONNECT and SOCKS5) for
// `ws` WebSockets with loopback bypass and TLS upgrades over tunnels.
import { Agent, type ClientRequest, type ClientRequestArgs } from "node:http";
import { connect as netConnect, isIP, type Socket } from "node:net";
import type { Duplex } from "node:stream";
import tls, { type ConnectionOptions as TlsConnectionOptions } from "node:tls";

export type MainFetch = (url: string, init?: RequestInit) => Promise<Response>;
export type ResolveProxy = (url: string) => Promise<string>;

export interface MainNetworkConfig {
  readonly fetch?: MainFetch;
  readonly resolveProxy?: ResolveProxy;
}

export type ProxyHop =
  | { readonly kind: "direct" }
  | { readonly kind: "http" | "https" | "socks5"; readonly host: string; readonly port: number };

const HANDSHAKE_TIMEOUT_MS = 15_000;
const SECURE_FLAG = Symbol("atlas.proxy.secure");

type ProxyRequestOptions = ClientRequestArgs & {
  [SECURE_FLAG]?: boolean;
  servername?: string;
  ca?: TlsConnectionOptions["ca"];
  rejectUnauthorized?: boolean;
};

let systemRootCAsInstalled = false;
let configuredFetch: MainFetch | null = null;
let configuredAgent: Agent | undefined;

/** Merges OS system root CAs into Node's default CA store so corporate MITM/private CAs are trusted
 * by `tls.connect` and `ws`. Safe and idempotent across Node/Electron versions. */
export function installSystemRootCAs(): void {
  if (systemRootCAsInstalled) return;
  try {
    const tlsApi = tls as typeof tls & {
      getCACertificates?: (type?: "default" | "system" | "bundled" | "extra") => string[];
      setDefaultCACertificates?: (certs: readonly string[]) => void;
    };
    if (
      typeof tlsApi.getCACertificates !== "function" ||
      typeof tlsApi.setDefaultCACertificates !== "function"
    ) {
      return;
    }
    const merged = Array.from(
      new Set([...tlsApi.getCACertificates("default"), ...tlsApi.getCACertificates("system")]),
    );
    if (merged.length > 0) tlsApi.setDefaultCACertificates(merged);
    systemRootCAsInstalled = true;
  } catch (error) {
    console.warn(`[network] could not install system root CAs: ${String(error)}`);
  }
}

/** Wires main-process HTTP and WebSocket networking once Electron is ready; pass `null` to reset. */
export function configureMainNetwork(config: MainNetworkConfig | null): void {
  configuredAgent?.destroy();
  configuredFetch = config?.fetch ?? null;
  configuredAgent = config?.resolveProxy ? createProxyAgent(config.resolveProxy) : undefined;
}

/** Main-process `fetch`: routes through Electron `net.fetch` when configured, falling back to
 * `globalThis.fetch` so tests stubbing global `fetch` keep working unchanged. */
export function mainFetch(url: string, init?: RequestInit): Promise<Response> {
  return configuredFetch ? configuredFetch(url, init) : globalThis.fetch(url, init);
}

/** Proxy-aware `http.Agent` for main-process WebSockets when configured; `undefined` otherwise. */
export function mainWebSocketAgent(): Agent | undefined {
  return configuredAgent;
}

/** Parses an Electron/PAC `resolveProxy` result (`PROXY`, `HTTP`, `HTTPS`, `SOCKS5`, `SOCKS`,
 * `DIRECT`, semicolon-separated) into an ordered fallback chain. */
export function parseProxyChain(pacResult: string): ProxyHop[] {
  const hops: ProxyHop[] = [];
  for (const part of pacResult.split(";")) {
    const trimmed = part.trim();
    if (!trimmed) continue;
    const [rawKind, rawTarget] = trimmed.split(/\s+/, 2);
    const kind = rawKind?.toUpperCase() ?? "";
    if (kind === "DIRECT") {
      hops.push({ kind: "direct" });
      continue;
    }
    const mapped =
      kind === "PROXY" || kind === "HTTP"
        ? "http"
        : kind === "HTTPS"
          ? "https"
          : kind === "SOCKS5" || kind === "SOCKS"
            ? "socks5"
            : null;
    if (!mapped || !rawTarget) continue;
    const parsed = parseHostPort(rawTarget);
    if (parsed) hops.push({ kind: mapped, ...parsed });
  }
  return hops.length > 0 ? hops : [{ kind: "direct" }];
}

function parseHostPort(authority: string): { host: string; port: number } | null {
  let host: string;
  let portText: string;
  if (authority.startsWith("[")) {
    const end = authority.indexOf("]:");
    if (end <= 1) return null;
    host = authority.slice(1, end);
    portText = authority.slice(end + 2);
  } else {
    const colon = authority.lastIndexOf(":");
    if (colon <= 0) return null;
    host = authority.slice(0, colon);
    portText = authority.slice(colon + 1);
  }
  if (!host || !/^\d+$/.test(portText)) return null;
  const port = Number(portText);
  if (!Number.isInteger(port) || port < 1 || port > 65_535) return null;
  return { host, port };
}

function stripBrackets(host: string): string {
  return host.startsWith("[") && host.endsWith("]") ? host.slice(1, -1) : host;
}

function formatHostForAuthority(host: string): string {
  return host.includes(":") && !host.startsWith("[") ? `[${host}]` : host;
}

function isLoopbackHost(host: string): boolean {
  const lower = stripBrackets(host).toLowerCase();
  return (
    lower === "localhost" ||
    lower.endsWith(".localhost") ||
    lower === "::1" ||
    lower === "0:0:0:0:0:0:0:1" ||
    /^127\.\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(lower)
  );
}

/** Creates an `http.Agent` subclass that routes `ws:` and `wss:` (and HTTP/HTTPS) through the
 * PAC proxy chain returned by `resolveProxy`, bypassing proxies for loopback targets. */
export function createProxyAgent(resolveProxy: ResolveProxy): Agent {
  return new ProxyAgent(resolveProxy);
}

class ProxyAgent extends Agent {
  constructor(private readonly resolveProxy: ResolveProxy) {
    super({ keepAlive: false });
    // Remove `http:` protocol so `https.request` (used by `ws` for `wss:`) accepts this Agent.
    Reflect.deleteProperty(this, "protocol");
  }

  addRequest(req: ClientRequest, options: ProxyRequestOptions): void {
    const secure =
      req.protocol === "https:" || options.protocol === "https:" || options.defaultPort === 443;
    const tagged: ProxyRequestOptions = { ...options, [SECURE_FLAG]: secure };
    const proto: unknown = Agent.prototype;
    if (
      typeof proto === "object" &&
      proto !== null &&
      "addRequest" in proto &&
      typeof proto.addRequest === "function"
    ) {
      Reflect.apply(proto.addRequest, this, [req, tagged]);
    }
  }

  override createConnection(
    options: ProxyRequestOptions,
    callback?: (err: Error | null, stream: Duplex) => void,
  ): Duplex | null | undefined {
    const done = callback ?? (() => undefined);
    void this.connectAsync(options).then(
      (socket) => done(null, socket),
      (error: unknown) => {
        const failure = error instanceof Error ? error : new Error(String(error));
        Reflect.apply(done, undefined, [failure]);
      },
    );
    return undefined;
  }

  private async connectAsync(options: ProxyRequestOptions): Promise<Duplex> {
    const secure =
      options[SECURE_FLAG] === true || options.protocol === "https:" || options.defaultPort === 443;
    const rawHost = options.host ?? options.hostname ?? "localhost";
    const host = stripBrackets(rawHost);
    const port = Number(options.port ?? options.defaultPort ?? (secure ? 443 : 80));
    const hops = isLoopbackHost(host)
      ? ([{ kind: "direct" }] as const)
      : await this.resolveHops(secure, host, port);

    let lastError: unknown;
    for (const hop of hops) {
      try {
        const tunnel = await openHop(hop, host, port);
        return secure ? upgradeTls(tunnel, host, options) : tunnel;
      } catch (error) {
        lastError = error;
      }
    }
    throw lastError instanceof Error ? lastError : new Error("All proxy hops failed");
  }

  private async resolveHops(
    secure: boolean,
    host: string,
    port: number,
  ): Promise<readonly ProxyHop[]> {
    const scheme = secure ? "https" : "http";
    const url = `${scheme}://${formatHostForAuthority(host)}:${port}/`;
    try {
      return parseProxyChain(await this.resolveProxy(url));
    } catch {
      return [{ kind: "direct" }];
    }
  }
}

async function openHop(hop: ProxyHop, targetHost: string, targetPort: number): Promise<Duplex> {
  if (hop.kind === "direct") return openTcp(targetHost, targetPort);
  if (hop.kind === "http") {
    const proxySocket = await openTcp(hop.host, hop.port);
    return establishHttpConnect(proxySocket, targetHost, targetPort);
  }
  if (hop.kind === "https") {
    const proxySocket = await openTls(hop.host, hop.port);
    return establishHttpConnect(proxySocket, targetHost, targetPort);
  }
  const proxySocket = await openTcp(hop.host, hop.port);
  return establishSocks5(proxySocket, targetHost, targetPort);
}

function openTcp(host: string, port: number): Promise<Socket> {
  return new Promise((resolve, reject) => {
    const socket = netConnect({ host, port });
    const timer = setTimeout(() => {
      socket.destroy();
      reject(new Error(`TCP connect timed out (${host}:${port})`));
    }, HANDSHAKE_TIMEOUT_MS);
    const onError = (err: Error) => {
      clearTimeout(timer);
      reject(err);
    };
    socket.once("error", onError);
    socket.once("connect", () => {
      clearTimeout(timer);
      socket.off("error", onError);
      resolve(socket);
    });
  });
}

function openTls(host: string, port: number): Promise<tls.TLSSocket> {
  return new Promise((resolve, reject) => {
    const socket = tls.connect({
      host,
      port,
      ...(isIP(host) ? {} : { servername: host }),
    });
    const timer = setTimeout(() => {
      socket.destroy();
      reject(new Error(`TLS proxy connect timed out (${host}:${port})`));
    }, HANDSHAKE_TIMEOUT_MS);
    const onError = (err: Error) => {
      clearTimeout(timer);
      reject(err);
    };
    socket.once("error", onError);
    socket.once("secureConnect", () => {
      clearTimeout(timer);
      socket.off("error", onError);
      resolve(socket);
    });
  });
}

function upgradeTls(socket: Duplex, targetHost: string, options: ProxyRequestOptions): Duplex {
  const servername = options.servername ?? (isIP(targetHost) ? undefined : targetHost);
  return tls.connect({
    socket,
    ...(servername ? { servername } : {}),
    ...(options.ca !== undefined ? { ca: options.ca } : {}),
    ...(options.rejectUnauthorized !== undefined
      ? { rejectUnauthorized: options.rejectUnauthorized }
      : {}),
  });
}

function establishHttpConnect(
  socket: Duplex,
  targetHost: string,
  targetPort: number,
): Promise<Duplex> {
  const authority = `${formatHostForAuthority(targetHost)}:${targetPort}`;
  return new Promise((resolve, reject) => {
    let buffer = Buffer.alloc(0);
    const timer = setTimeout(
      () => fail(new Error(`HTTP CONNECT timed out (${authority})`)),
      HANDSHAKE_TIMEOUT_MS,
    );
    const cleanup = () => {
      clearTimeout(timer);
      socket.off("data", onData);
      socket.off("error", onError);
      socket.off("end", onEnd);
      socket.off("close", onEnd);
    };
    const fail = (error: Error) => {
      cleanup();
      socket.destroy();
      reject(error);
    };
    const onError = (error: Error) => fail(error);
    const onEnd = () => fail(new Error(`Proxy closed before CONNECT completed (${authority})`));
    const onData = (chunk: Buffer) => {
      buffer = Buffer.concat([buffer, chunk]);
      const headerEnd = buffer.indexOf("\r\n\r\n");
      if (headerEnd === -1) {
        if (buffer.length > 16_384) fail(new Error("Proxy CONNECT response header too large"));
        return;
      }
      const head = buffer.subarray(0, headerEnd).toString("latin1");
      const statusLine = head.split("\r\n", 1)[0] ?? "";
      const match = /^HTTP\/\d+\.\d+\s+(\d{3})\b/.exec(statusLine);
      const status = match ? Number(match[1]) : 0;
      if (status !== 200) {
        fail(new Error(`Proxy CONNECT failed: ${statusLine || "invalid response"}`));
        return;
      }
      cleanup();
      const extra = buffer.subarray(headerEnd + 4);
      if (extra.length > 0) socket.unshift(extra);
      resolve(socket);
    };
    socket.on("data", onData);
    socket.once("error", onError);
    socket.once("end", onEnd);
    socket.once("close", onEnd);
    socket.write(`CONNECT ${authority} HTTP/1.1\r\nHost: ${authority}\r\n\r\n`);
  });
}

function establishSocks5(socket: Socket, targetHost: string, targetPort: number): Promise<Socket> {
  return new Promise((resolve, reject) => {
    let phase: "greet" | "connect" = "greet";
    let buffer = Buffer.alloc(0);
    const timer = setTimeout(
      () => fail(new Error(`SOCKS5 handshake timed out (${targetHost}:${targetPort})`)),
      HANDSHAKE_TIMEOUT_MS,
    );
    const cleanup = () => {
      clearTimeout(timer);
      socket.off("data", onData);
      socket.off("error", onError);
      socket.off("end", onEnd);
      socket.off("close", onEnd);
    };
    const fail = (error: Error) => {
      cleanup();
      socket.destroy();
      reject(error);
    };
    const onError = (error: Error) => fail(error);
    const onEnd = () => fail(new Error("SOCKS5 proxy closed before connect completed"));
    const onData = (chunk: Buffer) => {
      buffer = Buffer.concat([buffer, chunk]);
      if (phase === "greet") {
        if (buffer.length < 2) return;
        if (buffer[0] !== 0x05 || buffer[1] !== 0x00) {
          fail(new Error(`SOCKS5 auth negotiation failed (${buffer[0]}, ${buffer[1]})`));
          return;
        }
        buffer = buffer.subarray(2);
        phase = "connect";
        socket.write(encodeSocks5Connect(targetHost, targetPort));
      }
      if (phase === "connect") {
        if (buffer.length < 5) return;
        if (buffer[0] !== 0x05 || buffer[1] !== 0x00) {
          fail(new Error(`SOCKS5 connect rejected (code ${buffer[1]})`));
          return;
        }
        const atyp = buffer[3];
        const needed =
          atyp === 0x01 ? 10 : atyp === 0x04 ? 22 : atyp === 0x03 ? 5 + (buffer[4] ?? 0) + 2 : -1;
        if (needed < 0) {
          fail(new Error(`SOCKS5 unsupported address type (${atyp})`));
          return;
        }
        if (buffer.length < needed) return;
        cleanup();
        const extra = buffer.subarray(needed);
        if (extra.length > 0) socket.unshift(extra);
        resolve(socket);
      }
    };
    socket.on("data", onData);
    socket.once("error", onError);
    socket.once("end", onEnd);
    socket.once("close", onEnd);
    socket.write(Buffer.from([0x05, 0x01, 0x00]));
  });
}

function encodeSocks5Connect(host: string, port: number): Buffer {
  const portBuf = Buffer.alloc(2);
  portBuf.writeUInt16BE(port, 0);
  const ipKind = isIP(host);
  if (ipKind === 4) {
    const octets = host.split(".").map(Number);
    return Buffer.concat([Buffer.from([0x05, 0x01, 0x00, 0x01, ...octets]), portBuf]);
  }
  if (ipKind === 6) {
    return Buffer.concat([Buffer.from([0x05, 0x01, 0x00, 0x04]), encodeIpv6(host), portBuf]);
  }
  const domain = Buffer.from(host, "utf8");
  return Buffer.concat([Buffer.from([0x05, 0x01, 0x00, 0x03, domain.length]), domain, portBuf]);
}

function encodeIpv6(address: string): Buffer {
  const [leftRaw, rightRaw] = address.split("::");
  const left = leftRaw ? leftRaw.split(":").filter(Boolean) : [];
  const right = rightRaw ? rightRaw.split(":").filter(Boolean) : [];
  const missing = 8 - left.length - right.length;
  const groups = [...left, ...Array<string>(Math.max(0, missing)).fill("0"), ...right];
  const bytes = Buffer.alloc(16);
  for (let i = 0; i < 8; i += 1) {
    bytes.writeUInt16BE(Number.parseInt(groups[i] ?? "0", 16), i * 2);
  }
  return bytes;
}
