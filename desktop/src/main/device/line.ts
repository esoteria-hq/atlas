// The device line (WS /device, atlas/api/device_ws.py;
// docs/adr/2026-10-10-the-server-asks-the-reps-mac-over-a-line-the-mac-opens.md): main keeps it
// open for as long as Atlas runs, window or not. It says which Device this is, what is switched on
// here (the Mac route's switch included, and the folders of Files Atlas may open, told again only
// when they or the switches changed) and the zone its clock is in, answers each ask the engine
// sends, tells it when a coding job on this Mac ended (again after each answered hello until the
// engine says it heard, `coding_job_heard`), checks a quiet line is still alive, closes as the
// computer goes to sleep, and redials after a drop, a dead line or a wake on the rule every line to
// Atlas keeps (shared/redial.ts).
import { clientProtocols } from "../../shared/client-version";
import {
  type CodingJobOnTheMac,
  type DeviceAsk,
  type DeviceConnectors,
  type DeviceFrame,
  type DeviceHello,
  type DeviceMethod,
  type DeviceRefusal,
  type DeviceResult,
} from "../../contract/generated";
import { isRecord, readJson } from "../../shared/narrow";
import { lineRedials } from "../../shared/redial";
import { type Connection, socketUrl } from "../connection";
import { CONNECTOR_OF, DeviceRefused } from "./asks";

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
  /** The rep's server, read fresh on every dial; null while Atlas isn't set up. */
  connection(): Connection | null;
  open(url: string, protocols: string[], events: SocketEvents): LineSocket;
  /** Who this Device is, what is switched on here and the zone its clock is in now. */
  hello(): Omit<DeviceHello, "type">;
  /** Does the ask; rejects with DeviceRefused, or anything else as failed. */
  answer(ask: DeviceAsk): Promise<DeviceResult>;
  /** A number in [0, 1) that spreads the redials; Math.random unless a test fixes it. */
  random?: () => number;
  /** The engine answered: the line carries what this Device says. */
  ready?(): void;
  /** The engine kept how the coding job `jobId` ended. */
  codingJobHeard?(jobId: string): void;
}

export interface DeviceLine {
  /** What is switched on here changed: tell the engine. */
  switched(): void;
  /** The user switched the cloud computer's browsing through this Mac on or off. */
  routed(on: boolean): void;
  /** The rep is using this computer now. */
  active(): void;
  /** This computer's clock moved to another zone. */
  zoned(timezone: string): void;
  /** A coding job on this Mac ended a turn: tell the engine how. */
  codingJobEnded(job: CodingJobOnTheMac): void;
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

/** A line the engine has said nothing on for this long is checked: it is sent the zone the engine
 * already has, which it answers with `ready` (atlas/api/device_ws.py has no ping frame, and Node's
 * WebSocket answers the server's own pings without telling anyone). A Mac that slept or changed
 * network can hold a socket that looks open and carries nothing. */
export const QUIET_MS = 45_000;
/** How long the engine has to answer a dial's hello or a check before the line counts as dead. */
export const ANSWER_MS = 15_000;

export function openDeviceLine(ports: LinePorts): DeviceLine {
  let socket: LineSocket | null = null;
  let open = false;
  let stopped = false;
  // Asleep since the computer said it is going to sleep, until it says it woke.
  let asleep = false;
  // Waiting to check a quiet line; waiting for the engine to answer a hello or a check.
  let quiet: ReturnType<typeof setTimeout> | undefined;
  let deadline: ReturnType<typeof setTimeout> | undefined;
  // The switches frame as the engine last heard them on this line, so one it already has (a page
  // read that found nothing new) isn't sent again.
  let told = "";

  const send = (frame: DeviceFrame) => {
    if (socket && open) socket.send(JSON.stringify(frame));
  };

  const answer = (ask: DeviceAsk) => {
    ports.answer(ask).then(
      (result) => send({ type: "answer", id: ask.id, result }),
      (error: unknown) => send(refusal(ask.id, error)),
    );
  };

  /** A frame from the engine: ready, or an ask. An ask for a method this app doesn't know is
   * refused; a frame it can't read is left unanswered. */
  const heard = (text: string) => {
    alive();
    const frame = readJson(text);
    if (!isRecord(frame)) return;
    if (frame["type"] === "ready") {
      redials.good();
      ports.ready?.();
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
      send(refusal(id, refused));
      return;
    }
    const ask = { type, id, method, params };
    // eslint-disable-next-line @typescript-eslint/no-unsafe-type-assertion -- the engine checks the params against the method's own contract before it asks (atlas/api/device_ws.py), and no guard is generated for engine frames
    answer(ask as DeviceAsk);
  };

  /** The engine said something: the line carries, and is checked again once quiet. */
  const alive = () => {
    clearTimeout(deadline);
    deadline = undefined;
    clearTimeout(quiet);
    quiet = setTimeout(probe, QUIET_MS);
  };

  /** Sends the zone the engine already has, to be answered with `ready`. A line whose zone is
   * unknown can't be checked, and stays until it closes. */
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

  /** The line closed or went dead: let it go and redial on the schedule. */
  const dropped = (mine: LineSocket) => {
    socket = null;
    open = false;
    clearTimeout(quiet);
    clearTimeout(deadline);
    quiet = deadline = undefined;
    mine.close();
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
            heard(text);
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
    sleep: () => {
      if (stopped) return;
      asleep = true;
      const mine = socket;
      socket = null;
      open = false;
      clearTimeout(quiet);
      clearTimeout(deadline);
      quiet = deadline = undefined;
      mine?.close();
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
      clearTimeout(quiet);
      clearTimeout(deadline);
      socket?.close();
      socket = null;
      open = false;
    },
  };
}

/** The switches a hello says, as the frame that tells them again. */
function switchesOf({ connectors, files_open }: Omit<DeviceHello, "type">): string {
  const frame: DeviceConnectors = {
    type: "connectors",
    connectors,
    ...(files_open ? { files_open } : {}),
  };
  return JSON.stringify(frame);
}

const isDeviceMethod = (method: unknown): method is DeviceMethod =>
  typeof method === "string" && Object.hasOwn(CONNECTOR_OF, method);

function refusal(id: string, error: unknown): DeviceRefusal {
  if (error instanceof DeviceRefused) {
    return { type: "refusal", id, code: error.code, message: error.message };
  }
  const why = error instanceof Error ? error.message : String(error);
  return {
    type: "refusal",
    id,
    code: "failed",
    message: `Something went wrong on this computer: ${why}`,
  };
}
