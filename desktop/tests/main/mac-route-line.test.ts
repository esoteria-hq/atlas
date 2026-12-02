// The traffic line: while routing through this Mac is switched on, main keeps WS /mac-route open
// with the token (redialling on the rule every line to Atlas keeps), and opens each stream the cloud
// computer asks for to a public site on a web port, resolved here and connected to exactly the
// address resolved, within the credit each end grants. Switching off closes it.
import { createServer, type Server, type Socket, connect as tcpConnect } from "node:net";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { version } from "../../package.json";
import { CLIENT_VERSION_SUBPROTOCOL } from "../../src/contract/generated";
import {
  decode,
  encode,
  type Frame,
  INITIAL_CREDIT,
  MAX_DATA,
} from "../../src/main/mac-route/frames";
import {
  REPLACED,
  type RoutePorts,
  routeThroughThisMac,
  type TrafficEvents,
  type TrafficSocket,
} from "../../src/main/mac-route/line";
import { IDLE_MS, MAX_STREAMS } from "../../src/main/mac-route/streams";

const SERVER = { serverUrl: "https://dana.atlas.example.com", token: "user-token" };
/** Past its credit, the bytes a stream may have read before its pause took: a few socket reads
 * (Node reads 64 KiB at a time, Bun 256 KiB; about 0.8 MiB in all under bun test). One that never
 * pauses reads the whole 16 MiB download. */
const STILL_READING = 2 * 1024 * 1024;
const EXAMPLE = "93.184.216.34";

/** Waits for `done`, turning the event loop rather than any timer, so a test's fake clock stays
 * where the test put it. */
async function until(done: () => boolean) {
  for (let turns = 0; turns < 100_000 && !done(); turns++) {
    await new Promise((resolve) => setImmediate(resolve));
  }
  expect(done()).toBe(true);
}

class FakeServerSocket implements TrafficSocket {
  sent: Frame[] = [];
  closedWith: number | null = null;
  constructor(
    readonly url: string,
    readonly protocols: string[],
    private readonly events: TrafficEvents,
  ) {}
  send(data: Uint8Array) {
    this.sent.push(decode(data));
  }
  close(code = 1000) {
    this.closedWith = code;
  }
  opens() {
    this.events.open();
  }
  says(frame: Frame) {
    this.events.message(encode(frame));
  }
  saysRaw(data: Uint8Array) {
    this.events.message(data);
  }
  drops(code = 1006) {
    this.events.closed(code);
  }
  /** The frames sent on `stream`, data run together. */
  on(stream: number) {
    return this.sent.filter((frame) => "stream" in frame && frame.stream === stream);
  }
  dataOn(stream: number): Buffer {
    return Buffer.concat(
      this.on(stream).flatMap((frame) => (frame.type === "data" ? [frame.data] : [])),
    );
  }
}

/** A public site, really listening on loopback, that the fake connector reaches whatever address
 * the Mac connects to. */
class Site {
  readonly server: Server;
  readonly sockets: Socket[] = [];
  readonly got: Buffer[] = [];
  constructor() {
    this.server = createServer({ allowHalfOpen: true }, (socket) => {
      this.sockets.push(socket);
      socket.on("data", (chunk: Buffer) => this.got.push(chunk));
    });
  }
  listen(): Promise<number> {
    return new Promise((resolve) => {
      this.server.listen(0, "127.0.0.1", () => {
        const address = this.server.address();
        resolve(typeof address === "object" && address ? address.port : 0);
      });
    });
  }
  received(): string {
    return Buffer.concat(this.got).toString();
  }
  /** The site's end of the one connection the Mac opened. */
  first(): Socket {
    const socket = this.sockets[0];
    if (!socket) throw new Error("the Mac never connected");
    return socket;
  }
}

function aMac({
  on = false,
  sitePort = 0,
  resolve = async (host: string) => (host ? [EXAMPLE] : []),
  unreachable = [] as string[],
  random = (): number => 0,
} = {}) {
  const sockets: FakeServerSocket[] = [];
  /** The Mac's own end of each connection it opened to a site. */
  const siteSockets: Socket[] = [];
  const connected: { address: string; port: number }[] = [];
  const stored = { on, writes: 0 };
  const resolved: string[] = [];
  const ports: RoutePorts = {
    connection: () => SERVER,
    open: (url, protocols, events) => {
      const socket = new FakeServerSocket(url, protocols, events);
      sockets.push(socket);
      return socket;
    },
    read: () => stored.on,
    write: (now) => {
      stored.on = now;
      stored.writes += 1;
    },
    resolve: (host) => {
      resolved.push(host);
      return resolve(host);
    },
    connect: (address, port) => {
      connected.push({ address, port });
      // Port 1 on loopback: nothing listens, so the connection is refused at once.
      const reached = unreachable.includes(address) ? 1 : sitePort;
      const dialled = tcpConnect({ host: "127.0.0.1", port: reached, allowHalfOpen: true });
      siteSockets.push(dialled);
      return dialled;
    },
    random,
  };
  const route = routeThroughThisMac(ports);
  return {
    route,
    stored,
    sockets,
    siteSockets,
    connected,
    resolved,
    latest: () => {
      const socket = sockets[sockets.length - 1];
      if (!socket) throw new Error("the line never dialled");
      return socket;
    },
  };
}

describe("the switch", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("is off until switched on, and switching on dials /mac-route with the token", () => {
    const mac = aMac();
    expect(mac.sockets).toHaveLength(0);
    expect(mac.route.on()).toBe(false);

    mac.route.switchTo(true);

    expect(mac.stored.on).toBe(true);
    expect(mac.latest().url).toBe("wss://dana.atlas.example.com/mac-route");
    expect(mac.latest().protocols).toEqual([
      "atlas-bearer.user-token",
      `${CLIENT_VERSION_SUBPROTOCOL}${version}`,
    ]);
  });

  it("switched to what it already is, stores nothing, so the engine hears only a change", () => {
    const mac = aMac();

    mac.route.switchTo(false);
    mac.route.switchTo(true);
    mac.route.switchTo(true);

    expect(mac.stored.writes).toBe(1);
    expect(mac.sockets).toHaveLength(1);
  });

  it("opens the line at launch when it was left on", () => {
    const mac = aMac({ on: true });

    expect(mac.latest().url).toBe("wss://dana.atlas.example.com/mac-route");
  });

  it("switching off closes the line and stores it off, and nothing redials", () => {
    const mac = aMac({ on: true });
    mac.latest().opens();

    mac.route.switchTo(false);
    mac.latest().drops(1000);
    vi.advanceTimersByTime(60_000);

    expect(mac.stored.on).toBe(false);
    expect(mac.latest().closedWith).toBe(1000);
    expect(mac.sockets).toHaveLength(1);
  });

  it("closes the line as the Mac goes to sleep, keeps the switch on, and dials again on the wake", () => {
    const mac = aMac({ on: true });
    mac.latest().opens();

    mac.route.sleep();
    mac.latest().drops(1000);
    vi.advanceTimersByTime(60_000);
    expect(mac.latest().closedWith).toBe(1000);
    expect(mac.sockets).toHaveLength(1);
    expect(mac.stored.on).toBe(true);

    mac.route.wake();
    expect(mac.sockets).toHaveLength(2);
    expect(mac.latest().url).toBe("wss://dana.atlas.example.com/mac-route");
  });

  it("dials nothing on a wake while routing is switched off", () => {
    const mac = aMac();

    mac.route.sleep();
    mac.route.wake();

    expect(mac.sockets).toHaveLength(0);
  });

  it("redials after a drop, waiting longer each time", () => {
    const mac = aMac({ on: true });
    mac.latest().drops();

    vi.advanceTimersByTime(999);
    expect(mac.sockets).toHaveLength(1);
    vi.advanceTimersByTime(1);
    expect(mac.sockets).toHaveLength(2);

    mac.latest().drops();
    vi.advanceTimersByTime(2_000);
    expect(mac.sockets).toHaveLength(3);
  });

  it("keeps redialling when a dial throws, as a server address it can't use does", () => {
    let dials = 0;
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    routeThroughThisMac({
      connection: () => SERVER,
      open: () => {
        dials += 1;
        throw new SyntaxError("Invalid URL");
      },
      read: () => true,
      write: () => undefined,
      resolve: async () => [],
      connect: () => tcpConnect({ host: "127.0.0.1", port: 1 }),
      random: () => 0,
    });
    expect(dials).toBe(1);
    expect(() => vi.advanceTimersByTime(1_000)).not.toThrow();
    expect(dials).toBe(2);
    warn.mockRestore();
  });

  it("spreads its redials, so lines dropped together don't all come back at once", () => {
    const mac = aMac({ on: true, random: () => 0.9 });
    mac.latest().drops();

    vi.advanceTimersByTime(549);
    expect(mac.sockets).toHaveLength(1);
    vi.advanceTimersByTime(1);
    expect(mac.sockets).toHaveLength(2);
  });

  it("redials on the chat socket's rule: 1 s, twice as long each time, to 60 s, from 1 s again once a line opens", () => {
    const mac = aMac({ on: true });
    const waits = [1_000, 2_000, 4_000, 8_000, 16_000, 32_000, 60_000, 60_000];

    for (const [dialled, wait] of waits.entries()) {
      mac.latest().drops();
      vi.advanceTimersByTime(wait - 1);
      expect(mac.sockets).toHaveLength(dialled + 1);
      vi.advanceTimersByTime(1);
      expect(mac.sockets).toHaveLength(dialled + 2);
    }
    mac.latest().opens();
    mac.latest().drops();
    vi.advanceTimersByTime(1_000);

    expect(mac.sockets).toHaveLength(waits.length + 2);
  });

  it.each([
    ["the cloud computer's end closed, as when it sleeps", 4410],
    ["the engine stopped hearing it", 4408],
    ["the engine restarted", 1012],
    ["the server went away for a deploy", 1001],
    ["the network dropped", 1006],
  ])("dials again when %s (%i), so the route comes back untouched", (_why, code) => {
    const mac = aMac({ on: true });
    mac.latest().opens();

    mac.latest().drops(code);
    vi.advanceTimersByTime(1_000);

    expect(mac.sockets).toHaveLength(2);
    expect(mac.stored.on).toBe(true);
  });

  it.each([
    ["restarted", 1012],
    ["went away for a deploy", 1001],
    ["closed it normally", 1000],
  ])(
    "an open line the engine %s (%i) dials again after 0.5 to 3 s at random, as the chat socket does",
    (_why, code) => {
      for (const [random, after] of [
        [0, 500],
        [0.9, 2_750],
      ] as const) {
        const mac = aMac({ on: true, random: () => random });
        // Failed dials first: the engine's close starts the waits again.
        mac.latest().drops();
        vi.advanceTimersByTime(1_000);
        mac.latest().drops();
        vi.advanceTimersByTime(2_000);
        mac.latest().opens();

        mac.latest().drops(code);
        vi.advanceTimersByTime(after - 1);
        expect(mac.sockets).toHaveLength(3);
        vi.advanceTimersByTime(1);
        expect(mac.sockets).toHaveLength(4);
        mac.route.stop();
      }
    },
  );

  it("once a newer Mac replaced it, dials on the schedule only to resume the route", () => {
    const mac = aMac({ on: true });
    mac.latest().opens();

    mac.latest().drops(REPLACED);
    vi.advanceTimersByTime(1_000);
    expect(mac.latest().url).toBe("wss://dana.atlas.example.com/mac-route?resume=1");
    // Refused while the newer Mac carries the route: the line never opens.
    mac.latest().drops(1006);
    vi.advanceTimersByTime(2_000 - 1);
    expect(mac.sockets).toHaveLength(2);
    vi.advanceTimersByTime(1);

    expect(mac.sockets).toHaveLength(3);
    expect(mac.latest().url).toBe("wss://dana.atlas.example.com/mac-route?resume=1");
  });

  it("carries the route again once a resume opens, dialling as usual after", () => {
    const mac = aMac({ on: true });
    mac.latest().opens();
    mac.latest().drops(REPLACED);
    vi.advanceTimersByTime(1_000);

    mac.latest().opens();
    mac.latest().drops(1006);
    vi.advanceTimersByTime(1_000);

    expect(mac.latest().url).toBe("wss://dana.atlas.example.com/mac-route");
  });

  it("switching on again after being replaced dials as usual, taking the route", () => {
    const mac = aMac({ on: true });
    mac.latest().opens();
    mac.latest().drops(REPLACED);

    mac.route.switchTo(false);
    mac.route.switchTo(true);

    expect(mac.latest().url).toBe("wss://dana.atlas.example.com/mac-route");
  });

  it("closes the line on a message that isn't a tunnel frame", () => {
    const mac = aMac({ on: true });
    mac.latest().opens();

    mac.latest().saysRaw(new Uint8Array([42, 0, 0]));

    expect(mac.latest().closedWith).toBe(4002);
  });
});

describe("the streams", () => {
  let site: Site;
  let sitePort: number;

  beforeEach(async () => {
    site = new Site();
    sitePort = await site.listen();
  });
  afterEach(() => {
    for (const socket of site.sockets) socket.destroy();
    site.server.close();
  });

  const routing = (options: Parameters<typeof aMac>[0] = {}) => {
    const mac = aMac({ on: true, sitePort, ...options });
    mac.latest().opens();
    return mac;
  };

  it("carries a stream to a public site and back, granting credit for what it wrote", async () => {
    const mac = routing();
    const line = mac.latest();

    line.says({ type: "open", stream: 1, host: "example.com", port: 443 });
    await vi.waitFor(() => expect(line.on(1)).toEqual([{ type: "opened", stream: 1 }]));
    line.says({ type: "data", stream: 1, data: Buffer.from("GET / HTTP/1.1\r\n\r\n") });
    await vi.waitFor(() => expect(site.received()).toBe("GET / HTTP/1.1\r\n\r\n"));
    site.first().write("HTTP/1.1 200 OK\r\n\r\n");

    await vi.waitFor(() => expect(line.dataOn(1).toString()).toBe("HTTP/1.1 200 OK\r\n\r\n"));
    expect(line.on(1)).toContainEqual({ type: "credit", stream: 1, bytes: 18 });
    expect(mac.connected).toEqual([{ address: EXAMPLE, port: 443 }]);
  });

  it("closes each way in turn, as TCP half-closes", async () => {
    const mac = routing();
    const line = mac.latest();
    line.says({ type: "open", stream: 1, host: "example.com", port: 80 });
    await vi.waitFor(() => expect(line.on(1)).toHaveLength(1));

    line.says({ type: "close", stream: 1 });
    await new Promise<void>((resolve) => site.first().once("end", resolve));
    site.first().end("bye");

    await vi.waitFor(() => expect(line.on(1).at(-1)).toEqual({ type: "close", stream: 1 }));
    expect(line.dataOn(1).toString()).toBe("bye");
  });

  it("refuses any port but 80 and 443 without resolving the host", async () => {
    const mac = routing();
    const line = mac.latest();

    line.says({ type: "open", stream: 1, host: "example.com", port: 22 });

    await vi.waitFor(() =>
      expect(line.on(1)).toEqual([{ type: "error", stream: 1, reason: "refused_port" }]),
    );
    expect(mac.resolved).toEqual([]);
  });

  it.each([
    ["loopback", "127.0.0.1"],
    ["private 10/8", "10.1.2.3"],
    ["private 172.16/12", "172.20.5.4"],
    ["private 192.168/16", "192.168.1.1"],
    ["link-local (cloud metadata)", "169.254.169.254"],
    ["CGNAT (Tailscale)", "100.100.100.100"],
    ["unspecified", "0.0.0.0"],
    ["multicast", "224.0.0.251"],
    ["broadcast", "255.255.255.255"],
    ["documentation", "203.0.113.9"],
    ["IPv6 loopback", "::1"],
    ["IPv6 unspecified", "::"],
    ["IPv6 link-local", "fe80::1"],
    ["IPv6 link-local with its zone", "fe80::1%en0"],
    ["IPv6 unique-local (Tailscale)", "fd7a:115c:a1e0::1"],
    ["IPv6 multicast", "ff02::1"],
    ["IPv6 documentation", "2001:db8::1"],
    ["IPv4-mapped private", "::ffff:192.168.1.1"],
    ["IPv4-mapped loopback, in hex", "::ffff:7f00:1"],
    ["NAT64 of a private address", "64:ff9b::a00:1"],
    ["6to4 of a private address", "2002:c0a8:101::1"],
  ])("refuses a host that resolves to a %s address (%s)", async (_kind, address) => {
    const mac = routing({ resolve: async () => [address] });
    const line = mac.latest();

    line.says({ type: "open", stream: 1, host: "intranet.example.com", port: 443 });

    await vi.waitFor(() =>
      expect(line.on(1)).toEqual([{ type: "error", stream: 1, reason: "refused_address" }]),
    );
    expect(mac.connected).toEqual([]);
  });

  it("refuses a host that resolves to public and private addresses alike", async () => {
    const mac = routing({ resolve: async () => [EXAMPLE, "10.0.0.1"] });
    const line = mac.latest();

    line.says({ type: "open", stream: 1, host: "rebind.example.com", port: 443 });

    await vi.waitFor(() =>
      expect(line.on(1)).toEqual([{ type: "error", stream: 1, reason: "refused_address" }]),
    );
    expect(mac.connected).toEqual([]);
  });

  it.each([
    ["IPv4", EXAMPLE],
    ["IPv6", "2606:2800:220:1:248:1893:25c8:1946"],
  ])("opens a stream to a public %s address", async (_kind, address) => {
    const mac = routing({ resolve: async () => [address] });
    const line = mac.latest();

    line.says({ type: "open", stream: 1, host: "example.com", port: 443 });

    await vi.waitFor(() => expect(line.on(1)).toEqual([{ type: "opened", stream: 1 }]));
    expect(mac.connected).toEqual([{ address, port: 443 }]);
  });

  it("connects to the address it resolved and never resolves the host again", async () => {
    const answers = [[EXAMPLE], ["10.0.0.1"]];
    const mac = routing({ resolve: async () => answers.shift() ?? [] });
    const line = mac.latest();

    line.says({ type: "open", stream: 1, host: "example.com", port: 443 });
    await vi.waitFor(() => expect(line.on(1)).toHaveLength(1));
    line.says({ type: "data", stream: 1, data: Buffer.from("hello") });
    await vi.waitFor(() => expect(site.received()).toBe("hello"));

    expect(mac.resolved).toEqual(["example.com"]);
    expect(mac.connected).toEqual([{ address: EXAMPLE, port: 443 }]);
  });

  it("tries each address it resolved in order, never resolving again", async () => {
    const ipv6 = "2606:2800:220:1:248:1893:25c8:1946";
    const mac = routing({ resolve: async () => [ipv6, EXAMPLE], unreachable: [ipv6] });
    const line = mac.latest();

    line.says({ type: "open", stream: 1, host: "example.com", port: 443 });

    await vi.waitFor(() => expect(line.on(1)).toEqual([{ type: "opened", stream: 1 }]));
    expect(mac.connected).toEqual([
      { address: ipv6, port: 443 },
      { address: EXAMPLE, port: 443 },
    ]);
    expect(mac.resolved).toEqual(["example.com"]);
  });

  it("says it couldn't connect only once every address it resolved failed", async () => {
    const ipv6 = "2606:2800:220:1:248:1893:25c8:1946";
    const mac = routing({ resolve: async () => [ipv6, EXAMPLE], unreachable: [ipv6, EXAMPLE] });
    const line = mac.latest();

    line.says({ type: "open", stream: 1, host: "example.com", port: 443 });

    await vi.waitFor(() =>
      expect(line.on(1)).toEqual([{ type: "error", stream: 1, reason: "connect_failed" }]),
    );
    expect(mac.connected).toHaveLength(2);
  });

  it("says when the host doesn't resolve", async () => {
    const mac = routing({
      resolve: () => Promise.reject(new Error("ENOTFOUND")),
    });
    const line = mac.latest();

    line.says({ type: "open", stream: 1, host: "nowhere.example", port: 443 });

    await vi.waitFor(() =>
      expect(line.on(1)).toEqual([{ type: "error", stream: 1, reason: "resolve_failed" }]),
    );
  });

  it("sends the site's bytes only within the cloud computer's credit", async () => {
    const mac = routing();
    const line = mac.latest();
    line.says({ type: "open", stream: 1, host: "example.com", port: 443 });
    await vi.waitFor(() => expect(line.on(1)).toHaveLength(1));

    site.first().write(Buffer.alloc(INITIAL_CREDIT + 100_000, 7));
    await vi.waitFor(() => expect(line.dataOn(1).length).toBe(INITIAL_CREDIT));
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(line.dataOn(1).length).toBe(INITIAL_CREDIT);
    for (const frame of line.on(1)) {
      if (frame.type === "data") expect(frame.data.length).toBeLessThanOrEqual(MAX_DATA);
    }

    line.says({ type: "credit", stream: 1, bytes: 100_000 });

    await vi.waitFor(() => expect(line.dataOn(1).length).toBe(INITIAL_CREDIT + 100_000));
  });

  it("ends a stream the cloud computer sends past its credit", async () => {
    const mac = routing();
    const line = mac.latest();
    line.says({ type: "open", stream: 1, host: "example.com", port: 443 });
    await vi.waitFor(() => expect(line.on(1)).toHaveLength(1));

    for (let sent = 0; sent <= INITIAL_CREDIT; sent += MAX_DATA) {
      line.says({ type: "data", stream: 1, data: new Uint8Array(MAX_DATA) });
    }

    expect(line.on(1).at(-1)).toEqual({ type: "error", stream: 1, reason: "credit_exceeded" });
  });

  it("keeps a second page loading while a large download waits for credit", async () => {
    const mac = routing();
    const line = mac.latest();
    line.says({ type: "open", stream: 1, host: "example.com", port: 443 });
    await vi.waitFor(() => expect(line.on(1)).toHaveLength(1));
    site.first().write(Buffer.alloc(4 * INITIAL_CREDIT, 7));
    await vi.waitFor(() => expect(line.dataOn(1).length).toBe(INITIAL_CREDIT));

    line.says({ type: "open", stream: 2, host: "example.com", port: 443 });
    await vi.waitFor(() => expect(line.on(2)).toEqual([{ type: "opened", stream: 2 }]));
    line.says({ type: "data", stream: 2, data: Buffer.from("GET / HTTP/1.1\r\n\r\n") });
    await vi.waitFor(() => expect(site.sockets).toHaveLength(2));
    site.sockets[1]?.write("HTTP/1.1 200 OK\r\n\r\n");

    await vi.waitFor(() => expect(line.dataOn(2).toString()).toBe("HTTP/1.1 200 OK\r\n\r\n"));
    expect(line.dataOn(1).length).toBe(INITIAL_CREDIT);
  });

  it("stops reading a site it has no credit for, and reads the rest once credit comes", async () => {
    const mac = routing();
    const line = mac.latest();
    line.says({ type: "open", stream: 1, host: "example.com", port: 443 });
    await vi.waitFor(() => expect(line.on(1)).toHaveLength(1));
    const download = Buffer.alloc(16 * 1024 * 1024, 7);
    const ours = () => mac.siteSockets[0]?.bytesRead ?? 0;

    site.first().write(download);
    await vi.waitFor(() => expect(line.dataOn(1).length).toBe(INITIAL_CREDIT));
    await new Promise((resolve) => setTimeout(resolve, 100));
    const read = ours();
    await new Promise((resolve) => setTimeout(resolve, 100));
    // With no credit it sends nothing more and reads no more: what it read past the credit is the
    // read that ran out of it, and the rest of the download waits with the site.
    expect(line.dataOn(1).length).toBe(INITIAL_CREDIT);
    expect(ours()).toBe(read);
    expect(read - INITIAL_CREDIT).toBeLessThan(STILL_READING);

    line.says({ type: "credit", stream: 1, bytes: download.length - INITIAL_CREDIT });

    await vi.waitFor(() => expect(line.dataOn(1).length).toBe(download.length), {
      timeout: 5_000,
    });
    expect(site.first().writableLength).toBe(0);
  });

  it("refuses streams past its cap, and takes new ones as others end", async () => {
    const mac = routing();
    const line = mac.latest();
    for (let stream = 1; stream <= MAX_STREAMS; stream++) {
      line.says({ type: "open", stream, host: "example.com", port: 443 });
    }
    await vi.waitFor(() => expect(site.sockets).toHaveLength(MAX_STREAMS));

    line.says({ type: "open", stream: MAX_STREAMS + 1, host: "example.com", port: 443 });
    line.says({ type: "error", stream: 1, reason: "connection_lost" });
    line.says({ type: "open", stream: MAX_STREAMS + 2, host: "example.com", port: 443 });

    expect(line.on(MAX_STREAMS + 1)).toEqual([
      { type: "error", stream: MAX_STREAMS + 1, reason: "too_many_streams" },
    ]);
    await vi.waitFor(() =>
      expect(line.on(MAX_STREAMS + 2)).toEqual([{ type: "opened", stream: MAX_STREAMS + 2 }]),
    );
  });

  describe("on a clock", () => {
    beforeEach(() => vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] }));
    afterEach(() => vi.useRealTimers());

    it("closes a stream nothing has crossed either way for its idle timeout", async () => {
      const mac = routing();
      const line = mac.latest();
      line.says({ type: "open", stream: 1, host: "example.com", port: 443 });
      await until(() => line.on(1).length === 1);

      vi.advanceTimersByTime(IDLE_MS - 1);
      line.says({ type: "data", stream: 1, data: Buffer.from("GET /") });
      await until(() => site.received() === "GET /");
      vi.advanceTimersByTime(IDLE_MS - 1);
      site.first().write("HTTP/1.1");
      await until(() => line.dataOn(1).toString() === "HTTP/1.1");
      vi.advanceTimersByTime(IDLE_MS - 1);
      expect(line.on(1).some((frame) => frame.type === "error")).toBe(false);
      vi.advanceTimersByTime(1);

      expect(line.on(1).at(-1)).toEqual({ type: "error", stream: 1, reason: "idle_timeout" });
      await new Promise((resolve) => site.first().once("end", resolve));
    });
  });

  it("answers a ping with its nonce", () => {
    const mac = routing();

    mac.latest().says({ type: "ping", nonce: 7 });

    expect(mac.latest().sent).toEqual([{ type: "pong", nonce: 7 }]);
  });
});
