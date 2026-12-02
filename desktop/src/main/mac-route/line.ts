// The traffic line (WS /mac-route, atlas/api/mac_route_ws.py) and the switch that keeps it:
// while the user has routing through this Mac switched on, main keeps a second line to their
// Atlas open beside the device line, with the same token, and carries the cloud computer's
// browsing over it (docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md).
// It redials on the rule every line to Atlas keeps (shared/redial.ts); switching off closes it, and
// the cloud computer goes back to browsing from the cloud. A newer Mac taking the route closes
// this one's line, which then dials only to resume the route: the engine refuses that while
// another Mac's line is open, so two Macs never take the route from each other in turn.
import { clientProtocols } from "../../shared/client-version";
import { CLOSED_BY_THE_ENGINE, lineRedials } from "../../shared/redial";
import { type Connection, socketUrl } from "../connection";
import { FrameRefused } from "./frames";
import { carryStreams, type RouteStreams, type SitePorts } from "./streams";

/** The engine's close code when a newer Mac's line replaced this one. */
export const REPLACED = 4409;
/** This end's close code for a message that isn't a frame (a client closes only with 1000 or
 * 3000-4999). */
const NOT_A_FRAME = 4002;

export interface TrafficSocket {
  send(data: Uint8Array): void;
  close(code?: number, reason?: string): void;
}

export interface TrafficEvents {
  open(): void;
  message(data: Uint8Array): void;
  closed(code: number): void;
}

export interface RoutePorts extends SitePorts {
  /** The user's server, read fresh on every dial; null while Atlas isn't set up. */
  connection(): Connection | null;
  open(url: string, protocols: string[], events: TrafficEvents): TrafficSocket;
  /** Whether routing is switched on for this Mac, as last stored. */
  read(): boolean;
  /** Stores the switch for this Mac. */
  write(on: boolean): void;
  /** A number in [0, 1) that spreads the redials; Math.random unless a test fixes it. */
  random?: () => number;
}

export interface MacRoute {
  /** Whether routing through this Mac is switched on. */
  on(): boolean;
  /** Switches routing through this Mac on or off, opening or closing the traffic line. */
  switchTo(on: boolean): boolean;
  /** The Mac is going to sleep: close the line, leaving the switch on, so the cloud computer
   * goes back to browsing from the cloud at once rather than waiting on a Mac that can't answer. */
  sleep(): void;
  /** The Mac woke: open the line again while routing is switched on. */
  wake(): void;
  /** Atlas is quitting: close the line, leaving the switch as it is. */
  stop(): void;
}

/** The switch, with the traffic line open while it is on. */
export function routeThroughThisMac(ports: RoutePorts): MacRoute {
  let line: { stop(): void } | null = ports.read() ? openTrafficLine(ports) : null;
  return {
    on: () => ports.read(),
    switchTo: (on) => {
      // Stored, and so told to the engine, only as a change: an engine older than the Mac route
      // closes the device line on a `mac_route` frame.
      if (on !== ports.read()) ports.write(on);
      if (on && !line) line = openTrafficLine(ports);
      if (!on && line) {
        line.stop();
        line = null;
      }
      return on;
    },
    sleep: () => {
      line?.stop();
      line = null;
    },
    wake: () => {
      if (ports.read() && !line) line = openTrafficLine(ports);
    },
    stop: () => {
      line?.stop();
      line = null;
    },
  };
}

function openTrafficLine(ports: RoutePorts): { stop(): void } {
  let socket: TrafficSocket | null = null;
  let streams: RouteStreams | null = null;
  // Replaced by a newer Mac, and not carrying the route since.
  let resuming = false;

  const redials = lineRedials({
    line: "mac-route",
    random: ports.random,
    dial: () => {
      const server = ports.connection();
      if (!server) {
        redials.after("failed");
        return;
      }
      // Carries nothing until its socket opens, so a dial that throws leaves nothing to end.
      const carried = carryStreams(ports, (frame) => mine.send(frame));
      let opened = false;
      const mine: TrafficSocket = ports.open(
        socketUrl(server, resuming ? "/mac-route?resume=1" : "/mac-route"),
        clientProtocols(server.token),
        {
          open: () => {
            if (socket !== mine) return;
            opened = true;
            redials.good();
            resuming = false;
          },
          message: (data) => {
            if (socket !== mine) return;
            try {
              carried.received(data);
            } catch (error) {
              if (!(error instanceof FrameRefused)) throw error;
              mine.close(NOT_A_FRAME, "Not a tunnel frame.");
            }
          },
          closed: (code) => {
            carried.end();
            if (socket !== mine) return;
            socket = null;
            streams = null;
            if (code === REPLACED) resuming = true;
            redials.after(opened && CLOSED_BY_THE_ENGINE.has(code) ? "closed" : "failed");
          },
        },
      );
      socket = mine;
      streams = carried;
    },
  });

  redials.dial();
  return {
    stop: () => {
      redials.stop();
      const closing = socket;
      socket = null;
      streams?.end();
      streams = null;
      closing?.close(1000, "Routing through this Mac was switched off.");
    },
  };
}
