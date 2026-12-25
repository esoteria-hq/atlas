// The device line (WS /device, atlas/api/device_ws.py), open while Atlas runs, window or not.
// docs/adr/2026-10-10-the-server-asks-the-reps-mac-over-a-line-the-mac-opens.md (allow-word: rep)
import { clientProtocols } from "../../shared/client-version";
import {
  type CodingJobOnTheMac,
  type DeviceAsk,
  type DeviceConnectors,
  type DeviceFrame,
  type DeviceHello,
  type DeviceRefusal,
  type DeviceResult,
  type ScreenAbortReason,
} from "../../contract/generated";
import { isRecord, readJson } from "../../shared/narrow";
import { lineRedials } from "../../shared/redial";
import { type Connection, socketUrl } from "../connection";
import { DeviceRefused, isDeviceMethod } from "./asks";

export interface LineSocket {
  send(text: string): void;
  close(): void;
}

export interface SocketEvents {
  open(): void;
  message(text: string): void;
  closed(): void;
}

export interface LinePorts {
  /** The user's server, read fresh on every dial; null while Atlas isn't set up. */
  connection(): Connection | null;
  open(url: string, protocols: string[], events: SocketEvents): LineSocket;
  /** Who this Device is, what is switched on here and the zone its clock is in now. */
  hello(): Omit<DeviceHello, "type">;
  /** Does the ask; rejects with DeviceRefused, or anything else as failed. */
  answer(ask: DeviceAsk, signal?: AbortSignal): Promise<DeviceResult>;
  random?: () => number;
  /** The engine answered: the line carries what this Device says. */
  ready?(): void;
  /** The engine kept how the coding job `jobId` ended. */
  codingJobHeard?(jobId: string): void;
  /** The device line dropped or went to sleep. */
  disconnected?(): void;
}

export interface DeviceLine {
  /** What is switched on here changed: tell the engine. */
  switched(): void;
  routed(on: boolean): void;
  /** The user is using this computer now. */
  active(): void;
  zoned(timezone: string): void;
  codingJobEnded(job: CodingJobOnTheMac): void;
  /** Tell the engine that foreground full-screen control was aborted immediately. */
  screenAborted(leaseId: string, reason: ScreenAbortReason): void;
  /** The computer is going to sleep: close the line now, so the engine lets this Mac go at once
   * rather than when its pings go unanswered, and dial nothing until the wake's `check`. */
  sleep(): void;
  /** The computer woke, was unlocked or came back online: a line that is down dials within
   * 250 ms, its failures forgotten, and one that looks open is checked, and redialled unless the
   * engine answers. */
  check(): void;
  /** Atlas is quitting: close and never redial. */
  stop(): void;
}

/** A line the engine has said nothing on for this long is checked with the zone it already has,
 * answered with `ready`: the engine has no ping frame, Node's WebSocket answers server pings
 * silently, and a Mac that slept can hold a socket that looks open and carries nothing. */
export const QUIET_MS = 45_000;
/** How long the engine has to answer a dial's hello or a check before the line counts as dead. */
export const ANSWER_MS = 15_000;
/** How long a ready line stays up before consecutive short-lived drops stop carrying backoff. */
const STABLE_MS = 30_000;

export function openDeviceLine(ports: LinePorts): DeviceLine {
  let socket: LineSocket | null = null;
  let open = false;
  let stopped = false;
  let asleep = false;
  let quiet: ReturnType<typeof setTimeout> | undefined;
  let deadline: ReturnType<typeof setTimeout> | undefined;
  let stable: ReturnType<typeof setTimeout> | undefined;
  let readyAt: number | null = null;
  let shortLived = false;
  let told = "";
  const inFlight = new Map<string, AbortController>();

  const abortInFlight = () => {
    for (const controller of inFlight.values()) controller.abort();
    inFlight.clear();
  };

  const send = (frame: DeviceFrame) => {
    if (socket && open) socket.send(JSON.stringify(frame));
  };

  const sendOn = (mine: LineSocket, frame: DeviceFrame) => {
    if (socket === mine && open) mine.send(JSON.stringify(frame));
  };

  const answer = (mine: LineSocket, ask: DeviceAsk) => {
    const controller = new AbortController();
    inFlight.set(ask.id, controller);
    ports
      .answer(ask, controller.signal)
      .then(
        (result) => {
          if (!controller.signal.aborted) sendOn(mine, { type: "answer", id: ask.id, result });
        },
        (error: unknown) => {
          if (!controller.signal.aborted) sendOn(mine, refusal(ask.id, error, ask.params));
        },
      )
      .finally(() => {
        if (inFlight.get(ask.id) === controller) inFlight.delete(ask.id);
      });
  };

  const heard = (mine: LineSocket, text: string) => {
    alive();
    const frame = readJson(text);
    if (!isRecord(frame)) return;
    if (frame["type"] === "ready") {
      if (readyAt === null) {
        readyAt = Date.now();
        if (!shortLived) redials.good();
        else {
          clearTimeout(stable);
          stable = setTimeout(() => {
            stable = undefined;
            shortLived = false;
            redials.good();
          }, STABLE_MS);
        }
      }
      ports.ready?.();
      return;
    }
    if (frame["type"] === "cancel" && typeof frame["id"] === "string") {
      inFlight.get(frame["id"])?.abort();
      return;
    }
    if (frame["type"] === "coding_job_heard" && typeof frame["job_id"] === "string") {
      ports.codingJobHeard?.(frame["job_id"]);
      return;
    }
    const { type, id, method, params } = frame;
    if (type !== "ask" || typeof id !== "string") return;
    if (typeof params !== "object" || params === null || Array.isArray(params)) return;
    if (!isDeviceMethod(method)) {
      const refused = new DeviceRefused("bad_request", `This computer can't do ${String(method)}.`);
      sendOn(mine, refusal(id, refused));
      return;
    }
    const ask = { type, id, method, params };
    // eslint-disable-next-line @typescript-eslint/no-unsafe-type-assertion -- the engine checks the params against the method's own contract before it asks (atlas/api/device_ws.py), and no guard is generated for engine frames
    answer(mine, ask as DeviceAsk);
  };

  const alive = () => {
    clearTimeout(deadline);
    deadline = undefined;
    clearTimeout(quiet);
    quiet = setTimeout(probe, QUIET_MS);
  };

  const probe = () => {
    quiet = undefined;
    const timezone = ports.hello().timezone;
    if (!socket || !open || !timezone || deadline) return;
    send({ type: "timezone", timezone });
    awaitAnswer(socket);
  };

  const awaitAnswer = (mine: LineSocket) => {
    deadline = setTimeout(() => {
      deadline = undefined;
      if (socket === mine) dropped(mine);
    }, ANSWER_MS);
  };

  const dropped = (mine: LineSocket) => {
    socket = null;
    open = false;
    abortInFlight();
    clearTimeout(quiet);
    clearTimeout(deadline);
    clearTimeout(stable);
    quiet = deadline = stable = undefined;
    if (readyAt !== null) {
      shortLived = Date.now() - readyAt < STABLE_MS;
      readyAt = null;
    }
    mine.close();
    ports.disconnected?.();
    redials.after("failed");
  };

  const redials = lineRedials({
    line: "device",
    random: ports.random,
    dial: () => {
      if (asleep) return;
      const server = ports.connection();
      if (!server) {
        redials.after("failed");
        return;
      }
      const mine: LineSocket = ports.open(
        socketUrl(server, "/device"),
        clientProtocols(server.token),
        {
          open: () => {
            if (socket !== mine) return;
            open = true;
            const hello = ports.hello();
            send({ type: "hello", ...hello });
            told = switchesOf(hello);
          },
          message: (text) => {
            if (socket !== mine) return;
            heard(mine, text);
          },
          closed: () => {
            if (socket !== mine) return;
            dropped(mine);
          },
        },
      );
      socket = mine;
      awaitAnswer(mine);
    },
  });

  redials.dial();
  return {
    switched: () => {
      const now = switchesOf(ports.hello());
      if (!socket || !open || now === told) return;
      told = now;
      socket.send(now);
    },
    routed: (on) => send({ type: "mac_route", on }),
    active: () => send({ type: "active" }),
    zoned: (timezone) => send({ type: "timezone", timezone }),
    codingJobEnded: (job) => send({ type: "coding_job_ended", job }),
    screenAborted: (leaseId, reason) => send({ type: "screen.aborted", lease_id: leaseId, reason }),
    sleep: () => {
      if (stopped) return;
      asleep = true;
      const mine = socket;
      socket = null;
      open = false;
      abortInFlight();
      clearTimeout(quiet);
      clearTimeout(deadline);
      clearTimeout(stable);
      quiet = deadline = stable = undefined;
      readyAt = null;
      mine?.close();
      ports.disconnected?.();
    },
    check: () => {
      if (stopped) return;
      asleep = false;
      if (socket) {
        if (open) probe();
        return;
      }
      redials.after("network-returned");
    },
    stop: () => {
      stopped = true;
      redials.stop();
      abortInFlight();
      clearTimeout(quiet);
      clearTimeout(deadline);
      clearTimeout(stable);
      stable = undefined;
      readyAt = null;
      socket?.close();
      socket = null;
      open = false;
    },
  };
}

function switchesOf({ connectors, files_open }: Omit<DeviceHello, "type">): string {
  const frame: DeviceConnectors = {
    type: "connectors",
    connectors,
    ...(files_open ? { files_open } : {}),
  };
  return JSON.stringify(frame);
}

function refusal(id: string, error: unknown, asked: object = {}): DeviceRefusal {
  if (error instanceof DeviceRefused) {
    // An engine that doesn't ask for this one may not know it, and would drop the line.
    const told = "tell_unconfirmed" in asked && asked.tell_unconfirmed === true;
    const code = error.code === "unconfirmed" && !told ? "failed" : error.code;
    return { type: "refusal", id, code, message: error.message };
  }
  const why = error instanceof Error ? error.message : String(error);
  return {
    type: "refusal",
    id,
    code: "failed",
    message: `Something went wrong on this computer: ${why}`,
  };
}
